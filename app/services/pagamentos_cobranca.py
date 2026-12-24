import logging
import secrets
import sqlite3
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.repositories import financeiro as repo_fin
from app.repositories import mensageria as repo_msg
from app.repositories import pagamentos as repo_pag
from app.repositories import pessoas as repo_pessoas
from app.repositories import whatsapp_config as repo_wapp
from app.schemas.pessoas import validar_cpf
from app.services import auditoria, pagamentos_cadastro
from app.services import financeiro as svc_financeiro
from app.services.email import obter_gateway_email
from app.services.email.exceptions import CredencialAusenteError as EmailSemCredencialError
from app.services.email.exceptions import EmailGatewayError
from app.services.financeiro import _FORMAS_VALIDAS
from app.services.pagamentos import obter_gateway_da_credencial
from app.services.pagamentos.exceptions import CredencialAusenteError, GatewayIndisponivelError
from app.settings import settings
from app.utils import agora, fmt_brl, fmt_data
from app.whatsapp.finalidades import finalidade_label, montar_componentes_finalidade
from app.whatsapp.phone_validator import normalizar_e164

_FINALIDADE = "envio_cobranca"
_ROTULO_DO_EMISSOR = {"pf": "pessoa física", "pj": "pessoa jurídica"}
_NOME_DO_CANAL = {"whatsapp": "WhatsApp", "email": "E-mail"}
_SITUACAO_DO_ENVIO = {
    "enfileirado": "na fila de envio",
    "enviado": "enviado",
    "indisponivel": "não enviado",
    "falhou": "falhou",
}
_SITUACAO_NA_FILA = {
    "pendente": "na fila de envio",
    "processando": "na fila de envio",
    "falhou": "falhou",
    "cancelado": "cancelado",
}
_MSG_JA_TEM_COBRANCA = "Este lançamento já tem uma cobrança. Para gerar outra, limpe a cobrança atual."
_MSG_LANCAMENTO_ALTERADO = (
    "O lançamento foi alterado enquanto a cobrança era gerada. Abra o lançamento de novo e tente outra vez."
)
_MSG_ENVIO_ALTERADO = (
    "O cadastro do pagador, o modelo da mensagem ou a configuração de envio mudou enquanto a cobrança era gerada. "
    "Tente outra vez."
)
_MSG_CREDENCIAL_ALTERADA = "A credencial do emissor mudou enquanto a cobrança era gerada. Tente outra vez."
_MSG_SEM_CREDENCIAL = (
    "Nenhuma credencial de pagamento ativa e em condições de uso. "
    "Ative uma credencial em Configurações → Cobrança por link de pagamento."
)
_MSG_ESCOLHA_O_EMISSOR = "Escolha o emissor da cobrança: pessoa física ou pessoa jurídica."
_MSG_SEM_CPF = "O pagador não tem um CPF válido no cadastro. O Asaas exige o CPF para gerar a cobrança."
_MSG_EM_CONFIRMACAO = (
    "O pagamento desta cobrança está em confirmação no Asaas. Aguarde a confirmação antes de limpar a cobrança."
)
_CAMPOS_DA_COBRANCA = ("tipo", "pessoa_id", "pessoa_nome", "descricao", "valor", "data_vencimento")
_MSG_COBRANCA_TROCADA = (
    "A cobrança do lançamento mudou enquanto era conferida no gateway. Abra o lançamento de novo e tente outra vez."
)
_MSG_LIMPEZA_NAO_GRAVADA = (
    "O sistema estava ocupado e a limpeza não foi registrada. Clique em 'Limpar cobrança' de novo."
)
_MSG_CANCELADA_E_NAO_GRAVADA = (
    "A cobrança foi cancelada no Asaas, mas o sistema estava ocupado e a limpeza não foi registrada. "
    "Clique em 'Limpar cobrança' de novo."
)
_MSG_BAIXA_NAO_GRAVADA = (
    "O pagamento desta cobrança já foi confirmado no Asaas, mas o sistema estava ocupado e a baixa não foi "
    "registrada. Clique em 'Limpar cobrança' de novo para registrar a baixa."
)
# O Asaas só remove cobrança pendente ou vencida; as outras em aberto (pagamento em confirmação) ficam como estão.
_CANCELAVEIS = ("PENDING", "OVERDUE")
# Cobrança sem credencial é de antes do Asaas (a SumUp nunca entrou em operação): não há conta onde consultar.
_SEM_CONSULTA = {"status": None, "gateway_status_bruto": None, "forma_pagamento": None}
# A Brevo aceita até 70 caracteres no nome do remetente.
_LIMITE_DO_REMETENTE = 70

