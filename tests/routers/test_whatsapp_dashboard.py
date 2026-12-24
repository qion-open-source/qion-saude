def test_get_whatsapp_retorna_html(client_autenticado):
    resp = client_autenticado.get("/whatsapp/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_whatsapp_sem_barra_redireciona_ou_200(client_autenticado):
    resp = client_autenticado.get("/whatsapp", follow_redirects=True)
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_whatsapp_nao_configurado_sem_link_de_credenciais(client_autenticado):
    resp = client_autenticado.get("/whatsapp/")
    assert resp.status_code == 200
    assert "Configure as credenciais em Configurações → WhatsApp Business." in resp.text
    assert "/identity/configuracoes/whatsapp" not in resp.text


def test_get_whatsapp_configurado_sem_link_de_credenciais(client_autenticado):
    client_autenticado.post(
        "/identity/configuracoes/whatsapp",
        data={"wapp_token": "token_ficticio_teste", "wapp_phone_id": "123456"},
        follow_redirects=False,
    )
    resp = client_autenticado.get("/whatsapp/")
    assert resp.status_code == 200
    assert "Editar credenciais" not in resp.text
    assert "/identity/configuracoes/whatsapp" not in resp.text


def test_whatsapp_contador_de_templates_escuta_a_sincronizacao(client_autenticado):
    resp = client_autenticado.get("/whatsapp/")
    assert resp.status_code == 200
    assert 'id="whatsapp-total-templates"' in resp.text
    assert 'hx-get="/whatsapp/templates/total"' in resp.text
    assert 'hx-trigger="templatesSincronizados from:body"' in resp.text


def test_whatsapp_templates_total_devolve_a_contagem(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes) "
        "VALUES ('meta-total', 'tpl_total', 'pt_BR', 'UTILITY', 'APPROVED', '[]')"
    )
    db_conn_com_dados.commit()
    esperado = db_conn_com_dados.execute("SELECT COUNT(*) FROM wapp_templates").fetchone()[0]
    resp = client_autenticado.get("/whatsapp/templates/total")
    assert resp.status_code == 200
    assert resp.text == str(esperado)


def test_whatsapp_templates_total_bloqueia_colaborador(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-total@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/whatsapp/templates/total")
    assert resp.status_code == 403
