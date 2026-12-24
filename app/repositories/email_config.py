import sqlite3


def buscar_config_por_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT * FROM usuario_email_config WHERE usuario_id = ? AND provedor = 'brevo'",
        (usuario_id,),
    ).fetchone()


def buscar_config_ativa(conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT c.* FROM usuario_email_config c
        JOIN usuarios u ON u.id = c.usuario_id
        WHERE u.papel = 'administrador' AND c.ativo = 1 AND c.provedor = 'brevo'
        """
    ).fetchone()


def transferir_para_usuario(usuario_id_atual: int, usuario_id_novo: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuario_email_config SET usuario_id = ?, atualizado_em = CURRENT_TIMESTAMP WHERE usuario_id = ?",
        (usuario_id_novo, usuario_id_atual),
    )


def criar_config(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO usuario_email_config
            (usuario_id, provedor, api_key_cifrada, remetente_email, remetente_nome)
        VALUES (?, 'brevo', ?, ?, ?)
        """,
        (
            usuario_id,
            dados["api_key_cifrada"],
            dados["remetente_email"],
            dados.get("remetente_nome"),
        ),
    )
    return cur.lastrowid


def atualizar_config(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE usuario_email_config SET
            api_key_cifrada = ?, remetente_email = ?, remetente_nome = ?, ativo = 1,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE usuario_id = ? AND provedor = 'brevo'
        """,
        (
            dados["api_key_cifrada"],
            dados["remetente_email"],
            dados.get("remetente_nome"),
            usuario_id,
        ),
    )
