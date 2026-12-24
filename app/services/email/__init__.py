import sqlite3

import httpx

from app.marca import nome_sistema
from app.services.email.base import BaseEmailGateway
from app.services.email.brevo import BrevoEmailGateway
from app.services.email.exceptions import CredencialAusenteError


def obter_gateway_email(conn: sqlite3.Connection, client: httpx.AsyncClient | None = None) -> BaseEmailGateway:
    # Credencial resolvida sempre a partir do administrador vigente, nunca do
    # usuário que disparou o envio — mesmo padrão de app/services/pagamentos/__init__.py.
    # `client`: só passado por chamadores que rodam fora do event loop principal do FastAPI
    # (ex. app/services/implantacao/notificacao.py, chamado de uma worker thread via
    # asyncio.run() -- reaproveitar o cliente httpx singleton do módulo brevo, criado no loop
    # principal, quebraria com "attached to a different loop").
    from app.services import email_config

    config = email_config.obter_ativa(conn)
    if not config or not config.get("api_key"):
        raise CredencialAusenteError("Nenhuma configuração de e-mail ativa para o administrador vigente.")
    return BrevoEmailGateway(
        api_key=config["api_key"],
        remetente_email=config["remetente_email"],
        remetente_nome=config.get("remetente_nome") or nome_sistema(),
        client=client,
    )
