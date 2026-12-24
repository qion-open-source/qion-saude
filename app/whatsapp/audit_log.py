import json
import logging
import sqlite3
from typing import Any

_log = logging.getLogger(__name__)


# Item 19.126: toda ação gravada em wapp_audit_log; o filtro da tela de auditoria mostra esta lista.
ACOES = (
    "mensagem_enviada",
    "mensagem_falhou",
    "mensagem_cancelada",
    "mensagem_entregue",
    "mensagem_lida",
    "mensagem_falhou_entrega",
    "confirmacao_presenca_ignorada",
    "aceite_documento_registrado",
    "bsuid_trocado",
    "optin_registrado",
    "optout_registrado",
    "dados_excluidos_lgpd",
)


async def registrar(
    acao: str,
    *,
    pessoa_id: int | None = None,
    mensagem_fila_id: int | None = None,
    wamid: str | None = None,
    http_status: int | None = None,
    detalhe: dict[str, Any] | None = None,
    conn: sqlite3.Connection,
) -> None:
    try:
        registrar_na_transacao(
            acao,
            pessoa_id=pessoa_id,
            mensagem_fila_id=mensagem_fila_id,
            wamid=wamid,
            http_status=http_status,
            detalhe=detalhe,
            conn=conn,
        )
    except Exception as exc:
        _log.warning("falha ao registrar '%s': %s", acao, type(exc).__name__)


# Item 1.27: grava na transação de quem chama e deixa o erro subir, para o rollback desfazer a mudança junto.
def registrar_na_transacao(
    acao: str,
    *,
    pessoa_id: int | None = None,
    mensagem_fila_id: int | None = None,
    wamid: str | None = None,
    http_status: int | None = None,
    detalhe: dict[str, Any] | None = None,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """
        INSERT INTO wapp_audit_log
            (acao, pessoa_id, mensagem_fila_id, wamid, http_status, detalhe)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            acao,
            pessoa_id,
            mensagem_fila_id,
            wamid,
            http_status,
            json.dumps(detalhe or {}, ensure_ascii=False),
        ),
    )
