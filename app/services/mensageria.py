import json
import logging
import sqlite3
from datetime import datetime

from pydantic import ValidationError

from app.repositories import documentos as repo_doc
from app.repositories import documentos_arquivos as repo_arq
from app.repositories import identity as repo_identity
from app.repositories import mensageria as repo
from app.repositories import pessoas as repo_pessoas
from app.repositories import profissional as repo_profissional
from app.schemas.mensageria import MensagemFilaCreate
from app.services import auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services._validacao_utils import conferir_data_hora, mensagem_validacao
from app.services.documentos import resolver_clinica_mensagem
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.utils import agora as _agora
from app.utils import eh_dono_ou_gestor, formatar_nome_curto
from app.whatsapp import api_client, audit_log, midias, optin_manager
from app.whatsapp.finalidades import (
    FINALIDADES_COM_TEMPLATE,
    finalidade_label,
    montar_componentes_finalidade,
    motivo_modelo_incompativel,
)
from app.whatsapp.phone_validator import normalizar_e164

_log = logging.getLogger(__name__)

STATUS_IMUTAVEIS = frozenset({"enviado", "processando"})
MSG_SEM_CONSENTIMENTO = (
    "Pessoa sem consentimento (opt-in) ativo para WhatsApp. Registre o consentimento antes de enviar."
)
MSG_MODELO_ALTERADO = "O modelo da mensagem foi alterado enquanto você enviava. Tente outra vez."
MSG_FORA_DA_JANELA_SEM_NUMERO = (
    "Fora da janela de 24 horas da Meta. Quem usa nome de usuário no WhatsApp só pode receber resposta "
    "depois de escrever de novo."
)
TEXTO_PEDIDO_NUMERO = (
    "Para continuarmos o seu atendimento, toque no botão abaixo e compartilhe o seu número de telefone."
)


def _variaveis_mensagem_livre(pessoa_nome: str, conteudo: str, usuario_id: int, conn) -> list[str]:
    pf = repo_identity.buscar_perfil_usuario(usuario_id, conn)
    prof = repo_profissional.buscar_por_usuario(usuario_id, conn)
    profissional = formatar_nome_curto((pf["nome_completo"] if pf else "") or "")
    if prof and prof["identidade"]:
        profissional += f" — {prof['identidade']}"
    clinica = resolver_clinica_mensagem(usuario_id, conn)
    return [pessoa_nome or "", conteudo or "", profissional, clinica["nome"]]


