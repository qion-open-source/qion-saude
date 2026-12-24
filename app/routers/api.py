import sqlite3

from fastapi import APIRouter, Depends

from app.dependencies import get_current_user, get_db, usuario_id_visibilidade
from app.repositories import atendimento as repo_ag
from app.repositories import pessoas as repo_pessoas
from app.utils import agora

router = APIRouter()


@router.get("/ping", include_in_schema=False)
def ping():
    return {"ok": True}


@router.get("/agenda-hoje")
def agenda_hoje(
    data: str | None = None,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_alvo = data or agora().date().isoformat()
    rows = repo_ag.listar_agenda_dia(usuario_id, data_alvo, conn)
    return [dict(r) for r in rows]


@router.get("/pacientes")
def pacientes(
    usuario_id: int = Depends(get_current_user),
    visibilidade: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    rows = repo_pessoas.listar_pacientes_ativos_resumo(conn, visibilidade)
    return [dict(r) for r in rows]
