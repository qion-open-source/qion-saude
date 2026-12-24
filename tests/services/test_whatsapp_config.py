from cryptography.fernet import Fernet

from app.services import whatsapp_config as svc
from app.settings import settings
from tests.services.concorrencia import outro_pedido_na_leitura


def _seed_usuario(conn, email: str, papel: str) -> int:
    cur = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('X', ?)", (email,))
    pessoa_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', ?)",
        (pessoa_id, email, papel),
    )
    conn.commit()
    return cur2.lastrowid


def test_obter_ativa_resolve_sempre_o_administrador(db_conn):
    admin_id = _seed_usuario(db_conn, "admin@teste.com", "administrador")
    svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)

    config = svc.obter_ativa(db_conn)
    assert config is not None
    assert config["usuario_id"] == admin_id
    assert config["wapp_phone_id"] == "111"
    assert config["wapp_token"] == "tok_admin"


def test_obter_ativa_ignora_config_de_colaborador(db_conn):
    admin_id = _seed_usuario(db_conn, "admin2@teste.com", "administrador")
    colab_id = _seed_usuario(db_conn, "colab@teste.com", "colaborador")
    svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)
    # Grava diretamente no banco (bypassa a guarda de rota) para provar que a
    # RESOLUÇÃO em si — não só a autorização de escrita — ignora não-administradores.
    db_conn.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (?, '999', 'x')",
        (colab_id,),
    )
    db_conn.commit()

    config = svc.obter_ativa(db_conn)
    assert config["usuario_id"] == admin_id
    assert config["wapp_phone_id"] == "111"


def test_obter_ativa_none_quando_nao_configurado(db_conn):
    _seed_usuario(db_conn, "admin3@teste.com", "administrador")
    assert svc.obter_ativa(db_conn) is None


def test_salvar_sem_token_e_sem_config_previa_rejeita(db_conn):
    import pytest

    admin_id = _seed_usuario(db_conn, "admin4@teste.com", "administrador")
    with pytest.raises(ValueError, match="Token"):
        svc.salvar(admin_id, {"wapp_phone_id": "111"}, db_conn)


def test_salvar_token_em_branco_preserva_token_existente(db_conn):
    admin_id = _seed_usuario(db_conn, "admin5@teste.com", "administrador")
    svc.salvar(admin_id, {"wapp_token": "tok_original", "wapp_phone_id": "111"}, db_conn)
    svc.salvar(admin_id, {"wapp_token": "", "wapp_phone_id": "222"}, db_conn)

    config = svc.obter_ativa(db_conn)
    assert config["wapp_phone_id"] == "222"
    assert config["wapp_token"] == "tok_original"


def test_transferencia_de_administrador_move_a_credencial_ativa(db_conn):
    from app.services import identity_usuarios as svc_usuarios

    admin_id = _seed_usuario(db_conn, "admin6@teste.com", "administrador")
    alvo_id = _seed_usuario(db_conn, "alvo6@teste.com", "profissional")
    svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)

    assert svc.obter_ativa(db_conn)["usuario_id"] == admin_id

    svc_usuarios.transferir_administrador(admin_id, alvo_id, db_conn)

    # R-02: a credencial cadastrada pelo administrador original acompanha a
    # transferência do papel — o novo administrador já assume o WhatsApp configurado,
    # sem interrupção silenciosa do envio/recebimento de mensagens.
    ativa = svc.obter_ativa(db_conn)
    assert ativa is not None
    assert ativa["usuario_id"] == alvo_id
    assert ativa["wapp_phone_id"] == "111"


def test_salvar_confere_o_papel_dentro_da_transacao(db_conn, monkeypatch):
    import pytest

    admin_id = _seed_usuario(db_conn, "admin7@teste.com", "administrador")
    sql = "UPDATE usuarios SET papel = 'colaborador' WHERE id = ?"
    outro_pedido_na_leitura(
        monkeypatch, svc.repo_identity, "buscar_usuario_com_papel_por_id", db_conn, sql, (admin_id,)
    )
    with pytest.raises(ValueError, match="exclusiva do administrador"):
        svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuario_whatsapp_config").fetchone()[0] == 0


def test_salvar_confere_a_configuracao_dentro_da_transacao(db_conn, monkeypatch):
    import pytest

    admin_id = _seed_usuario(db_conn, "admin8@teste.com", "administrador")
    svc.salvar(admin_id, {"wapp_token": "tok_original", "wapp_phone_id": "111"}, db_conn)
    sql = "UPDATE usuario_whatsapp_config SET wapp_token_cifrado = 'cifra-do-outro-pedido' WHERE usuario_id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_por_usuario", db_conn, sql, (admin_id,))
    with pytest.raises(ValueError, match="alterada enquanto você editava"):
        svc.salvar(admin_id, {"wapp_token": "", "wapp_phone_id": "222"}, db_conn)
    sql_ler = "SELECT wapp_token_cifrado FROM usuario_whatsapp_config WHERE usuario_id = ?"
    assert db_conn.execute(sql_ler, (admin_id,)).fetchone()[0] == "cifra-do-outro-pedido"


# Item 3.61 do painel WhatsApp: o token que a chave do servidor não abre fica marcado, como a API key do e-mail.
def test_obter_usuario_marca_token_ilegivel_quando_a_chave_mudou(db_conn, monkeypatch):
    admin_id = _seed_usuario(db_conn, "admin9@teste.com", "administrador")
    svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)
    monkeypatch.setattr(settings, "wapp_fernet_key", Fernet.generate_key().decode())

    config = svc.obter_usuario(admin_id, db_conn)
    assert config.get("wapp_token_ilegivel") is True
    assert config["wapp_token"] == ""


def test_obter_usuario_token_legivel_nao_marca_ilegivel(db_conn):
    admin_id = _seed_usuario(db_conn, "admin10@teste.com", "administrador")
    svc.salvar(admin_id, {"wapp_token": "tok_admin", "wapp_phone_id": "111"}, db_conn)

    assert svc.obter_usuario(admin_id, db_conn).get("wapp_token_ilegivel") is False
