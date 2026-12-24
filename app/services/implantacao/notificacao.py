import asyncio
import logging
import sqlite3

import httpx

from app.marca import nome_sistema, nome_suporte
from app.services.email import obter_gateway_email
from app.settings import settings

_log = logging.getLogger(__name__)


async def _enviar(assunto: str, corpo_texto: str, conn: sqlite3.Connection) -> None:
    destino = settings.implantacao_suporte_email
    if not destino:
        return
    try:
        async with httpx.AsyncClient() as client:
            gateway = obter_gateway_email(conn, client=client)
            await gateway.enviar(
                destinatario_email=destino,
                destinatario_nome=f"Suporte {nome_suporte()}",
                assunto=assunto,
                corpo_texto=corpo_texto,
            )
    except Exception:
        # Nunca fatal: falha de credencial ausente ou de envio não pode derrubar a migração
        # (mesma filosofia do progress_callback em orquestrador.py). Nunca logar a API key.
        _log.warning("Notificação de implantação não enviada (ignorado): %s", assunto, exc_info=True)


def _disparar(assunto: str, corpo_texto: str, conn: sqlite3.Connection) -> None:
    # executar_pipeline roda em worker thread (anyio.to_thread.run_sync), sem event loop
    # ativo -- asyncio.run() cria e fecha um loop efêmero só para este envio, e o cliente
    # httpx é criado e fechado dentro desse MESMO loop (ver obter_gateway_email). Nunca
    # reaproveitar o cliente singleton de app/services/email/brevo.py, que pertence ao loop
    # principal do FastAPI e quebraria com "attached to a different loop" se usado aqui.
    asyncio.run(_enviar(assunto, corpo_texto, conn))


def notificar_inicio(lote_id: int, conn: sqlite3.Connection) -> None:
    _disparar(
        f"{nome_sistema()} — Implantação #{lote_id}: iniciada",
        f"A migração de dados (lote {lote_id}) foi iniciada em modo --executar nesta instância.",
        conn,
    )


def notificar_sucesso(lote_id: int, resumo: dict, conn: sqlite3.Connection) -> None:
    _disparar(
        f"{nome_sistema()} — Implantação #{lote_id}: concluída",
        f"A migração de dados (lote {lote_id}) foi concluída — "
        f"{resumo.get('erros', 0)} erro(s), {resumo.get('avisos', 0)} aviso(s).",
        conn,
    )


def notificar_falha(lote_id: int, mensagem: str, conn: sqlite3.Connection) -> None:
    _disparar(
        f"{nome_sistema()} — Implantação #{lote_id}: falhou",
        f"A migração de dados (lote {lote_id}) falhou: {mensagem}",
        conn,
    )