_JINJA_ENV = Environment(loader=FileSystemLoader(str(Path(__file__).parent.parent / "templates")), autoescape=True)

_log = logging.getLogger(__name__)


def _canal_whatsapp(pessoa_id: int, conn: sqlite3.Connection) -> dict:
    if not repo_wapp.buscar_administrador_ativa(conn):
        return {"motivo": "o WhatsApp não está configurado"}
    tpl = repo_msg.buscar_template_por_finalidade(_FINALIDADE, conn)
    if tpl is None:
        return {"motivo": f"não há modelo aprovado para a finalidade '{finalidade_label(_FINALIDADE)}'"}
    telefone_raw = repo_pessoas.buscar_telefone_por_pessoa_id(pessoa_id, conn)
    if not telefone_raw:
        return {"motivo": "o pagador não tem telefone"}
    try:
        telefone = normalizar_e164(telefone_raw)
    except ValueError:
        return {"motivo": "o telefone do pagador não é um número válido para WhatsApp"}
    return {"motivo": None, "telefone_raw": telefone_raw, "telefone": telefone, "tpl": tpl}


def _canal_email(pessoa, conn: sqlite3.Connection) -> dict:
    try:
        gateway = obter_gateway_email(conn)
    except EmailSemCredencialError:
        return {"motivo": "o e-mail não está configurado"}
    email = (pessoa["email"] or "").strip()
    if not email:
        return {"motivo": "o pagador não tem e-mail"}
    return {"motivo": None, "email": email, "gateway": gateway}


def _canais(pessoa, conn: sqlite3.Connection) -> tuple[dict, dict]:
    return _canal_whatsapp(pessoa["id"], conn), _canal_email(pessoa, conn)


def _retrato(pessoa, whatsapp: dict, email: dict) -> tuple:
    # O que a cobrança e os envios usam do cadastro: conferido de novo dentro da transação (itens 1.29 e 1.31).
    tpl = tuple(whatsapp["tpl"]) if whatsapp.get("tpl") is not None else None
    return (pessoa["cpf"], whatsapp["motivo"], whatsapp.get("telefone_raw"), tpl, email["motivo"], email.get("email"))


def resumo_para_a_tela(transacao: dict, conn: sqlite3.Connection) -> dict:
    # Padrões §7: a tela só oferece o envio quando há emissor e ao menos um canal; cada canal sem uso diz o motivo.
    emissores = pagamentos_cadastro.emissores_ativos(conn)
    pessoa = repo_pessoas.buscar_pessoa_por_id(transacao["pessoa_id"], conn) if transacao["pessoa_id"] else None
    sem_pagador = {"motivo": "o lançamento não tem pagador"}
    whatsapp, email = _canais(pessoa, conn) if pessoa else (sem_pagador, sem_pagador)
    return {
        "emissores": [
            {"tipo": tipo, "rotulo": _ROTULO_DO_EMISSOR[tipo], "nome": emissor["titular_nome"]}
            for tipo, emissor in emissores.items()
        ],
        "canais": [
            {"nome": _NOME_DO_CANAL["whatsapp"], "motivo": whatsapp["motivo"]},
            {"nome": _NOME_DO_CANAL["email"], "motivo": email["motivo"]},
        ],
        "tem_canal": not (whatsapp["motivo"] and email["motivo"]),
        "emissor_atual": _ROTULO_DO_EMISSOR.get(transacao.get("emissor_tipo") or ""),
        "envios": _envios_da_ultima_emissao(transacao["id"], conn),
    }


