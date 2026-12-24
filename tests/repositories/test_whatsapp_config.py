from app.repositories import whatsapp_config as repo
from tests.conftest import criar_usuario_com_papel


def test_buscar_por_usuario_encontra_config_existente(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(usuario_id, {"wapp_phone_id": "123"}, db_conn)
    db_conn.commit()
    config = repo.buscar_por_usuario(usuario_id, db_conn)
    assert config["wapp_phone_id"] == "123"


def test_buscar_por_usuario_retorna_none_sem_config(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    assert repo.buscar_por_usuario(usuario_id, db_conn) is None


def test_buscar_administrador_ativa_retorna_config_do_administrador(db_conn):
    admin_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(admin_id, {"wapp_phone_id": "admin-phone"}, db_conn)
    db_conn.commit()
    config = repo.buscar_administrador_ativa(db_conn)
    assert config["wapp_phone_id"] == "admin-phone"


def test_buscar_administrador_ativa_ignora_config_de_profissional(db_conn):
    criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    prof_id = criar_usuario_com_papel(db_conn, "profissional", "prof@t.com")
    repo.upsert(prof_id, {"wapp_phone_id": "prof-phone"}, db_conn)
    db_conn.commit()
    assert repo.buscar_administrador_ativa(db_conn) is None


def test_buscar_administrador_ativa_ignora_config_inativa(db_conn):
    admin_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(admin_id, {"wapp_phone_id": "admin-phone"}, db_conn)
    db_conn.commit()
    db_conn.execute("UPDATE usuario_whatsapp_config SET ativo = 0 WHERE usuario_id = ?", (admin_id,))
    db_conn.commit()
    assert repo.buscar_administrador_ativa(db_conn) is None


def test_transferir_para_usuario_reatribui_dono(db_conn):
    admin_atual = criar_usuario_com_papel(db_conn, "administrador", "admin1@t.com")
    admin_novo = criar_usuario_com_papel(db_conn, "profissional", "prof-para-admin@t.com")
    repo.upsert(admin_atual, {"wapp_phone_id": "123"}, db_conn)
    db_conn.commit()

    repo.transferir_para_usuario(admin_atual, admin_novo, db_conn)
    db_conn.commit()

    assert repo.buscar_por_usuario(admin_novo, db_conn)["wapp_phone_id"] == "123"
    assert repo.buscar_por_usuario(admin_atual, db_conn) is None


def test_upsert_insere_gravando_campos_ausentes_como_none(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(usuario_id, {"wapp_phone_id": "123"}, db_conn)
    db_conn.commit()

    config = repo.buscar_por_usuario(usuario_id, db_conn)
    assert config["wapp_phone_id"] == "123"
    assert config["wapp_waba_id"] is None
    assert config["wapp_token_cifrado"] is None
    assert config["wapp_verify_token"] is None
    assert config["wapp_webhook_secret"] is None
    assert config["ativo"] == 1


def test_upsert_insere_gravando_todos_os_campos(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(
        usuario_id,
        {
            "wapp_phone_id": "123",
            "wapp_waba_id": "waba-1",
            "wapp_token_cifrado": "token-cifrado",
            "wapp_verify_token": "verify-1",
            "wapp_webhook_secret": "secret-1",
        },
        db_conn,
    )
    db_conn.commit()

    config = repo.buscar_por_usuario(usuario_id, db_conn)
    assert config["wapp_waba_id"] == "waba-1"
    assert config["wapp_token_cifrado"] == "token-cifrado"
    assert config["wapp_verify_token"] == "verify-1"
    assert config["wapp_webhook_secret"] == "secret-1"


def test_upsert_atualiza_quando_ja_existe_e_reativa(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")
    repo.upsert(usuario_id, {"wapp_phone_id": "antigo"}, db_conn)
    db_conn.commit()
    db_conn.execute("UPDATE usuario_whatsapp_config SET ativo = 0 WHERE usuario_id = ?", (usuario_id,))
    db_conn.commit()

    repo.upsert(usuario_id, {"wapp_phone_id": "novo", "wapp_waba_id": "waba-novo"}, db_conn)
    db_conn.commit()

    total = db_conn.execute(
        "SELECT COUNT(*) AS n FROM usuario_whatsapp_config WHERE usuario_id = ?", (usuario_id,)
    ).fetchone()["n"]
    assert total == 1
    config = repo.buscar_por_usuario(usuario_id, db_conn)
    assert config["wapp_phone_id"] == "novo"
    assert config["wapp_waba_id"] == "waba-novo"
    assert config["ativo"] == 1
