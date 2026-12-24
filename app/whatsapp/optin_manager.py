import sqlite3

from app.repositories import mensageria as repo_msg
from app.services import auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.whatsapp import audit_log
from app.whatsapp.phone_validator import chave_telefone


# O mesmo número pode estar gravado em formatos diferentes (com máscara, sem "+", sem o nono dígito).
def _ids_equivalentes(pessoa_id: int, numero: str, conn: sqlite3.Connection) -> list[int]:
    chave = chave_telefone(numero)
    linhas = conn.execute("SELECT id, numero_telefone FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,))
    return [linha["id"] for linha in linhas.fetchall() if chave_telefone(linha["numero_telefone"]) == chave]


def _gravar_optin(pessoa_id: int, numero: str, origem: str, ip_origem: str | None, conn: sqlite3.Connection) -> None:
    ids = _ids_equivalentes(pessoa_id, numero, conn)
    if not ids:
        conn.execute(
            "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, ip_origem) VALUES (?, ?, 1, ?, ?)",
            (pessoa_id, chave_telefone(numero), origem, ip_origem),
        )
        return
    marcadores = ", ".join("?" for _ in ids)
    conn.execute(
        f"""
        UPDATE wapp_optin SET
            optin = 1,
            origem = ?,
            data_consentimento = CURRENT_TIMESTAMP,
            data_revogacao = NULL,
            motivo_revogacao = NULL,
            ip_origem = ?
        WHERE id IN ({marcadores})
        """,
        (origem, ip_origem, *ids),
    )


def _resumo(status: dict | None) -> dict | None:
    return {"optin": status["optin"], "origem": status["origem"]} if status else None


async def verificar_optin(pessoa_id: int, numero: str, conn: sqlite3.Connection) -> bool:
    status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    return bool(status and status["optin"] == 1)


async def registrar_optin(
    pessoa_id: int,
    numero: str,
    origem: str,
    ip_origem: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    antes = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    _gravar_optin(pessoa_id, numero, origem, ip_origem, conn)
    auditoria.registrar(
        conn,
        usuario_id,
        "CREATE" if not antes else "UPDATE",
        "wapp_optin",
        pessoa_id,
        antes=_resumo(antes),
        depois={"optin": 1, "origem": origem, "numero": numero},
    )
    await audit_log.registrar(
        "optin_registrado",
        pessoa_id=pessoa_id,
        detalhe={"numero": numero, "origem": origem},
        conn=conn,
    )


async def registrar_optout(
    pessoa_id: int,
    numero: str,
    motivo: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    antes = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    ids = _ids_equivalentes(pessoa_id, numero, conn)
    if not ids:
        # Item 25.18: sem linha do número, a revogação se perderia; ela nasce aqui e é revogada logo abaixo.
        _gravar_optin(pessoa_id, numero, "manual", None, conn)
    marcadores = ", ".join("?" for _ in ids)
    # Item 25.2: a revogação vale para a pessoa; os outros números dela também deixam de receber.
    conn.execute(
        f"""
        UPDATE wapp_optin
        SET optin = 0,
            data_revogacao = CURRENT_TIMESTAMP,
            motivo_revogacao = ?
        WHERE pessoa_id = ? AND (optin = 1 OR id IN ({marcadores}))
        """,
        (motivo, pessoa_id, *ids),
    )
    auditoria.registrar(
        conn,
        usuario_id,
        "UPDATE",
        "wapp_optin",
        pessoa_id,
        antes=_resumo(antes),
        depois={"optin": 0, "motivo_revogacao": motivo, "numero": numero},
    )
    await audit_log.registrar(
        "optout_registrado",
        pessoa_id=pessoa_id,
        detalhe={"numero": numero, "motivo": motivo},
        conn=conn,
    )


async def conceder_optin(
    pessoa_id: int,
    numero: str,
    origem: str,
    ip_origem: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a rota confere a mesclagem antes; outro pedido pode mesclar a pessoa até aqui.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        await registrar_optin(pessoa_id, numero, origem, ip_origem, conn, usuario_id=usuario_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def revogar_optin(
    pessoa_id: int,
    numero: str,
    motivo: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a rota confere a mesclagem antes; outro pedido pode mesclar a pessoa até aqui.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        await registrar_optout(pessoa_id, numero, motivo, conn, usuario_id=usuario_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def registrar_optin_sync(
    pessoa_id: int,
    numero: str,
    origem: str,
    ip_origem: str | None,
    conn: sqlite3.Connection,
) -> None:
    # Item 25.2: este é o consentimento automático (cadastro, convite, importação); ele nunca desfaz uma revogação.
    status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    if status and status["optin"] == 0:
        return
    _gravar_optin(pessoa_id, numero, origem, ip_origem, conn)
    audit_log.registrar_na_transacao(
        "optin_registrado",
        pessoa_id=pessoa_id,
        detalhe={"numero": numero, "origem": origem},
        conn=conn,
    )


# Itens 3.26 e 3.30: telefone novo de uma pessoa ganha o consentimento do cadastro (item 3.19), sem desfazer revogação.
def registrar_optin_numero_novo(
    pessoa_id: int, telefone_antes: str | None, telefone: str | None, conn: sqlite3.Connection
) -> None:
    if not telefone or chave_telefone(telefone) == chave_telefone(telefone_antes or ""):
        return
    if repo_msg.buscar_optin_status(pessoa_id, telefone, conn) is None:
        registrar_optin_sync(pessoa_id, telefone, "sistema", None, conn)
