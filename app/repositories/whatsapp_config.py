import sqlite3


def buscar_por_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM usuario_whatsapp_config WHERE usuario_id = ?", (usuario_id,)).fetchone()


def buscar_administrador_ativa(conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT c.* FROM usuario_whatsapp_config c
        JOIN usuarios u ON u.id = c.usuario_id
        WHERE u.papel = 'administrador' AND c.ativo = 1
        """
    ).fetchone()


def transferir_para_usuario(usuario_id_atual: int, usuario_id_novo: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuario_whatsapp_config SET usuario_id = ? WHERE usuario_id = ?",
        (usuario_id_novo, usuario_id_atual),
    )


def upsert(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    existente = buscar_por_usuario(usuario_id, conn)
    if existente:
        conn.execute(
            """
            UPDATE usuario_whatsapp_config SET
                wapp_phone_id = ?, wapp_waba_id = ?, wapp_token_cifrado = ?,
                wapp_verify_token = ?, wapp_webhook_secret = ?, ativo = 1,
                atualizado_em = CURRENT_TIMESTAMP
            WHERE usuario_id = ?
            """,
            (
                dados["wapp_phone_id"],
                dados.get("wapp_waba_id"),
                dados.get("wapp_token_cifrado"),
                dados.get("wapp_verify_token"),
                dados.get("wapp_webhook_secret"),
                usuario_id,
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO usuario_whatsapp_config
                (usuario_id, wapp_phone_id, wapp_waba_id, wapp_token_cifrado,
                 wapp_verify_token, wapp_webhook_secret)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                usuario_id,
                dados["wapp_phone_id"],
                dados.get("wapp_waba_id"),
                dados.get("wapp_token_cifrado"),
                dados.get("wapp_verify_token"),
                dados.get("wapp_webhook_secret"),
            ),
        )
