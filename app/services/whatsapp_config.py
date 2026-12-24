import logging
import sqlite3

from app.repositories import identity as repo_identity
from app.repositories import whatsapp_config as repo
from app.services import auditoria
from app.whatsapp import lgpd

_log = logging.getLogger(__name__)


def _cifrar_token(token: str) -> str:
    return lgpd.cifrar(token.encode()).decode()


def _decifrar_token(token_cifrado: str | None) -> str:
    if not token_cifrado:
        return ""
    try:
        return lgpd.decifrar(token_cifrado.encode()).decode()
    except Exception as exc:
        # Falha aqui (ex.: QUION_WAPP_FERNET_KEY rotacionada/perdida) faz o dispatcher
        # enviar Authorization: Bearer vazio e interpretar a resposta da Meta como
        # "token expirado" — sem este log, a causa raiz real fica mascarada.
        _log.warning("falha ao decifrar token — token ficará vazio: %s", type(exc).__name__)
        return ""


def _com_token_decifrado(row) -> dict:
    dados = dict(row)
    dados["wapp_token"] = _decifrar_token(dados.get("wapp_token_cifrado"))
    # Item 3.61 do painel WhatsApp: a tela de configuração avisa o token que a chave do servidor não abre.
    dados["wapp_token_ilegivel"] = bool(dados.get("wapp_token_cifrado")) and not dados["wapp_token"]
    return dados


def obter_ativa(conn: sqlite3.Connection) -> dict | None:
    """Configuração vigente para envio — sempre a do usuário com papel='administrador'."""
    row = repo.buscar_administrador_ativa(conn)
    return _com_token_decifrado(row) if row else None


def obter_usuario(usuario_id: int, conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_por_usuario(usuario_id, conn)
    return _com_token_decifrado(row) if row else None


def salvar(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    usuario = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario or usuario["papel"] != "administrador":
        raise ValueError("Configuração de WhatsApp é exclusiva do administrador.")

    phone_id = (dados.get("wapp_phone_id") or "").strip()
    if not phone_id:
        raise ValueError("Phone ID é obrigatório.")

    existente = repo.buscar_por_usuario(usuario_id, conn)
    token_novo = (dados.get("wapp_token") or "").strip()
    if not token_novo and not (existente and existente["wapp_token_cifrado"]):
        raise ValueError("Token de acesso é obrigatório para ativar o módulo.")

    token_cifrado = (
        _cifrar_token(token_novo) if token_novo else (existente["wapp_token_cifrado"] if existente else None)
    )
    # Webhook Secret: mesmo padrão do token — campo em branco mantém o valor atual
    # (input type=password no formulário, nunca pré-preenchido).
    webhook_secret_novo = (dados.get("wapp_webhook_secret") or "").strip()
    webhook_secret = (
        webhook_secret_novo if webhook_secret_novo else (existente["wapp_webhook_secret"] if existente else None)
    )
    payload = {
        "wapp_phone_id": phone_id,
        "wapp_waba_id": (dados.get("wapp_waba_id") or "").strip() or None,
        "wapp_token_cifrado": token_cifrado,
        "wapp_verify_token": (dados.get("wapp_verify_token") or "").strip() or None,
        "wapp_webhook_secret": webhook_secret,
    }
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o papel ou a configuração depois da conferência de cima.
        atual = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if not atual or atual["papel"] != "administrador":
            raise ValueError("Configuração de WhatsApp é exclusiva do administrador.")
        antes = dict(existente) if existente else None
        relida = repo.buscar_por_usuario(usuario_id, conn)
        if (dict(relida) if relida else None) != antes:
            raise ValueError("A configuração foi alterada enquanto você editava. Abra a tela de novo e salve.")
        repo.upsert(usuario_id, payload, conn)
        depois = dict(repo.buscar_por_usuario(usuario_id, conn))
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE" if not existente else "UPDATE",
            "usuario_whatsapp_config",
            usuario_id,
            antes=antes,
            depois=depois,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