def cancelar(msg_id: int, conn, usuario_id: int | None = None, motivo_whatsapp: str | None = None) -> None:
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = repo.buscar_mensagem_para_cancelar(msg_id, conn)
        if row is None:
            raise RegistroNaoEncontradoError("Mensagem não encontrada")
        if row["status"] in STATUS_IMUTAVEIS:
            raise AcaoNaoPermitidaError("Mensagem não pode ser cancelada")
        msg = repo.buscar_mensagem_por_id(msg_id, conn)
        if msg and msg["wamid"]:
            raise AcaoNaoPermitidaError("Mensagem já enviada (wamid registrado)")
        antes = dict(msg) if msg else None
        repo.cancelar_mensagem(msg_id, conn)
        depois = dict(repo.buscar_mensagem_por_id(msg_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "mensagem_fila", msg_id, antes=antes, depois=depois)
        if motivo_whatsapp:
            audit_log.registrar_na_transacao(
                "mensagem_cancelada",
                pessoa_id=depois["pessoa_id"],
                mensagem_fila_id=msg_id,
                detalhe={"motivo": motivo_whatsapp},
                conn=conn,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# Item 24.124: hora vazia, igual ou anterior a agora é envio imediato (None); só a futura fica programada.
def hora_do_envio(valor: str | None) -> str | None:
    if not valor:
        return None
    if datetime.fromisoformat(conferir_data_hora(valor, "envio")) <= _agora():
        return None
    return valor


def reagendar(msg_id: int, nova_data: str, conn, usuario_id: int | None = None) -> None:
    nova_data = hora_do_envio(nova_data) or _agora().strftime("%Y-%m-%dT%H:%M:%S")
    try:
        conn.execute("BEGIN IMMEDIATE")
        msg = repo.buscar_mensagem_por_id(msg_id, conn)
        if msg is None:
            raise ValueError("Mensagem não encontrada")
        if msg["status"] != "pendente":
            raise ValueError("Apenas mensagens pendentes podem ser reagendadas")
        if msg["wamid"]:
            raise ValueError("Mensagem já enviada (wamid registrado)")
        antes = dict(msg)
        repo.atualizar_agendamento(msg_id, nova_data, conn)
        depois = dict(repo.buscar_mensagem_por_id(msg_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "mensagem_fila", msg_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def criar(dados: dict, usuario_id: int, conn) -> int:
    # Item 3.44: vale para toda entrada da fila (tela, chat e POST /whatsapp/fila).
    svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=dados.get("pessoa_id"))
    finalidade = dados.get("finalidade")
    dados = {**dados, "agendado_para": hora_do_envio(dados.get("agendado_para"))}
    if finalidade == "mensagem_resposta":
        dados["tipo"] = "texto"
    elif finalidade == "mensagem_livre":
        tpl = repo.buscar_template_por_finalidade("mensagem_livre", conn)
        if tpl is None:
            raise ValueError(
                "Nenhum modelo aprovado vinculado à finalidade "
                f"'{finalidade_label('mensagem_livre')}'. Configure em Mensagens → Modelos."
            )
        pessoa_nome = ""
        if dados.get("pessoa_id"):
            pessoa = repo_pessoas.buscar_pessoa_por_id(dados["pessoa_id"], conn)
            pessoa_nome = pessoa["nome_completo"] if pessoa else ""
        variaveis = _variaveis_mensagem_livre(pessoa_nome, dados.get("corpo") or "", usuario_id, conn)
        componentes = montar_componentes_finalidade(tpl["componentes"], variaveis)
        dados["tipo"] = "template"
        dados["template_nome"] = tpl["nome"]
        dados["template_params"] = {"idioma": tpl["idioma"] or "pt_BR", "componentes": componentes}

    try:
        msg_v = MensagemFilaCreate(**dados)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None

    if finalidade == "mensagem_resposta" and not repo.existe_mensagem_recebida_na_janela(msg_v.numero_destino, conn):
        raise ValueError(
            "Fora da janela de 24 horas da Meta para este número. Use "
            f"'{finalidade_label('mensagem_livre')}' para contatar fora da janela."
        )

    # D4 — hard-block síncrono de opt-in, restrito a mensagem_livre: as demais
    # finalidades continuam com a verificação apenas assíncrona do dispatcher
    # (segunda camada, ex. opt-in revogado depois do enfileiramento).
    if finalidade == "mensagem_livre" and not await optin_manager.verificar_optin(
        msg_v.pessoa_id, msg_v.numero_destino, conn
    ):
        raise ValueError(MSG_SEM_CONSENTIMENTO)

    dados = {
        **dados,
        "numero_destino": msg_v.numero_destino,
        "tipo": msg_v.tipo,
        "corpo": msg_v.corpo,
        "template_nome": msg_v.template_nome,
        "agendado_para": msg_v.agendado_para,
        "pessoa_id": msg_v.pessoa_id,
        "finalidade": msg_v.finalidade,
    }
    if not dados.get("agendado_para"):
        dados["agendado_para"] = _agora().strftime("%Y-%m-%dT%H:%M:%S")

    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.16: outro pedido pode ter mesclado a pessoa depois da conferência do início.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=dados.get("pessoa_id"))
        if finalidade == "mensagem_livre":
            # Item 1.16: o modelo e o consentimento também podem ter mudado depois da conferência de cima.
            tpl_atual = repo.buscar_template_por_finalidade("mensagem_livre", conn)
            if tpl_atual is None or tpl_atual["nome"] != dados["template_nome"]:
                raise ValueError(MSG_MODELO_ALTERADO)
            if not await optin_manager.verificar_optin(dados["pessoa_id"], dados["numero_destino"], conn):
                raise ValueError(MSG_SEM_CONSENTIMENTO)
        msg_id = repo.enfileirar(dados, usuario_id, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "mensagem_fila",
            msg_id,
            depois=dict(repo.buscar_mensagem_por_id(msg_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return msg_id


# Item 3.28: resposta a quem escreveu sem número, pelo BSUID; o pedido do número usa o botão da Meta.
def criar_resposta_sem_numero(bsuid: str, corpo: str, usuario_id: int, conn, pede_numero: bool = False) -> int:
    corpo = TEXTO_PEDIDO_NUMERO if pede_numero else (corpo or "").strip()
    if not corpo:
        raise ValueError("Digite a mensagem.")
    dados = {
        "pessoa_id": None,
        "corpo": corpo,
        "tipo": "texto",
        "numero_destino": None,
        "bsuid_destino": bsuid,
        "pede_numero": pede_numero,
        "finalidade": "mensagem_resposta",
        "agendado_para": _agora().strftime("%Y-%m-%dT%H:%M:%S"),
    }
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not repo.existe_mensagem_recebida_na_janela_bsuid(bsuid, conn):
            raise ValueError(MSG_FORA_DA_JANELA_SEM_NUMERO)
        msg_id = repo.enfileirar(dados, usuario_id, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "mensagem_fila",
            msg_id,
            depois=dict(repo.buscar_mensagem_por_id(msg_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return msg_id


def criar_envio_documento(
    doc_id: int,
    arquivo_id: int,
    finalidade: str,
    agendado_para: str | None,
    usuario_id: int,
    conn,
    papel: str = "profissional",
) -> int:
    if finalidade not in ("envio_documento", "envio_documento_aceite"):
        raise ValueError("Finalidade inválida para envio de documento")
    agendado_para = hora_do_envio(agendado_para)

    doc = repo_doc.buscar_por_id(doc_id, conn)
    if doc is None:
        raise RegistroNaoEncontradoError("Documento não encontrado")
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise AcessoNegadoError("Acesso negado")
    if doc["status"] not in ("finalizado", "assinado"):
        raise AcaoNaoPermitidaError("Documento deve estar finalizado ou assinado")

    arq = repo_arq.buscar_por_id(arquivo_id, conn)
    if arq is None or arq["documento_id"] != doc_id:
        raise RegistroNaoEncontradoError("Arquivo não pertence ao documento")

    telefone_raw = repo_pessoas.buscar_telefone_por_pessoa_id(doc["pessoa_id"], conn) or ""
    numero_destino = normalizar_e164(telefone_raw)

    tpl_row = repo.buscar_template_por_finalidade(finalidade, conn)
    if tpl_row is None:
        raise AcaoNaoPermitidaError(f"Nenhum modelo aprovado vinculado à finalidade '{finalidade_label(finalidade)}'")

    numero_doc = doc["numero_documento"] or str(doc_id)
    profissional = formatar_nome_curto(doc["profissional_nome"] or "")
    if doc["profissional_identidade"]:
        profissional += f" — {doc['profissional_identidade']}"
    clinica = resolver_clinica_mensagem(doc["usuario_id"], conn, doc["fonte_cabecalho"] or "auto")
    variaveis = [
        doc["pessoa_nome"] or "",
        doc["titulo"] or "",
        profissional,
        clinica["nome"],
    ]
    header_documento = {"filename": f"doc_{numero_doc.replace('/', '-')}.pdf"}
    componentes = montar_componentes_finalidade(tpl_row["componentes"], variaveis, header_documento)
    template_params = {
        "idioma": tpl_row["idioma"] or "pt_BR",
        "componentes": componentes,
    }

    dados = {
        "pessoa_id": doc["pessoa_id"],
        "corpo": "",
        "tipo": "template",
        "template_nome": tpl_row["nome"],
        "template_params": template_params,
        "numero_destino": numero_destino,
        "agendado_para": agendado_para or _agora().strftime("%Y-%m-%dT%H:%M:%S"),
        "doc_arquivo_id": arquivo_id,
        "finalidade": finalidade,
    }

    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.16: outro pedido pode ter mudado o documento, o arquivo ou o modelo depois da leitura de cima.
        atual = repo_doc.buscar_por_id(doc_id, conn)
        if atual is None or atual["status"] not in ("finalizado", "assinado"):
            raise AcaoNaoPermitidaError("Documento deve estar finalizado ou assinado")
        if atual["pessoa_id"] != doc["pessoa_id"]:
            raise ValueError(svc_mesclagem.MSG_CADASTRO_MESCLADO)
        arq_atual = repo_arq.buscar_por_id(arquivo_id, conn)
        if arq_atual is None or arq_atual["documento_id"] != doc_id:
            raise RegistroNaoEncontradoError("Arquivo não pertence ao documento")
        tpl_atual = repo.buscar_template_por_finalidade(finalidade, conn)
        if tpl_atual is None or tpl_atual["nome"] != tpl_row["nome"]:
            raise AcaoNaoPermitidaError(MSG_MODELO_ALTERADO)
        if repo.existe_envio_ativo_para_arquivo(arquivo_id, conn):
            raise AcaoNaoPermitidaError("Este arquivo já foi enviado ou está com envio em andamento")
        msg_id = repo.enfileirar(dados, usuario_id, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "mensagem_fila",
            msg_id,
            depois=dict(repo.buscar_mensagem_por_id(msg_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return msg_id


def _conferir_modelo_para_finalidade(tpl, finalidade: str | None) -> None:
    if not tpl:
        raise RegistroNaoEncontradoError("Modelo não encontrado")
    if tpl["status"] != "APPROVED":
        raise ValueError("Apenas modelos aprovados podem ter finalidade")
    if finalidade:
        if finalidade not in FINALIDADES_COM_TEMPLATE:
            raise ValueError(f"A finalidade '{finalidade_label(finalidade)}' não se vincula a um modelo")
        motivo = motivo_modelo_incompativel(tpl["nome"], tpl["componentes"], finalidade)
        if motivo:
            raise ValueError(motivo)


def atualizar_finalidade_template(
    template_id: int,
    finalidade: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    _conferir_modelo_para_finalidade(repo.buscar_template_por_id(template_id, conn), finalidade)
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a sincronização com a Meta pode ter mudado o modelo depois da conferência de cima.
        tpl = repo.buscar_template_por_id(template_id, conn)
        _conferir_modelo_para_finalidade(tpl, finalidade)
        antes = dict(tpl)
        repo.atualizar_finalidade_template(template_id, finalidade, conn)
        depois = dict(repo.buscar_template_por_id(template_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "wapp_templates", template_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def montar_preview_mensagem(msg_dict: dict, conn) -> str:
    """Texto final de uma mensagem, resolvendo os placeholders {{n}} do BODY do
    template pelos parâmetros salvos quando tipo='template' (extraído de
    routers/mensageria.py:fila_ver/fila_editar_form — reutilizado também pelo
    histórico de conversa do chat, E2.3)."""
    template_params_valores = []
    idioma_tpl = "pt_BR"
    try:
        tp = json.loads(msg_dict.get("template_params") or "{}")
        idioma_tpl = tp.get("idioma") or "pt_BR"
        for comp in tp.get("componentes", []):
            if comp.get("type") == "body":
                for p in comp.get("parameters", []):
                    if p.get("type") == "text" and p.get("text"):
                        template_params_valores.append(p["text"])
    except (json.JSONDecodeError, ValueError, TypeError):
        pass
    mensagem_preview = msg_dict.get("corpo") or ""
    if msg_dict.get("tipo") == "template" and msg_dict.get("template_nome"):
        tpl = repo.buscar_template_aprovado(msg_dict["template_nome"], idioma_tpl, conn)
        if tpl:
            comps = json.loads(tpl["componentes"] or "[]")
            for c in comps:
                if (c.get("type") or "").upper() == "BODY":
                    texto = c.get("text", "")
                    for i, val in enumerate(template_params_valores, 1):
                        texto = texto.replace("{{" + str(i) + "}}", val)
                    mensagem_preview = texto
                    break
    return mensagem_preview


_ROTULOS_RECEBIDA = {
    "image": "Imagem",
    "audio": "Áudio",
    "video": "Vídeo",
    "document": "Documento",
    "location": "Localização",
    "contacts": "Contato",
    "interactive": "Resposta de botão",
    "button": "Resposta de botão",
    "order": "Pedido",
    "system": "Aviso do WhatsApp",
    "unknown": "Mensagem de tipo não suportado",
}


_AVISOS_MIDIA = {
    "pendente": "Baixando o arquivo…",
    "falhou": "Não foi possível baixar o arquivo.",
    "expirada": "Arquivo indisponível: o WhatsApp só guarda por 7 dias.",
}


# Item 3.44: com o arquivo baixado a bolha mostra o conteúdo e só a legenda; sem ele, o rótulo e o aviso da situação.
def _preview_recebida(msg: dict) -> str:
    situacao = msg.get("midia_situacao")
    if situacao == "baixada":
        msg["midia_exibicao"] = midias.exibicao(msg.get("tipo"), msg.get("midia_mime"))
        msg["midia_url"] = f"/mensageria/chat/midia/{msg['id']}"
        return msg.get("corpo") or ""
    msg["midia_aviso"] = _AVISOS_MIDIA.get(situacao)
    return msg.get("corpo") or rotulo_recebida(msg.get("tipo"))


# Recebida sem texto (áudio, imagem sem legenda, figurinha...) mostra o tipo no chat em vez de bolha vazia.
def rotulo_recebida(tipo: str | None) -> str:
    rotulo = _ROTULOS_RECEBIDA.get(tipo or "")
    return f"[{rotulo}]" if rotulo else ""


def obter_conversa(pessoa_id: int | None, numero: str, usuario_id: int, conn) -> dict:
    """Dados prontos para o painel de conversa do chat (E2.4): pessoa, histórico
    em ordem cronológica com prévia resolvida por mensagem, e se o rodapé pode
    ficar habilitado (janela de 24h — Diagnóstico 3)."""
    pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn) if pessoa_id else None
    historico = repo.buscar_historico_conversa(pessoa_id, numero, conn)
    mensagens = []
    for row in reversed(historico):
        msg = dict(row)
        if msg["direcao"] == "saida":
            msg["preview"] = montar_preview_mensagem(msg, conn)
        else:
            msg["preview"] = _preview_recebida(msg)
        mensagens.append(msg)
    # Item 3.27: o número pode ser de mais de uma pessoa; o painel deixa o atendente abrir a conversa de cada uma.
    outras = repo_pessoas.listar_outras_pessoas_com_numero(numero, pessoa_id, conn) if pessoa else []
    return {
        "chave": f"p:{pessoa_id}" if pessoa_id else f"n:{numero}",
        "pessoa_id": pessoa_id,
        "numero": numero,
        "pessoa_nome": pessoa["nome_completo"] if pessoa else None,
        "telefone": pessoa["telefone"] if pessoa else numero,
        "perfil_nome": None if pessoa else repo.buscar_perfil_nome(numero, conn),
        "outras_pessoas": [dict(p) for p in outras],
        "mensagens": mensagens,
        "recebida_id": next((m["id"] for m in reversed(mensagens) if m["direcao"] == "entrada"), None),
        "janela_aberta": repo.existe_mensagem_recebida_na_janela(numero, conn),
    }


# Item 3.28: conversa de quem chega sem número (item 3.25), com resposta pelo BSUID na janela de 24 h e o número
# que a pessoa compartilhou; a conversa pelo número segue separada.
def obter_conversa_sem_numero(bsuid: str, conn) -> dict:
    mensagens = []
    for row in reversed(repo.buscar_historico_sem_numero(bsuid, conn)):
        msg = dict(row)
        if msg["direcao"] == "saida":
            msg["preview"] = montar_preview_mensagem(msg, conn)
        else:
            msg["preview"] = _preview_recebida(msg)
        mensagens.append(msg)
    return {
        "chave": f"u:{bsuid}",
        "pessoa_id": None,
        "numero": "",
        "bsuid": bsuid,
        "pessoa_nome": None,
        "telefone": "",
        "perfil_nome": repo.buscar_perfil_nome_sem_numero(bsuid, conn),
        "numero_compartilhado": repo.buscar_numero_compartilhado(bsuid, conn),
        "mensagens": mensagens,
        "janela_aberta": repo.existe_mensagem_recebida_na_janela_bsuid(bsuid, conn),
    }


def marcar_conversa_sem_numero_lida(bsuid: str, conn) -> tuple[int, str | None]:  # noqa: BR5
    conn.execute("BEGIN IMMEDIATE")
    try:
        wamid = repo.buscar_wamid_ultima_nao_lida_sem_numero(bsuid, conn)
        marcadas = repo.marcar_recebidas_sem_numero_lidas(bsuid, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return marcadas, wamid


# Marcar como lida é bookkeeping de leitura do chat, não mutação de negócio da trilha de auditoria.
def marcar_conversa_lida(pessoa_id: int | None, numero: str, conn) -> tuple[int, str | None]:  # noqa: BR5
    conn.execute("BEGIN IMMEDIATE")
    try:
        wamid = repo.buscar_wamid_ultima_nao_lida(pessoa_id, numero, conn)
        marcadas = repo.marcar_recebidas_lidas(pessoa_id, numero, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return marcadas, wamid


# Roda depois da resposta: falha da Meta não pode impedir abrir a conversa, já lida no QiON (item 3.16).
async def confirmar_leitura_na_meta(wamid: str, config: dict) -> None:
    try:
        await api_client.marcar_como_lida(wamid, config)
    except Exception as exc:
        _log.warning("falha ao confirmar a leitura na Meta: %s", type(exc).__name__)
