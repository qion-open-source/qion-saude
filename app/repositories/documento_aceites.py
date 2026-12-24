import sqlite3


def registrar(
    documento_id: int,
    mensagem_fila_id: int,
    wamid: str,
    numero: str,
    conn: sqlite3.Connection,
    bsuid: str | None = None,
) -> bool:
    """Registra o aceite (append-only). Idempotente por (documento_id, wamid) via
    índice único — retorna False sem levantar erro se o aceite já existia."""
    try:
        conn.execute(
            """
            INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero, bsuid)
            VALUES (?, ?, ?, ?, ?)
            """,
            (documento_id, mensagem_fila_id, wamid, numero, bsuid),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def buscar_mais_recente(documento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, documento_id, mensagem_fila_id, wamid, numero, criado_em
        FROM documento_aceites
        WHERE documento_id = ?
        ORDER BY criado_em DESC, id DESC
        LIMIT 1
        """,
        (documento_id,),
    ).fetchone()


def _buscar_ultimo_envio(documento_id: int, finalidade: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT mf.id, mf.status, mf.agendado_para, mf.enviado_em, mf.entregue_em, mf.lido_em
        FROM mensagem_fila mf
        JOIN documentos_arquivos da ON da.id = mf.doc_arquivo_id
        WHERE da.documento_id = ?
          AND mf.finalidade = ?
          AND mf.status != 'cancelado'
        ORDER BY mf.id DESC
        LIMIT 1
        """,
        (documento_id, finalidade),
    ).fetchone()


def buscar_ultimo_envio_aceite(documento_id: int, conn: sqlite3.Connection):
    return _buscar_ultimo_envio(documento_id, "envio_documento_aceite", conn)


def buscar_ultimo_envio_documento(documento_id: int, conn: sqlite3.Connection):
    return _buscar_ultimo_envio(documento_id, "envio_documento", conn)