def _envios_da_ultima_emissao(transacao_id: int, conn: sqlite3.Connection) -> list[dict]:
    # Cada emissão grava primeiro a linha do WhatsApp (na fila ou sem uso) e depois a do e-mail.
    envios = [dict(envio) for envio in repo_pag.listar_cobranca_envios(transacao_id, conn)]
    inicio = max((i for i, envio in enumerate(envios) if envio["canal"] == "whatsapp"), default=0)
    resultado = []
    for envio in envios[inicio:]:
        situacao, momento = _situacao_do_envio(envio, conn)
        resultado.append(
            {
                "canal": _NOME_DO_CANAL[envio["canal"]],
                "situacao": situacao,
                "detalhe": envio["detalhe"],
                "criado_em": envio["criado_em"],
                "momento": momento,
            }
        )
    return resultado


def _situacao_do_envio(envio: dict, conn: sqlite3.Connection) -> tuple[str, str]:
    # Item 3.59 do painel WhatsApp: o envio que foi para a fila mostra o estado da mensagem (enviado, entregue, lido).
    ref = envio["mensagem_ref"] or ""
    mensagem = repo_msg.buscar_mensagem_por_id(int(ref[5:]), conn) if ref.startswith("fila:") else None
    if not mensagem:
        return _SITUACAO_DO_ENVIO[envio["status"]], envio["criado_em"]
    if mensagem["status"] == "cancelado":
        # Item 3.60 do painel WhatsApp: a hora do cancelamento; o cancelado sem ela (sem opt-in antes do item 19.177 ou
        # número fora do WhatsApp antes do item 19.192) mostra a emissão.
        return _SITUACAO_NA_FILA["cancelado"], mensagem["cancelado_em"] or envio["criado_em"]
    if mensagem["status"] != "enviado":
        # Na fila ou falhou: a fila não grava a hora da falha, e a emissão é o único momento que há.
        return _SITUACAO_NA_FILA[mensagem["status"]], envio["criado_em"]
    if mensagem["lido_em"]:
        return "lido", mensagem["lido_em"]
    if mensagem["entregue_em"]:
        return "entregue", mensagem["entregue_em"]
    return "enviado", mensagem["enviado_em"] or envio["criado_em"]


def _emissor_da_cobranca(emissor_tipo: str, conn: sqlite3.Connection) -> dict:
    # D18: uma credencial ativa é o emissor; com duas, quem emite escolhe; o sistema nunca escolhe sozinho.
    emissores = pagamentos_cadastro.emissores_ativos(conn)
    if not emissores:
        raise CredencialAusenteError(_MSG_SEM_CREDENCIAL)
    if not emissor_tipo:
        if len(emissores) > 1:
            raise ValueError(_MSG_ESCOLHA_O_EMISSOR)
        return next(iter(emissores.values()))
    if emissor_tipo not in emissores:
        rotulo = _ROTULO_DO_EMISSOR.get(emissor_tipo)
        if not rotulo:
            raise ValueError(_MSG_ESCOLHA_O_EMISSOR)
        raise ValueError(f"Não há credencial de pagamento ativa de {rotulo}.")
    return emissores[emissor_tipo]


