import asyncio
import sqlite3

from app.database import get_connection
from app.repositories import implantacao as repo_impl

_RECHECK_PADRAO_S = 300


def gate_ativo(conn: sqlite3.Connection) -> bool:
    # Fonte de verdade única do gate de manutenção (D2/D3) — nunca uma flag em memória
    # isolada, porque o processo pode, em tese, reiniciar no meio da janela (§4.3 da
    # especificação confirmada). Reaproveita a mesma consulta já usada pelo lock da Fase 1.
    return repo_impl.existe_lote_executar_em_andamento(conn)


async def aguardar_gate_livre(recheck_s: int = _RECHECK_PADRAO_S) -> None:
    # Usado pelos 4 laços assíncronos de fundo (D3) para pausar sem perder trabalho
    # agendado — ex.: o scheduler não pode "pular" o dia por causa de uma janela
    # --executar em curso (ver Diagnóstico, achado sobre semântica do scheduler).
    while True:
        conn = get_connection()
        try:
            if not gate_ativo(conn):
                return
        finally:
            conn.close()
        await asyncio.sleep(recheck_s)
