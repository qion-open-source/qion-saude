def test_get_config_retorna_html(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes/whatsapp")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_config_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes/whatsapp")
    assert resp.status_code == 403


def test_get_config_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes/whatsapp")
    assert resp.status_code == 403


def test_post_config_phone_id_ausente_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "tok", "wapp_phone_id": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_post_config_token_e_phone_id_ausentes_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "", "wapp_phone_id": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_post_config_valido_grava_no_banco(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={
            "wapp_token": "novo_token",
            "wapp_phone_id": "123456",
            "wapp_waba_id": "",
            "wapp_verify_token": "",
            "wapp_webhook_secret": "",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT wapp_phone_id, wapp_token_cifrado FROM usuario_whatsapp_config WHERE usuario_id = 1"
    ).fetchone()
    assert row["wapp_phone_id"] == "123456"
    assert row["wapp_token_cifrado"]
    assert row["wapp_token_cifrado"] != "novo_token"


def test_get_config_nunca_expoe_token_em_claro(client_autenticado, db_conn_com_dados):
    # T-07: regressão que voltasse a pré-preencher value="{{ wapp_token }}" no
    # formulário romperia a confidencialidade do token da API do WhatsApp.
    client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "segredo_super_secreto_123", "wapp_phone_id": "123456"},
        follow_redirects=False,
    )
    resp = client_autenticado.get("/identity/configuracoes/whatsapp")
    assert resp.status_code == 200
    assert "segredo_super_secreto_123" not in resp.text


def test_post_config_erro_422_nao_expoe_token_em_claro(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "outro_segredo_em_claro_456", "wapp_phone_id": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "outro_segredo_em_claro_456" not in resp.text


def test_post_config_token_em_branco_mantem_atual(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "token_original", "wapp_phone_id": "123456"},
        follow_redirects=False,
    )
    cifrado_original = db_conn_com_dados.execute(
        "SELECT wapp_token_cifrado FROM usuario_whatsapp_config WHERE usuario_id = 1"
    ).fetchone()["wapp_token_cifrado"]

    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "", "wapp_phone_id": "654321"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT wapp_phone_id, wapp_token_cifrado FROM usuario_whatsapp_config WHERE usuario_id = 1"
    ).fetchone()
    assert row["wapp_phone_id"] == "654321"
    assert row["wapp_token_cifrado"] == cifrado_original


def _card_whatsapp(html: str) -> str:
    return html.split('id="config-whatsapp"', 1)[1].split('<div class="card', 1)[0]


def test_configuracoes_admin_mostra_card_whatsapp_nao_configurado(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="config-whatsapp"' in resp.text
    card = _card_whatsapp(resp.text)
    assert "Não configurado" in card
    assert 'href="/identity/configuracoes/whatsapp"' in card


def test_configuracoes_card_whatsapp_configurado(client_autenticado):
    client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "token_ficticio_teste", "wapp_phone_id": "123456"},
        follow_redirects=False,
    )
    resp = client_autenticado.get("/identity/configuracoes")
    assert 'id="config-whatsapp"' in resp.text
    card = _card_whatsapp(resp.text)
    assert 'badge-success">Configurado<' in card
    assert "Não configurado" not in card


def test_configuracoes_colaborador_nao_ve_card_whatsapp(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-card@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="config-whatsapp"' not in resp.text


def test_get_config_voltar_sempre_para_configuracoes(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes/whatsapp?ret_source=whatsapp")
    assert resp.status_code == 200
    assert '<a href="/identity/configuracoes" class="btn btn-ghost">← Voltar</a>' in resp.text
    assert 'name="ret_source"' not in resp.text


def test_post_config_redireciona_sem_ret_source(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "tok", "wapp_phone_id": "123456", "ret_source": "whatsapp"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/configuracoes/whatsapp?ok=1"


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve os campos enviados; o segredo não volta.
def test_post_config_com_erro_devolve_o_enviado(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={
            "wapp_token": "",
            "wapp_phone_id": "123456",
            "wapp_waba_id": "999888",
            "wapp_verify_token": "verif-abc",
            "wapp_webhook_secret": "seg-webhook-digitado",
        },
    )

    assert resp.status_code == 422
    for digitado in ('value="123456"', 'value="999888"', 'value="verif-abc"'):
        assert digitado in resp.text
    assert "seg-webhook-digitado" not in resp.text


# Item 3.61 do painel WhatsApp: token que a chave do servidor não abre aparece na tela, na abertura e na volta com erro.
def _cadastrar_e_trocar_a_chave(client, monkeypatch):
    from cryptography.fernet import Fernet

    from app.settings import settings

    client.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "token_ficticio_361", "wapp_phone_id": "123456"},
        follow_redirects=False,
    )
    monkeypatch.setattr(settings, "wapp_fernet_key", Fernet.generate_key().decode())


def test_get_config_token_ilegivel_mostra_aviso(client_autenticado, monkeypatch):
    _cadastrar_e_trocar_a_chave(client_autenticado, monkeypatch)
    resp = client_autenticado.get("/identity/configuracoes/whatsapp")
    assert resp.status_code == 200
    assert "Token cadastrado, mas não pôde ser lido" in resp.text
    assert "Módulo inativo" not in resp.text


def test_post_config_com_erro_e_token_ilegivel_mostra_o_aviso_da_abertura(client_autenticado, monkeypatch):
    _cadastrar_e_trocar_a_chave(client_autenticado, monkeypatch)
    resp = client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "", "wapp_phone_id": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Token cadastrado, mas não pôde ser lido" in resp.text
    assert "Módulo inativo" not in resp.text
