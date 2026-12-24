import hashlib
import html
import logging
import re
import secrets
import sqlite3
import string
from datetime import UTC, datetime, timedelta
from functools import cache

import anyio.to_thread
import bcrypt
from pydantic import ValidationError

from app.marca import nome_sistema
from app.repositories import identity as repo
from app.repositories import mensageria as repo_msg
from app.schemas.identity import PerfilUpdate
from app.schemas.pessoas import normalizar_telefone, validar_cpf
from app.services import auditoria
from app.services._validacao_utils import mensagem_validacao
from app.services.email import obter_gateway_email
from app.services.email.exceptions import CredencialAusenteError, EmailGatewayIndisponivelError
from app.settings import settings
from app.whatsapp import fila_telefone, optin_manager
from app.whatsapp.finalidades import montar_componentes_finalidade
from app.whatsapp.phone_validator import normalizar_e164

logger = logging.getLogger(__name__)

_MAX_TENTATIVAS = 5
_LOCKOUT_MINUTOS = 15


async def enviar_codigo_via_email(finalidade: str, usuario: dict, codigo: str, conn: sqlite3.Connection) -> bool:
    """Envia o código por e-mail (fallback quando o WhatsApp AUTHENTICATION não está disponível); retorna False sem
    levantar quando não há credencial de e-mail configurada — EmailGatewayIndisponivelError propaga (falha real)."""
    try:
        gateway = obter_gateway_email(conn)
    except CredencialAusenteError:
        return False
    assunto, corpo_texto, corpo_html = montar_email_codigo(finalidade, usuario, codigo)
    await gateway.enviar(
        destinatario_email=usuario["email"],
        destinatario_nome=usuario.get("nome_completo") or "",
        assunto=assunto,
        corpo_texto=corpo_texto,
        corpo_html=corpo_html,
    )
    return True


# Item 3.45: o link não leva o e-mail da pessoa (log de acesso); a mensagem pede que ela o digite.
def url_tela_codigo() -> str:
    if not settings.public_base_url:
        return ""
    return f"{settings.public_base_url}/identity/recuperar-senha/codigo"


def montar_email_codigo(finalidade: str, usuario: dict, codigo: str) -> tuple[str, str, str]:
    sistema = nome_sistema()
    primeiro_nome = (usuario.get("nome_completo") or "").strip().split(" ")[0]
    saudacao = f"Olá, {primeiro_nome}!" if primeiro_nome else "Olá!"
    objetivo = "criar a sua senha de acesso" if finalidade == "enviar_nova_senha" else "redefinir a sua senha"
    link = url_tela_codigo()
    abrir = f"Abra {link}" if link else f'Abra a tela de acesso do {sistema} e clique em "Já tenho um código"'
    passos = [abrir, "Informe o seu e-mail, o código e a nova senha (mínimo de 8 caracteres)"]
    validade = (
        f"O código vale por {_CODIGO_VERIF_TTL_MINUTOS} minutos. Se expirar, peça um novo em "
        '"Esqueceu a senha?", na tela de acesso.'
    )
    aviso = "Se você não pediu este código, ignore este e-mail: a sua senha continua a mesma."
    assunto = f"{sistema}: seu código de verificação"
    corpo_texto = (
        f"{saudacao}\n\nUse o código abaixo para {objetivo} no {sistema}:\n\n{codigo}\n\n"
        f"Como usar:\n1. {passos[0]}\n2. {passos[1]}\n\n{validade}\n\n{aviso}\n"
    )
    abrir_html = f'Abra <a href="{html.escape(link)}">{html.escape(link)}</a>' if link else html.escape(abrir)
    corpo_html = (
        f"<p>{html.escape(saudacao)}</p>"
        f"<p>Use o código abaixo para {objetivo} no {html.escape(sistema)}:</p>"
        f'<p style="font-size:28px;font-weight:bold;letter-spacing:4px">{codigo}</p>'
        f"<p>Como usar:</p><ol><li>{abrir_html}</li><li>{html.escape(passos[1])}</li></ol>"
        f"<p>{html.escape(validade)}</p><p>{html.escape(aviso)}</p>"
    )
    return assunto, corpo_texto, corpo_html


