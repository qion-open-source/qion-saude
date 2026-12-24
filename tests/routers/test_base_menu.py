def test_menu_administrador_mostra_todos_os_itens(client_autenticado):
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'href="/pessoas"' in resp.text
    assert 'href="/pacientes"' in resp.text
    assert 'href="/pessoas-juridicas"' in resp.text
    assert 'href="/servicos"' in resp.text
    assert 'href="/calendario"' in resp.text
    assert 'href="/mensageria/chat"' in resp.text
    assert 'id="group-modelos"' in resp.text
    assert 'href="/prontuarios/modelos/"' in resp.text
    assert 'href="/documentos/modelos/"' in resp.text
    assert 'href="/pops/"' in resp.text
    assert 'href="/identity/usuarios/"' in resp.text


def test_menu_colaborador_oculta_empresas_mas_mostra_resto(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'href="/pessoas"' in resp.text
    assert 'href="/pacientes"' in resp.text
    assert 'href="/pessoas-juridicas"' not in resp.text
    assert 'href="/servicos"' in resp.text
    assert 'href="/calendario"' in resp.text
    assert 'href="/mensageria/chat"' in resp.text
    assert 'id="group-modelos"' in resp.text
    assert 'href="/pops/"' in resp.text


def test_menu_profissional_oculta_itens_restritos(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/dashboard")
    assert resp.status_code == 200
    assert 'href="/pessoas"' not in resp.text
    assert 'href="/pacientes"' not in resp.text
    assert 'href="/pessoas-juridicas"' not in resp.text
    assert 'href="/servicos"' not in resp.text
    assert 'href="/calendario"' not in resp.text
    assert 'href="/mensageria/chat"' not in resp.text
    assert 'id="group-cadastros"' not in resp.text
    assert 'href="/identity/usuarios/"' not in resp.text
    assert 'href="/prontuarios/modelos/"' not in resp.text
    assert 'href="/documentos/modelos/"' not in resp.text
    # Grupo "Modelos" inteiro (cabeçalho + corpo) some para profissional: D4 revogada, o
    # módulo de POPs (assim como Evolução/Documentos) agora é bloqueado para esse papel.
    assert 'id="group-modelos"' not in resp.text
    assert 'href="/pops/"' not in resp.text


def test_configuracoes_administrador_mostra_empresa(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Dados da Empresa (PJ)" in resp.text


def test_configuracoes_badge_desenvolvimento(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Ambiente de Desenvolvimento - Versão" in resp.text
    assert "badge-warning" in resp.text


def test_configuracoes_badge_producao_vps(client_autenticado, monkeypatch):
    import app.routers.identity as identity_router

    monkeypatch.setattr(identity_router.settings, "secure_cookies", True)
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Ambiente de Produção - Versão" in resp.text
    assert "badge-info" in resp.text
    assert "Ambiente de Desenvolvimento" not in resp.text


def test_configuracoes_badge_exibe_versao_de_settings(client_autenticado, monkeypatch):
    import app.routers.identity as identity_router

    monkeypatch.setattr(identity_router.settings, "versao", "9.9.9")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Versão 9.9.9" in resp.text


def test_configuracoes_colaborador_oculta_empresa_e_mensageria(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Dados da Empresa (PJ)" not in resp.text
    assert "Mensageria" not in resp.text


def test_sidebar_sem_fechar_servidor_em_desenvolvimento(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'action="/identity/fechar"' not in resp.text
    assert "O servidor será interrompido" not in resp.text
