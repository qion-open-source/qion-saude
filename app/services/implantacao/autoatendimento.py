import sqlite3

from app.repositories import implantacao as repo_impl
from app.services import auditoria
from app.services.recusas import AcaoNaoPermitidaError

MSG_EXECUCAO_EM_ANDAMENTO = "Há uma importação em execução. Espere ela terminar para desligar."


def habilitado(conn: sqlite3.Connection) -> bool:
    return repo_impl.buscar_autoatendimento_habilitado(conn)


def alterar(habilitar: bool, usuario_id: int, conn: sqlite3.Connection) -> None:
    try:
        conn.execute("BEGIN IMMEDIATE")
        antes = repo_impl.buscar_autoatendimento_habilitado(conn)
        if not habilitar and repo_impl.existe_lote_executar_em_andamento(conn):
            raise AcaoNaoPermitidaError(MSG_EXECUCAO_EM_ANDAMENTO)
        if antes != habilitar:
            repo_impl.gravar_autoatendimento_habilitado(habilitar, conn)
            auditoria.registrar(
                conn,
                usuario_id,
                "UPDATE",
                "implantacao_config",
                1,
                antes={"autoatendimento_habilitado": int(antes)},
                depois={"autoatendimento_habilitado": int(habilitar)},
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