def _recusar_se_bloqueado(bloqueado_ate: str | None) -> None:
    if not bloqueado_ate:
        return
    try:
        bloq_dt = datetime.fromisoformat(bloqueado_ate)
        if bloq_dt.tzinfo is None:
            bloq_dt = bloq_dt.replace(tzinfo=UTC)
        agora_utc = datetime.now(UTC)
        if agora_utc < bloq_dt:
            minutos = int((bloq_dt - agora_utc).total_seconds() / 60) + 1
            raise ValueError(f"Muitas tentativas de acesso. Tente novamente em {minutos} minuto(s).")
    except ValueError:
        raise
    except Exception:
        pass


_MSG_LOGIN_RECUSADO = "E-mail ou senha incorretos."


def _chave_tentativas(email: str, origem: str) -> str:
    return hashlib.sha256(f"{email.strip().lower()}\n{origem}".encode()).hexdigest()


@cache
def _hash_de_comparacao() -> bytes:
    # Item 25.5: e-mail sem conta também passa por um bcrypt; o tempo de resposta não diz se a conta existe.
    return bcrypt.hashpw(secrets.token_bytes(16), bcrypt.gensalt())


# BR5: os commits aqui só gravam a contagem de tentativas de login por e-mail e origem —
# bookkeeping de segurança, não mutação de negócio da trilha de auditoria.
def autenticar(email: str, senha: str, conn: sqlite3.Connection, origem: str = ""):  # noqa: BR5
    """Item 25.5: as tentativas contam por e-mail digitado e endereço de origem, exista a conta ou não. Quem sabe o
    e-mail de um usuário fecha só o próprio endereço, e a resposta é a mesma para e-mail sem conta, usuário inativo
    e senha errada."""
    chave = _chave_tentativas(email, origem)
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a tentativa conta antes de conferir a senha; logins ao mesmo tempo não passam do bloqueio.
        linha = repo.buscar_tentativas_login(chave, conn)
        _recusar_se_bloqueado(linha["bloqueado_ate"] if linha else None)
        tentativas = (linha["tentativas"] if linha else 0) + 1
        bloqueado = None
        if tentativas >= _MAX_TENTATIVAS:
            bloqueado = (datetime.now(UTC) + timedelta(minutes=_LOCKOUT_MINUTOS)).isoformat()
            tentativas = 0
        repo.gravar_tentativas_login(chave, tentativas, bloqueado, conn)
        repo.apagar_tentativas_login_antigas(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    usuario = repo.buscar_usuario_por_email(email, conn)
    senha_hash = usuario["senha_hash"].encode() if usuario else _hash_de_comparacao()
    if not bcrypt.checkpw(senha.encode(), senha_hash) or not usuario["ativo"]:
        raise ValueError(_MSG_LOGIN_RECUSADO)

    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.apagar_tentativas_login(chave, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return usuario


_ERRO_CODIGO_PRIMEIRO_ACESSO = "Código de primeiro acesso inválido ou já utilizado."


def hash_codigo_primeiro_acesso(codigo: str) -> str:
    normalizado = re.sub(r"[\s-]", "", codigo).upper()
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()


def registrar_primeiro_usuario(
    cpf: str,
    nome_completo: str,
    email: str,
    telefone: str,
    senha: str,
    codigo_primeiro_acesso: str,
    hash_configurado: str,
    conn: sqlite3.Connection,
) -> int:
    if repo.contar_usuarios_ativos(conn) > 0:
        raise ValueError("Já existe um usuário administrador cadastrado.")
    hash_informado = hash_codigo_primeiro_acesso(codigo_primeiro_acesso)
    if (
        not hash_configurado
        or not secrets.compare_digest(hash_informado, hash_configurado)
        or repo.codigo_primeiro_acesso_usado(hash_configurado, conn)
    ):
        raise ValueError(_ERRO_CODIGO_PRIMEIRO_ACESSO)
    cpf = validar_cpf(cpf)
    telefone = normalizar_telefone(telefone)
    if len(senha) < 8:
        raise ValueError("Senha deve ter pelo menos 8 caracteres.")
    nome_completo = nome_completo.strip().upper()
    email = email.strip().lower()
    senha_hash = bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if repo.contar_usuarios_ativos(conn) > 0 or repo.codigo_primeiro_acesso_usado(hash_configurado, conn):
            raise ValueError(_ERRO_CODIGO_PRIMEIRO_ACESSO)
        usuario_id = repo.criar_pessoa_e_usuario(cpf, nome_completo, email, telefone, senha_hash, conn)
        repo.registrar_uso_codigo_primeiro_acesso(hash_configurado, usuario_id, conn)
        usuario_criado = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if telefone:
            optin_manager.registrar_optin_sync(usuario_criado["pessoa_id"], telefone, "sistema", None, conn)
            repo_msg.vincular_conversa_sem_pessoa(usuario_criado["pessoa_id"], telefone, conn)
        auditoria.registrar(conn, None, "CREATE", "usuarios", usuario_id, depois=dict(usuario_criado))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return usuario_id


_CODIGO_VERIF_TTL_MINUTOS = 10
_CODIGO_VERIF_MAX_TENTATIVAS = 5
# Item 25.5: cada pedido sem sessão manda uma mensagem paga ou um e-mail da cota ao dono da conta.
_PEDIDOS_RECUPERACAO_POR_HORA = 3
_MSG_CODIGO_INVALIDO = "Código inválido ou expirado. Confira o código ou solicite um novo."


def gerar_codigo_verificacao() -> str:
    return "".join(secrets.choice(string.digits) for _ in range(6))


# Item 25.20: roda em thread; no laço de eventos, o bcrypt atrasaria o pedido seguinte de quem mede o tempo.
def _novo_codigo_e_hash() -> tuple[str, str]:
    codigo = gerar_codigo_verificacao()
    return codigo, bcrypt.hashpw(codigo.encode(), bcrypt.gensalt()).decode()


def _codigo_confere(codigo: str, codigo_hash: bytes) -> bool:
    # Item 25.20: acima de 72 bytes o bcrypt 5 recusa com mensagem própria, que diria haver código pendente.
    return bcrypt.checkpw(codigo.encode()[:72], codigo_hash)


def enfileirar_codigo_via_template(
    finalidade: str, usuario: dict, codigo: str, pessoa_id: int, conn: sqlite3.Connection
) -> bool:
    """Enfileira o código de verificação via template AUTHENTICATION vinculado à
    finalidade (`enviar_nova_senha`/`recuperar_senha`): corpo fixo de 1 variável
    (o código) + botão "Copiar código" que carrega o mesmo código. Retorna False
    sem levantar exceção quando não há template configurado, o telefone é
    inválido ou falta o consentimento — sem fallback de texto livre (o código nunca aparece fora do
    WhatsApp)."""
    tpl = repo_msg.buscar_template_por_finalidade(finalidade, conn)
    if tpl is None:
        return False
    try:
        numero = normalizar_e164((usuario.get("telefone") or "").strip())
    except ValueError:
        return False
    # Item 25.1: sem consentimento, o despachante cancelaria a mensagem e o código não chegaria por canal nenhum.
    optin = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    if not optin or optin["optin"] != 1:
        return False
    componentes = montar_componentes_finalidade(tpl["componentes"], [codigo], botao_codigo=codigo)
    dados = {
        "pessoa_id": pessoa_id,
        "corpo": "",
        "tipo": "template",
        "template_nome": tpl["nome"],
        "template_params": {"idioma": tpl["idioma"] or "pt_BR", "componentes": componentes},
        "numero_destino": numero,
        "finalidade": finalidade,
    }
    repo_msg.enfileirar(dados, usuario["id"], conn)
    return True


MSG_CODIGO_PARA_ADMINISTRADOR = (
    "Não é possível enviar código de verificação para o administrador por aqui — "
    "utilize a troca de senha na própria conta."
)


# BR5: grava só a linha de código efêmero (credencial de reset descartável que
# expira em 10 min) e o enfileiramento — não é mutação de negócio; a troca de
# senha em si é auditada em verificar_codigo_e_redefinir_senha → redefinir_senha.
async def solicitar_codigo_com_canal(  # noqa: BR5
    usuario_id: int,
    finalidade: str,
    conn: sqlite3.Connection,
    *,
    recusar_administrador: bool = False,
    limite_por_hora: int | None = None,
    token: str = "",
    codigo_e_hash: tuple[str, str] | None = None,
) -> tuple[str, str]:
    """Gera um código de verificação de 6 dígitos, grava só o hash bcrypt + `token` opaco na tabela
    `codigos_verificacao_whatsapp` (validade de 10 min) e tenta entregá-lo por WhatsApp e, se indisponível,
    por e-mail (fallback garantido — todo usuário tem e-mail). Retorna `(token, canal)`, com o canal
    `whatsapp` ou `email` (nunca o código)."""
    # Item 1.37: com a transação do chamador aberta, o código e o e-mail sairiam antes do commit dele.
    if conn.in_transaction:
        raise RuntimeError("solicitar_codigo_com_canal tem de ser chamada fora de transação.")
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ValueError("Usuário não encontrado.")
    if not usuario["ativo"]:
        raise ValueError("Usuário inativo.")
    codigo, codigo_hash = codigo_e_hash or await anyio.to_thread.run_sync(_novo_codigo_e_hash)
    token = token or secrets.token_urlsafe(24)
    expira_em = (datetime.now(UTC) + timedelta(minutes=_CODIGO_VERIF_TTL_MINUTOS)).isoformat()

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.19: outro pedido pode ter desativado o usuário depois da conferência de cima.
        atual = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if not atual or not atual["ativo"]:
            raise ValueError("Usuário inativo.")
        # Item 1.16: outro pedido pode ter dado o papel de administrador ao usuário depois da conferência.
        if recusar_administrador and atual["papel"] == "administrador":
            raise ValueError(MSG_CODIGO_PARA_ADMINISTRADOR)
        if limite_por_hora is not None and (
            repo.contar_codigos_verificacao_na_ultima_hora(usuario_id, finalidade, conn) >= limite_por_hora
        ):
            raise ValueError("Limite de pedidos de código nesta hora.")
        # Item 25.5: um código válido por vez; os palpites de códigos antigos deixam de somar. O segundo a menos é
        # porque _expirado compara com ">" e, no Windows, duas leituras seguidas do relógio podem dar o mesmo valor.
        vencido = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        repo.invalidar_codigos_verificacao_pendentes(usuario_id, vencido, conn)
        repo.apagar_codigos_verificacao_antigos(conn)
        repo.criar_codigo_verificacao(usuario_id, finalidade, token, codigo_hash, expira_em, conn)
        enfileirado = enfileirar_codigo_via_template(finalidade, dict(atual), codigo, atual["pessoa_id"], conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if enfileirado:
        return token, "whatsapp"
    # Item 1.21: o e-mail sai depois do commit, para a chamada ao Brevo não segurar a trava de escrita do banco.
    try:
        enviado = await enviar_codigo_via_email(finalidade, dict(atual), codigo, conn)
    except EmailGatewayIndisponivelError as exc:
        _descartar_codigo(token, conn)
        logger.warning(
            "código de verificação não entregue (canal=email, finalidade=%s, usuario_id=%s): %s",
            finalidade,
            usuario_id,
            type(exc).__name__,
        )
        raise ValueError("Falha ao enviar o código por e-mail. Tente novamente em instantes.") from exc
    if not enviado:
        _descartar_codigo(token, conn)
        logger.warning(
            "código de verificação sem canal de entrega (finalidade=%s, usuario_id=%s): "
            "sem modelo de WhatsApp aprovado com telefone válido e consentimento, e sem API key do Brevo legível",
            finalidade,
            usuario_id,
        )
        raise ValueError("Nenhum canal de entrega disponível (WhatsApp ou e-mail) para este usuário.")
    return token, "email"


# BR5: apaga só o código efêmero que não chegou a ser entregue — mesma justificativa de solicitar_codigo_com_canal.
def _descartar_codigo(token: str, conn: sqlite3.Connection) -> None:  # noqa: BR5
    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.apagar_codigo_verificacao(token, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def solicitar_codigo_redefinicao_senha(usuario_id: int, finalidade: str, conn: sqlite3.Connection) -> str:
    token, _canal = await solicitar_codigo_com_canal(usuario_id, finalidade, conn)
    return token


# BR5: o 1º commit deste bloco só grava a reserva da tentativa — bookkeeping de
# segurança; o 2º consome o código e troca a senha (mutação de negócio) na mesma
# transação, com a auditoria.
def verificar_codigo_e_redefinir_senha(  # noqa: BR5
    token: str, codigo: str, senha_nova: str, conn: sqlite3.Connection, email: str = ""
) -> int:
    """Confirma posse do código: valida `token` (existe, não usado, não expirado,
    dentro do limite de tentativas), compara `codigo` contra o hash bcrypt
    (timing-safe). Cada comparação gasta uma tentativa, reservada antes dela. Código
    certo consome a linha e troca a senha na mesma transação (grava o hash, zera
    `requer_troca_senha` e registra auditoria)."""
    # Item 25.5: antes de procurar o código, para a mensagem não dizer se há código pendente para o e-mail.
    if len(senha_nova) < 8:
        raise ValueError("Nova senha deve ter pelo menos 8 caracteres.")
    # Sem token (código pedido pelo administrador), o código é o último ainda não usado do e-mail informado.
    if token:
        linha = repo.buscar_codigo_verificacao_por_token(token, conn)
    else:
        linha = repo.buscar_ultimo_codigo_verificacao_por_email(email, conn) if email.strip() else None
    if (
        linha is None
        or linha["usado_em"] is not None
        or linha["tentativas"] >= _CODIGO_VERIF_MAX_TENTATIVAS
        or _expirado(linha["expira_em"])
    ):
        # Item 25.20: a recusa sem código pendente custa o mesmo bcrypt; o tempo não diz se o e-mail tem conta.
        _codigo_confere(codigo, _hash_de_comparacao())
        raise ValueError(_MSG_CODIGO_INVALIDO)

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a tentativa é reservada antes de comparar; palpites ao mesmo tempo não passam do limite.
        if not repo.reservar_tentativa_codigo_verificacao(linha["id"], _CODIGO_VERIF_MAX_TENTATIVAS, conn):
            raise ValueError(_MSG_CODIGO_INVALIDO)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if not _codigo_confere(codigo, linha["codigo_hash"].encode()):
        raise ValueError(_MSG_CODIGO_INVALIDO)

    usuario_id = linha["usuario_id"]
    hash_novo = bcrypt.hashpw(senha_nova.encode(), bcrypt.gensalt()).decode()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter usado o código ou desativado o usuário depois da conferência.
        atual = repo.buscar_codigo_verificacao_por_id(linha["id"], conn)
        usuario = repo.buscar_usuario_por_id(usuario_id, conn)
        if atual["usado_em"] is not None or not usuario or not usuario["ativo"]:
            raise ValueError(_MSG_CODIGO_INVALIDO)
        repo.marcar_codigo_verificacao_usado(linha["id"], conn)
        antes = dict(usuario)
        repo.atualizar_senha(usuario_id, hash_novo, conn)
        repo.marcar_requer_troca_senha(usuario_id, 0, conn)
        depois = dict(repo.buscar_usuario_por_id(usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return usuario_id


def _expirado(expira_em: str) -> bool:
    quando = datetime.fromisoformat(expira_em)
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=UTC)
    return datetime.now(UTC) > quando


async def recuperar_senha(email: str, conn: sqlite3.Connection, *, token: str = "") -> tuple[bool, str]:
    """Dispara um código de verificação por WhatsApp ou e-mail. Retorna `(True, token)` em caso de envio; `(False,
    "")` quando o e-mail não existe, nenhum canal está disponível ou o limite de pedidos por hora foi atingido. A tela
    sorteia o `token` e responde antes desta chamada, para a resposta e o tempo dela não dizerem se há conta.
    Nenhuma senha nem `requer_troca_senha` é gravada aqui — isso só acontece depois, em
    `verificar_codigo_e_redefinir_senha`."""
    # Item 25.20: o bcrypt vem antes de procurar a conta; o trabalho é o mesmo com ou sem ela, e a resposta já saiu.
    codigo_e_hash = await anyio.to_thread.run_sync(_novo_codigo_e_hash)
    usuario = repo.buscar_usuario_por_email(email, conn)
    if not usuario:
        return (False, "")
    try:
        token, _canal = await solicitar_codigo_com_canal(
            usuario["id"],
            "recuperar_senha",
            conn,
            limite_por_hora=_PEDIDOS_RECUPERACAO_POR_HORA,
            token=token,
            codigo_e_hash=codigo_e_hash,
        )
    except ValueError:
        return (False, "")
    return (True, token)


# Item 25.6: sem a troca obrigatória pendente, trocar a senha pede a senha atual (alterar_senha).
MSG_SEM_TROCA_OBRIGATORIA = "A troca obrigatória de senha já foi feita. Use Alterar senha, com a senha atual."
MSG_SENHA_ATUAL_PARA_EMAIL = "Para trocar o e-mail de login, informe a senha atual."
MSG_SENHA_ATUAL_PARA_TELEFONE = "Para trocar o telefone, informe a senha atual."


def troca_obrigatoria_pendente(usuario_id: int, conn: sqlite3.Connection) -> bool:
    usuario = repo.buscar_usuario_por_id(usuario_id, conn)
    return bool(usuario and usuario["requer_troca_senha"])


def redefinir_senha(usuario_id: int, senha_nova: str, conn: sqlite3.Connection) -> None:
    if len(senha_nova) < 8:
        raise ValueError("Nova senha deve ter pelo menos 8 caracteres.")
    hash_novo = bcrypt.hashpw(senha_nova.encode(), bcrypt.gensalt()).decode()
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(repo.buscar_usuario_por_id(usuario_id, conn))
        if not antes["requer_troca_senha"]:
            raise ValueError(MSG_SEM_TROCA_OBRIGATORIA)
        repo.atualizar_senha(usuario_id, hash_novo, conn)
        repo.marcar_requer_troca_senha(usuario_id, 0, conn)
        depois = dict(repo.buscar_usuario_por_id(usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def alterar_senha(
    usuario_id: int,
    senha_atual: str,
    senha_nova: str,
    conn: sqlite3.Connection,
) -> None:
    usuario = repo.buscar_usuario_por_id(usuario_id, conn)
    if not usuario:
        raise ValueError("Usuário não encontrado")
    if not bcrypt.checkpw(senha_atual.encode(), usuario["senha_hash"].encode()):
        raise ValueError("Senha atual incorreta")
    if len(senha_nova) < 8:
        raise ValueError("Nova senha deve ter pelo menos 8 caracteres")
    hash_novo = bcrypt.hashpw(senha_nova.encode(), bcrypt.gensalt()).decode()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter trocado a senha depois da conferência de cima.
        atual = repo.buscar_usuario_por_id(usuario_id, conn)
        if not atual or atual["senha_hash"] != usuario["senha_hash"]:
            raise ValueError("Senha atual incorreta")
        antes = dict(atual)
        repo.atualizar_senha(usuario_id, hash_novo, conn)
        depois = dict(repo.buscar_usuario_por_id(usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# BR5: só invalida as cópias do cookie de sessão (item 19.96) — bookkeeping de segurança, sem trilha de auditoria.
def encerrar_sessoes(usuario_id: int, conn: sqlite3.Connection) -> None:  # noqa: BR5
    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.incrementar_sessao_versao(usuario_id, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


_ESTADOS_VALIDOS = {
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
}

_HORA_HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def _validar_hora(valor: object) -> None:
    # Item 1.120: a migration 026 conta com esta conferência; o banco compara as horas como texto.
    if not isinstance(valor, str) or not _HORA_HHMM.fullmatch(valor):
        raise ValueError("Hora de início e hora de fim devem estar no formato HH:MM.")


def atualizar_horarios(
    usuario_id: int, horarios: list[dict], conn: sqlite3.Connection, ator_usuario_id: int | None = None
) -> None:
    for h in horarios:
        if h["dia_semana"] not in range(1, 8):
            raise ValueError(f"dia_semana inválido: {h['dia_semana']}")
        _validar_hora(h["hora_inicio"])
        _validar_hora(h["hora_fim"])
        # Item 1.119: o dia desmarcado também é gravado, então os limites valem para todos os dias.
        if h["hora_inicio"] >= h["hora_fim"]:
            raise ValueError("hora_inicio deve ser menor que hora_fim")
        # Item 1.117: o mesmo limite da tela; acima de 240 o banco recusaria (CHECK de usuario_horarios).
        if not 10 <= h.get("duracao_padrao_minutos", 30) <= 240:
            raise ValueError("A duração padrão deve ficar entre 10 e 240 minutos.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = [dict(h) for h in repo.listar_horarios(usuario_id, conn)]
        repo.salvar_horarios(usuario_id, horarios, conn)
        depois = [dict(h) for h in repo.listar_horarios(usuario_id, conn)]
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else usuario_id,
            "UPDATE",
            "usuario_horarios",
            usuario_id,
            antes={"horarios": antes},
            depois={"horarios": depois},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _senha_atual_confere(usuario_id: int, senha_atual: str, conn: sqlite3.Connection) -> bool:
    usuario = repo.buscar_usuario_por_id(usuario_id, conn)
    return bool(senha_atual) and bcrypt.checkpw(senha_atual.encode(), usuario["senha_hash"].encode())


# Telefone gravado fora do padrão (importação antiga) não conta como troca quando o número é o mesmo.
def _telefone_mudou(novo: str | None, gravado: str | None) -> bool:
    try:
        return novo != normalizar_telefone(gravado)
    except ValueError:
        return novo != gravado


def atualizar_perfil(usuario_id: int, dados: dict, conn: sqlite3.Connection, senha_atual: str = "") -> None:
    try:
        perfil_v = PerfilUpdate(**dados)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    dados["nome_completo"] = perfil_v.nome_completo
    dados["email"] = perfil_v.email
    dados["telefone"] = perfil_v.telefone
    for _f in ("logradouro", "bairro", "cidade"):
        v = (dados.get(_f) or "").strip().upper()
        dados[_f] = v or None
    for _f in ("cep", "numero", "complemento"):
        v = (dados.get(_f) or "").strip()
        dados[_f] = v or None
    estado = dados.get("estado") or None
    if estado and estado not in _ESTADOS_VALIDOS:
        raise ValueError(f"Estado inválido: {estado}")
    perfil = repo.buscar_perfil_usuario(usuario_id, conn)
    if not perfil:
        raise ValueError("Usuário não encontrado.")
    # Item 25.6: o e-mail de login recebe o código de recuperação; trocá-lo só com a sessão daria a conta a terceiros.
    # Item 25.21: o telefone também recebe o código (por WhatsApp).
    senha_conferida = False
    if dados["email"] != perfil["email"]:
        if not _senha_atual_confere(usuario_id, senha_atual, conn):
            raise ValueError(MSG_SENHA_ATUAL_PARA_EMAIL)
        senha_conferida = True
    if not senha_conferida and _telefone_mudou(dados["telefone"], perfil["telefone"]):
        if not _senha_atual_confere(usuario_id, senha_atual, conn):
            raise ValueError(MSG_SENHA_ATUAL_PARA_TELEFONE)
        senha_conferida = True
    colisao = repo.buscar_usuario_por_email(dados["email"], conn)
    if colisao and colisao["id"] != usuario_id:
        raise ValueError("Este e-mail já está em uso por outro usuário.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter gravado o mesmo e-mail depois da conferência de cima.
        colisao = repo.buscar_usuario_por_email(dados["email"], conn)
        if colisao and colisao["id"] != usuario_id:
            raise ValueError("Este e-mail já está em uso por outro usuário.")
        # Item 1.16: outro pedido pode ter mesclado o cadastro e ligado o usuário a outra pessoa.
        atual = repo.buscar_perfil_usuario(usuario_id, conn)
        if not atual:
            raise ValueError("Usuário não encontrado.")
        if dados["email"] != atual["email"] and not senha_conferida:
            raise ValueError(MSG_SENHA_ATUAL_PARA_EMAIL)
        if _telefone_mudou(dados["telefone"], atual["telefone"]) and not senha_conferida:
            raise ValueError(MSG_SENHA_ATUAL_PARA_TELEFONE)
        antes = dict(atual)
        pessoa_id = atual["pessoa_id"]
        # Item 1.105: o perfil mostra o e-mail de login; sem troca dele, o e-mail do cadastro fica como está.
        if dados["email"] == atual["email"]:
            dados["email_pessoa"] = atual["email_pessoa"]
        repo.atualizar_perfil_usuario(usuario_id, pessoa_id, dados, conn)
        if perfil_v.telefone:
            repo_msg.vincular_conversa_sem_pessoa(pessoa_id, perfil_v.telefone, conn)
        optin_manager.registrar_optin_numero_novo(pessoa_id, antes["telefone"], perfil_v.telefone, conn)
        fila_telefone.levar_pendentes_ao_telefone_novo(
            pessoa_id, antes["telefone"], perfil_v.telefone, conn, usuario_id
        )
        depois = dict(repo.buscar_perfil_usuario(usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas", pessoa_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
