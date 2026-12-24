"""TC-033-10: smoke tests do router dashboard."""


def test_dashboard_index_autenticado_retorna_200(client_autenticado):
    resp = client_autenticado.get("/dashboard/")
    assert resp.status_code == 200


def test_dashboard_bloco_agendamentos_retorna_html_partial(client_autenticado):
    resp = client_autenticado.get("/dashboard/agendamentos/bloco/hoje")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")


def test_dashboard_bloco_documentos_tem_cartao_importado(client_autenticado):
    resp = client_autenticado.get("/dashboard/documentos/bloco/hoje")
    assert resp.status_code == 200
    assert "periodo-cards--5col" in resp.text
    assert "/documentos/?status=importado&amp;data_inicio=" in resp.text
    assert "Importado" in resp.text


def test_dashboard_bloco_periodo_invalido_retorna_404(client_autenticado):
    resp = client_autenticado.get("/dashboard/agendamentos/bloco/invalido")
    assert resp.status_code == 404


def test_dashboard_administrador_mostra_aba_mensagens(client_autenticado):
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'id="tab-mensagens"' in resp.text
    assert 'data-acao="switchDashTab" data-acao-args=\'["mensagens"]\'' in resp.text


def test_dashboard_colaborador_mostra_aba_mensagens(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab_dash@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'id="tab-mensagens"' in resp.text


def test_dashboard_profissional_oculta_aba_mensagens(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_dash@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'id="tab-mensagens"' not in resp.text
    assert "switchDashTab('mensagens'" not in resp.text