def _registrar_envio(transacao_id: int, usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    # D22: cada envio vai para a trilha de auditoria (canal, resultado e referência), nunca o corpo nem a chave.
    envio_id = repo_pag.registrar_cobranca_envio(transacao_id, dados, conn)
    auditoria.registrar(
        conn, usuario_id, "CREATE", "cobranca_envios", envio_id, depois={"transacao_id": transacao_id, **dados}
    )


async def _cancelar_sem_uso(gateway, cobranca_id: str, transacao_id: int) -> None:
    try:
        await gateway.cancelar_cobranca(cobranca_id)
    except GatewayIndisponivelError:
        _log.warning("Cobrança %s do lançamento %s ficou sem uso no Asaas: cancelar por lá.", cobranca_id, transacao_id)
        return
    _log.warning("Cobrança %s do lançamento %s não foi usada e foi cancelada no Asaas.", cobranca_id, transacao_id)


async def _enviar_email(mensagem: dict, email: dict) -> dict:
    # D22 e D23: e-mail direto pela Brevo, depois do COMMIT e sem nova tentativa; o remetente leva o nome do emissor.
    corpo_html = _JINJA_ENV.get_template("partials/email/cobranca.html").render(**mensagem)
    corpo_texto = (
        f"Olá, {mensagem['pagador']}!\n\n{mensagem['emissor']} enviou uma cobrança de R$ {mensagem['valor']}, "
        f"com vencimento em {mensagem['vencimento']}.\n\nPara pagar, abra: {mensagem['link']}\n\n"
        "Se você já pagou, desconsidere este e-mail.\n"
    )
    try:
        resposta = await email["gateway"].enviar(
            destinatario_email=email["email"],
            destinatario_nome=mensagem["pagador"],
            assunto=f"Cobrança de {mensagem['emissor']}: R$ {mensagem['valor']}",
            corpo_texto=corpo_texto,
            corpo_html=corpo_html,
            remetente_nome=mensagem["emissor"][:_LIMITE_DO_REMETENTE],
        )
    except EmailGatewayError as exc:
        _log.warning("E-mail da cobrança do lançamento %s não saiu: %s", mensagem["transacao_id"], type(exc).__name__)
        return {"canal": "email", "status": "falhou", "detalhe": " ".join(str(exc).split())[:200]}
    return {"canal": "email", "status": "enviado", "mensagem_ref": resposta.get("mensagem_id")}


async def emitir_cobranca(transacao_id: int, emissor_tipo: str, usuario_id: int, conn: sqlite3.Connection) -> dict:
    if not settings.public_base_url:
        raise ValueError("QUION_PUBLIC_BASE_URL não configurado — necessário para o link de pagamento.")

    transacao = repo_fin.buscar_transacao_por_id(transacao_id, conn)
    if not transacao:
        raise ValueError("Lançamento não encontrado.")
    if transacao["tipo"] != "receita":
        raise ValueError("Só é possível cobrar um lançamento de receita.")
    if transacao["status"] != "pendente":
        raise ValueError("Apenas lançamentos pendentes podem receber cobrança.")
    if not transacao["pessoa_id"]:
        raise ValueError("O lançamento não tem um pagador (pessoa) associado.")
    if transacao["gateway_cobranca_id"]:
        raise ValueError(_MSG_JA_TEM_COBRANCA)

    # Padrões §9: a credencial é do administrador vigente, o emissor é o titular dela e usuario_id é só quem clicou.
    credencial = _emissor_da_cobranca((emissor_tipo or "").strip(), conn)
    pessoa = repo_pessoas.buscar_pessoa_por_id(transacao["pessoa_id"], conn)
    try:
        cpf = validar_cpf(pessoa["cpf"] or "")
    except ValueError:
        raise ValueError(_MSG_SEM_CPF) from None
    # D21: sem nenhum canal, para antes de criar a cobrança no Asaas.
    whatsapp, email = _canais(pessoa, conn)
    if whatsapp["motivo"] and email["motivo"]:
        raise ValueError(f"Não há canal para enviar a cobrança: {whatsapp['motivo']} e {email['motivo']}.")
    retrato = _retrato(pessoa, whatsapp, email)

    gateway = obter_gateway_da_credencial(credencial)
    # Item 22.17: o telefone vai junto para o Asaas guardar o celular do cliente (o estorno de boleto exige).
    pagador = {"id": pessoa["id"], "nome": pessoa["nome_completo"], "cpf": cpf, "telefone": pessoa["telefone"]}
    cliente_id = await gateway.garantir_cliente(pagador)
    vencimento = max(agora().date().isoformat(), transacao["data_vencimento"])
    cobranca = await gateway.gerar_cobranca(
        {
            "id": transacao_id,
            "cliente_id": cliente_id,
            "valor": transacao["valor"],
            "vencimento": vencimento,
            # D15: descrição genérica, nunca a do lançamento (sigilo em saúde).
            "descricao": f"Serviços — lançamento nº {transacao_id}",
        }
    )
    cobranca_id = cobranca["gateway_cobranca_id"]
    token = secrets.token_urlsafe(16)
    link = f"{settings.public_base_url}/pagamentos/r/{token}"
    valor = fmt_brl(transacao["valor"])
    envios = {}

    try:
        # Dentro do try: com o banco ocupado, o próprio BEGIN IMMEDIATE falha e a cobrança criada tem de ser cancelada.
        conn.execute("BEGIN IMMEDIATE")
        # Relê dentro da trava: as chamadas ao Asaas acima são rede, sem trava (padrão FIN-01, itens 1.29 e 1.31).
        atual = repo_pag.buscar_gateway_transacao(transacao_id, conn)
        if not atual or atual["status"] != "pendente":
            raise ValueError("Apenas lançamentos pendentes podem receber cobrança.")
        if atual["gateway_cobranca_id"]:
            raise ValueError(_MSG_JA_TEM_COBRANCA)
        lancamento = repo_fin.buscar_transacao_por_id(transacao_id, conn)
        if any(lancamento[campo] != transacao[campo] for campo in _CAMPOS_DA_COBRANCA):
            raise ValueError(_MSG_LANCAMENTO_ALTERADO)
        pessoa_atual = repo_pessoas.buscar_pessoa_por_id(transacao["pessoa_id"], conn)
        if _retrato(pessoa_atual, *_canais(pessoa_atual, conn)) != retrato:
            raise ValueError(_MSG_ENVIO_ALTERADO)
        credencial_atual = repo_pag.buscar_credencial(credencial["id"], conn)
        if not credencial_atual["ativo"] or credencial_atual["api_key_cifrada"] != credencial["api_key_cifrada"]:
            raise ValueError(_MSG_CREDENCIAL_ALTERADA)
        antes = dict(atual)
        repo_pag.gravar_cliente_gateway(pessoa["id"], credencial["id"], cliente_id, conn)
        repo_pag.atualizar_gateway_transacao(
            transacao_id,
            {
                "gateway_nome": gateway.nome,
                "gateway_cobranca_id": cobranca_id,
                "gateway_link_pagamento": cobranca["gateway_link_pagamento"],
                "gateway_link_token": token,
                "gateway_status_bruto": cobranca.get("gateway_status_bruto"),
            },
            conn,
        )
        repo_pag.definir_emissor_transacao(transacao_id, credencial["id"], conn)
        depois = dict(repo_pag.buscar_gateway_transacao(transacao_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "transacao_financeira", transacao_id, antes=antes, depois=depois, origem="ui"
        )
        if whatsapp["motivo"]:
            envios["whatsapp"] = "indisponivel"
            dados_envio = {"canal": "whatsapp", "status": "indisponivel", "detalhe": whatsapp["motivo"]}
        else:
            # D24: o modelo da Meta não muda; o botão leva o token do link, que aponta para a fatura do emissor.
            variaveis = [transacao["pessoa_nome"] or "", f"R$ {valor}", fmt_data(vencimento)]
            tpl = whatsapp["tpl"]
            componentes = montar_componentes_finalidade(tpl["componentes"], variaveis, botao_url=link)
            mensagem_fila = {
                "pessoa_id": transacao["pessoa_id"],
                "corpo": "",
                "tipo": "template",
                "template_nome": tpl["nome"],
                "template_params": {"idioma": tpl["idioma"] or "pt_BR", "componentes": componentes},
                "numero_destino": whatsapp["telefone"],
                "finalidade": _FINALIDADE,
            }
            msg_id = repo_msg.enfileirar(mensagem_fila, usuario_id, conn)
            auditoria.registrar(
                conn,
                usuario_id,
                "CREATE",
                "mensagem_fila",
                msg_id,
                depois=dict(repo_msg.buscar_mensagem_por_id(msg_id, conn)),
            )
            envios["whatsapp"] = "enfileirado"
            dados_envio = {"canal": "whatsapp", "status": "enfileirado", "mensagem_ref": f"fila:{msg_id}"}
        _registrar_envio(transacao_id, usuario_id, dados_envio, conn)
        if email["motivo"]:
            envios["email"] = "indisponivel"
            dados_envio = {"canal": "email", "status": "indisponivel", "detalhe": email["motivo"]}
            _registrar_envio(transacao_id, usuario_id, dados_envio, conn)
        conn.commit()
    except Exception:
        # Nada foi gravado: a cobrança que o Asaas já criou não tem link entregue a ninguém e é cancelada.
        conn.rollback()
        await _cancelar_sem_uso(gateway, cobranca_id, transacao_id)
        raise

    if not email["motivo"]:
        mensagem = {
            "transacao_id": transacao_id,
            "pagador": transacao["pessoa_nome"] or "",
            "emissor": credencial["titular_nome"],
            "valor": valor,
            "vencimento": fmt_data(vencimento),
            "link": link,
        }
        # Falha no e-mail não desfaz a cobrança: fica registrada no envio e a tela mostra.
        dados_envio = await _enviar_email(mensagem, email)
        try:
            conn.execute("BEGIN IMMEDIATE")
            _registrar_envio(transacao_id, usuario_id, dados_envio, conn)
            conn.commit()
        except sqlite3.Error as exc:
            # A cobrança já está gravada e o e-mail já saiu (ou falhou): o que não foi gravado vai para o log.
            conn.rollback()
            _log.error(
                "E-mail da cobrança do lançamento %s: resultado '%s' não foi gravado (%s).",
                transacao_id,
                dados_envio["status"],
                type(exc).__name__,
            )
        envios["email"] = dados_envio["status"]
    return envios


async def limpar_cobranca(transacao_id: int, usuario_id: int, conn: sqlite3.Connection) -> dict:
    transacao = repo_pag.buscar_gateway_transacao(transacao_id, conn)
    if not transacao:
        raise ValueError("Lançamento não encontrado.")
    if transacao["status"] != "pendente":
        raise ValueError("Apenas lançamentos pendentes podem ter a cobrança limpa.")
    if not transacao["gateway_cobranca_id"]:
        raise ValueError("Este lançamento não tem cobrança de gateway ativa.")

    # A conta é a da credencial que emitiu a cobrança, ativa ou não; nunca "a ativa agora".
    cobranca_id = transacao["gateway_cobranca_id"]
    credencial = None
    if transacao["pagamento_credencial_id"]:
        credencial = repo_pag.buscar_credencial(transacao["pagamento_credencial_id"], conn)
    gateway = obter_gateway_da_credencial(pagamentos_cadastro.credencial_decifrada(credencial)) if credencial else None
    status = await gateway.consultar_status(cobranca_id) if gateway else _SEM_CONSULTA
    bruto = status["gateway_status_bruto"]
    if status["status"] == "PENDING" and bruto not in _CANCELAVEIS:
        raise ValueError(_MSG_EM_CONFIRMACAO)
    cancelada = None
    if bruto in _CANCELAVEIS:
        # Cancelada no Asaas, a cobrança não pode mais ser paga; falha aqui deixa o lançamento como está.
        cancelada = await gateway.cancelar_cobranca(cobranca_id)

    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        # Item 22.13: com o banco ocupado nada é gravado. O que o Asaas já fez vai para o log e a tela pede nova
        # tentativa. Item 22.16: o texto sai da resposta do cancelamento e da consulta, não do status lido antes.
        if cancelada:
            no_asaas, o_que, mensagem = "foi cancelada no Asaas", "a limpeza", _MSG_CANCELADA_E_NAO_GRAVADA
        elif cancelada is False:
            no_asaas, o_que, mensagem = "não foi encontrada no Asaas ao cancelar", "a limpeza", _MSG_LIMPEZA_NAO_GRAVADA
        elif status["status"] == "PAID":
            no_asaas, o_que, mensagem = "está paga no Asaas", "a baixa", _MSG_BAIXA_NAO_GRAVADA
        else:
            no_asaas, o_que, mensagem = "não mudou no Asaas", "a limpeza", _MSG_LIMPEZA_NAO_GRAVADA
        _log.error(
            "Limpar cobrança do lançamento %s: a cobrança %s %s e %s não foi gravada (%s).",
            transacao_id,
            cobranca_id,
            no_asaas,
            o_que,
            type(exc).__name__,
        )
        raise ValueError(mensagem) from exc
    try:
        # Relê dentro da trava: as chamadas ao Asaas acima são rede, sem trava (padrão FIN-01/FIN-03).
        atual = repo_pag.buscar_gateway_transacao(transacao_id, conn)
        if not atual or atual["status"] != "pendente":
            raise ValueError("Apenas lançamentos pendentes podem ter a cobrança limpa.")
        # Item 1.6: outro pedido pode ter limpado a cobrança depois da conferência de cima.
        if not atual["gateway_cobranca_id"]:
            raise ValueError("Este lançamento não tem cobrança de gateway ativa.")
        # Item 1.32: o status consultado só vale para a cobrança que o lançamento ainda tem.
        if atual["gateway_cobranca_id"] != cobranca_id:
            raise ValueError(_MSG_COBRANCA_TROCADA)
        if status["status"] == "PAID":
            # Item 1.108 (S3): forma fora da lista não vira PIX no relatório por forma.
            forma = status["forma_pagamento"] if status["forma_pagamento"] in _FORMAS_VALIDAS else "outros"
            repo_pag.atualizar_gateway_status_bruto(transacao_id, bruto, conn)
            svc_financeiro.dar_baixa_na_transacao(transacao_id, None, forma, conn, usuario_id=usuario_id, origem="ui")
            conn.commit()
            return {"acao": "baixa_aplicada"}
        # A cobrança removida pode ser restaurada no Asaas: fica guardada para o aviso de pagamento (item 1.32).
        # Item 22.19: leva a última resposta do Asaas nesta limpeza; 404 no cancelamento é NOT_FOUND, como na consulta.
        if cancelada is not None:
            status_guardado = "DELETED" if cancelada else "NOT_FOUND"
        else:
            # Sem cancelamento, o status consultado; sem consulta, o que o lançamento já tem (item 22.18).
            status_guardado = bruto if gateway else atual["gateway_status_bruto"]
        repo_pag.registrar_cobranca_anterior(
            transacao_id,
            atual["gateway_nome"] or "asaas",
            cobranca_id,
            usuario_id,
            conn,
            gateway_status_bruto=status_guardado,
        )
        antes = dict(atual)
        repo_pag.atualizar_gateway_transacao(
            transacao_id,
            {
                "gateway_nome": None,
                "gateway_cobranca_id": None,
                "gateway_link_pagamento": None,
                "gateway_link_token": None,
                "gateway_status_bruto": None,
            },
            conn,
        )
        repo_pag.definir_emissor_transacao(transacao_id, None, conn)
        depois = dict(repo_pag.buscar_gateway_transacao(transacao_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "transacao_financeira", transacao_id, antes=antes, depois=depois, origem="ui"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"acao": "reset"}
