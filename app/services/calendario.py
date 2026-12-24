import sqlite3

from pydantic import ValidationError

from app.repositories import calendario as repo
from app.schemas.calendario import EventoBase
from app.services import auditoria
from app.services._validacao_utils import conferir_data, mensagem_validacao


def _validar_campos(titulo: str, tipo: str, padrao: str | None, data: str | None) -> tuple[str, str | None, str]:
    try:
        evento_v = EventoBase(titulo=titulo, tipo=tipo, padrao=padrao, data_programada=data)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None

    if evento_v.tipo == "PONTUAL":
        return evento_v.titulo, None, conferir_data(evento_v.data_programada, "data do evento")

    if evento_v.tipo == "FIXO":
        return evento_v.titulo, evento_v.padrao, "0000-00-00"

    # MOVEL
    return evento_v.titulo, evento_v.padrao.strip().upper(), "0000-00-00"


def criar_evento(
    usuario_id: int,
    titulo: str,
    tipo: str,
    padrao: str | None,
    data: str | None,
    conn: sqlite3.Connection,
) -> int:
    titulo, padrao, data_programada = _validar_campos(titulo, tipo, padrao, data)
    conn.execute("BEGIN IMMEDIATE")
    try:
        evento_id = repo.criar_evento(usuario_id, titulo, tipo, padrao, data_programada, conn)
        depois = dict(repo.buscar_por_id(evento_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "calendario", evento_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return evento_id


def definir_ativo(evento_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        evento = repo.buscar_por_id(evento_id, conn)
        if not evento:
            raise ValueError("Evento não encontrado")
        if bool(evento["ativo"]) == ativo:
            conn.commit()
            return
        antes = dict(evento)
        repo.definir_ativo(evento_id, ativo, conn)
        depois = dict(repo.buscar_por_id(evento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "calendario", evento_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def atualizar(
    evento_id: int,
    titulo: str,
    tipo: str,
    padrao: str | None,
    data: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    titulo, padrao, data_programada = _validar_campos(titulo, tipo, padrao, data)
    evento = repo.buscar_por_id(evento_id, conn)
    if not evento:  # noqa: BR14 — evento nunca apagado, só inativado
        raise ValueError("Evento não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(evento)
        repo.atualizar_evento(evento_id, titulo, tipo, padrao, data_programada, conn)
        depois = dict(repo.buscar_por_id(evento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "calendario", evento_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
