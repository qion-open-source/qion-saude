import logging
import sqlite3

from app.repositories import email_config as repo
from app.repositories import identity as repo_identity
from app.services import auditoria
from app.services.email import crypto
from app.services.email.brevo import BrevoEmailGateway
from app.services.email.exceptions import EmailGatewayIndisponivelError

_log = logging.getLogger(__name__)


def _cifrar(valor: str) -> str:
    return crypto.cifrar(valor.encode()).decode()


def _decifrar(cifrado: str | None) -> str:
    if not cifrado:
        return ""
    try:
        return crypto.decifrar(cifrado.encode()).decode()
    except Exception as exc:
        _log.warning("falha ao decifrar credencial de e-mail — valor ficará vazio: %s", type(exc).__name__)
        return ""


def _com_credenciais_decifradas(row) -> dict:
    dados = dict(row)
    dados["api_key"] = _decifrar(dados.get("api_key_cifrada"))
    dados["api_key_ilegivel"] = bool(dados.get("api_key_cifrada")) and not dados["api_key"]
    return dados


def obter_ativa(conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_config_ativa(conn)
    return _com_credenciais_decifradas(row) if row else None


def obter_usuario(usuario_id: int, conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_config_por_usuario(usuario_id, conn)
    return _com_credenciais_decifradas(row) if row else None


def salvar(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    usuario = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario or usuario["papel"] != "administrador":
        raise ValueError("Configuração de e-mail é exclusiva do administrador.")

    existente = repo.buscar_config_por_usuario(usuario_id, conn)

    api_key_nova = (dados.get("api_key") or "").strip()
    if not api_key_nova and not (existente and existente["api_key_cifrada"]):
        raise ValueError("A API key do Brevo é obrigatória para ativar a recuperação de senha por e-mail.")
    api_key_cifrada = _cifrar(api_key_nova) if api_key_nova else existente["api_key_cifrada"]

    remetente_email_novo = (dados.get("remetente_email") or "").strip()
    if not remetente_email_novo and not (existente and existente["remetente_email"]):
        raise ValueError("O e-mail do remetente é obrigatório para ativar a recuperação de senha por e-mail.")
    remetente_email = remetente_email_novo or (existente["remetente_email"] if existente else "")

    remetente_nome = (dados.get("remetente_nome") or "").strip() or (existente["remetente_nome"] if existente else None)

    payload = {
        "api_key_cifrada": api_key_cifrada,
        "remetente_email": remetente_email,
        "remetente_nome": remetente_nome,
    }
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o papel ou a configuração depois da conferência de cima.
        atual = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if not atual or atual["papel"] != "administrador":
            raise ValueError("Configuração de e-mail é exclusiva do administrador.")
        antes = dict(existente) if existente else None
        relida = repo.buscar_config_por_usuario(usuario_id, conn)
        if (dict(relida) if relida else None) != antes:
            raise ValueError("A configuração foi alterada enquanto você editava. Abra a tela de novo e salve.")
        if existente:
            repo.atualizar_config(usuario_id, payload, conn)
        else:
            repo.criar_config(usuario_id, payload, conn)
        depois = dict(repo.buscar_config_por_usuario(usuario_id, conn))
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE" if not existente else "UPDATE",
            "usuario_email_config",
            depois["id"],
            antes=antes,
            depois=depois,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def enviar_email_teste(usuario_id: int, conn: sqlite3.Connection) -> str:
    config = obter_usuario(usuario_id, conn)
    if not config or not config.get("api_key_cifrada"):
        raise ValueError("Cadastre a API key do Brevo antes de enviar o e-mail de teste.")
    if config["api_key_ilegivel"]:
        raise ValueError(
            "A chave cadastrada não pôde ser lida neste servidor. Cadastre a API key do Brevo de novo e salve."
        )
    usuario = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
    gateway = BrevoEmailGateway(
        api_key=config["api_key"],
        remetente_email=config["remetente_email"],
        remetente_nome=config.get("remetente_nome") or "",
    )
    try:
        await gateway.enviar(
            destinatario_email=usuario["email"],
            destinatario_nome=usuario["nome_completo"] or "",
            assunto="E-mail de teste da recuperação de senha",
            corpo_texto="Este é um e-mail de teste. Se ele chegou, o envio de códigos por e-mail está funcionando.",
        )
    except EmailGatewayIndisponivelError as exc:
        _log.warning("e-mail de teste não entregue (usuario_id=%s): %s", usuario_id, type(exc).__name__)
        raise ValueError(f"A Brevo não enviou o e-mail de teste. {exc}") from exc
    return usuario["email"]
