import sqlite3


def criar(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO certificados_icp
            (usuario_id, tipo, alias, pfx_cifrado, pkcs11_lib, slot_index,
             pkcs11_cert_label, titular, thumbprint, validade_ate)
        VALUES
            (:usuario_id, :tipo, :alias, :pfx_cifrado, :pkcs11_lib, :slot_index,
             :pkcs11_cert_label, :titular, :thumbprint, :validade_ate)
        """,
        {
            "usuario_id": dados["usuario_id"],
            "tipo": dados["tipo"],
            "alias": dados.get("alias"),
            "pfx_cifrado": dados.get("pfx_cifrado"),
            "pkcs11_lib": dados.get("pkcs11_lib"),
            "slot_index": dados.get("slot_index"),
            "pkcs11_cert_label": dados.get("pkcs11_cert_label"),
            "titular": dados["titular"],
            "thumbprint": dados["thumbprint"],
            "validade_ate": dados["validade_ate"],
        },
    )
    return cur.lastrowid


def buscar_ativo(usuario_id: int, conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM certificados_icp WHERE usuario_id = ? AND ativo = 1 ORDER BY id DESC LIMIT 1",
        (usuario_id,),
    ).fetchone()


def buscar_por_id(cert_id: int, usuario_id: int, conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM certificados_icp WHERE id = ? AND usuario_id = ?",
        (cert_id, usuario_id),
    ).fetchone()


def buscar_usuario_id(cert_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT usuario_id FROM certificados_icp WHERE id = ?", (cert_id,)).fetchone()
    return row["usuario_id"] if row else None


def revogar_todos(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE certificados_icp SET ativo = 0 WHERE usuario_id = ? AND ativo = 1",
        (usuario_id,),
    )


def revogar_por_id(cert_id: int, usuario_id: int, conn: sqlite3.Connection) -> bool:
    cur = conn.execute(
        "UPDATE certificados_icp SET ativo = 0 WHERE id = ? AND usuario_id = ?",
        (cert_id, usuario_id),
    )
    return cur.rowcount > 0


def tem_certificado_ativo(usuario_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM certificados_icp WHERE usuario_id = ? AND ativo = 1 LIMIT 1",
        (usuario_id,),
    ).fetchone()
    return row is not None
