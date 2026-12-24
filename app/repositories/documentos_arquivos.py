import sqlite3


def criar(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash)
        VALUES (?, ?, ?, ?)
        """,
        (
            dados["documento_id"],
            dados["tipo"],
            dados["caminho"],
            dados.get("hash") or None,
        ),
    )
    return cur.lastrowid


def buscar_vigente_impressao(documento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, documento_id, tipo, caminho, hash, criado_em
        FROM documentos_arquivos
        WHERE documento_id = ? AND tipo = 'impressao'
        ORDER BY id DESC
        LIMIT 1
        """,
        (documento_id,),
    ).fetchone()


def buscar_vigente_icp(documento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, documento_id, tipo, caminho, hash, criado_em
        FROM documentos_arquivos
        WHERE documento_id = ? AND tipo = 'assinado_icp'
        ORDER BY id DESC
        LIMIT 1
        """,
        (documento_id,),
    ).fetchone()


def buscar_por_id(arquivo_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, documento_id, tipo, caminho, hash, criado_em FROM documentos_arquivos WHERE id = ?",
        (arquivo_id,),
    ).fetchone()


def remover_impressao(documento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "DELETE FROM documentos_arquivos WHERE documento_id = ? AND tipo = 'impressao'",
        (documento_id,),
    )
