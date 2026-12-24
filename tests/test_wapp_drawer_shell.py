"""Testes do shell global do painel flutuante do WhatsApp (Lote 7)."""

from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel


def test_gatilho_aparece_para_administrador_em_pagina_qualquer(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="btn-wapp-drawer"' in resp.text
    assert 'id="global-drawer"' in resp.text


def test_gatilho_nao_aparece_para_profissional(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-drawer@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="btn-wapp-drawer"' not in resp.text
    assert 'id="global-drawer"' not in resp.text


def test_drawer_global_nao_renderiza_na_propria_pagina_de_chat(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert 'id="btn-wapp-drawer"' not in resp.text
    assert 'id="global-drawer"' not in resp.text
    # A própria página tem seus IDs normalmente (sem duplicação vinda do drawer)
    assert resp.text.count('id="chat-painel"') == 1
    assert resp.text.count('id="modal-nova-mensagem"') == 1


def test_drawer_fechado_por_padrao_sem_cookie(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'class="wapp-drawer-open"' not in resp.text
    assert 'hx-trigger="load"' not in resp.text


def test_drawer_pre_aberto_via_cookie_dispara_hx_trigger_load(client_autenticado):
    client_autenticado.cookies.set("qion_wapp_drawer_open", "1")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'class="wapp-drawer-open"' in resp.text
    assert 'hx-get="/mensageria/chat/drawer"' in resp.text
    assert 'hx-trigger="load"' in resp.text


def test_wapp_drawer_largura_padrao_sem_cookie(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'data-wapp-drawer-w="720"' in resp.text
    # valor entregue via data-attr, não por style inline nem aria-valuenow
    # templados (axe aria-valid-attr-value / webhint no-inline-styles no
    # template bruto); o aria-valuenow do resizer é placeholder estático que o
    # JS sobrescreve no load.
    assert 'style="--wapp-drawer-w' not in resp.text
    assert 'aria-valuenow="720"' in resp.text


def test_wapp_drawer_largura_persistida_via_cookie(client_autenticado):
    client_autenticado.cookies.set("qion_wapp_drawer_w", "560")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'data-wapp-drawer-w="560"' in resp.text
    # aria-valuenow no HTML permanece o placeholder estático — a largura
    # persistida só chega ao resizer via JS (_inicializarLargura).
    assert 'aria-valuenow="720"' in resp.text


def test_wapp_drawer_largura_cookie_nao_numerico_cai_no_default(client_autenticado):
    client_autenticado.cookies.set("qion_wapp_drawer_w", "abc")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'data-wapp-drawer-w="720"' in resp.text


def test_wapp_drawer_largura_cookie_abaixo_do_minimo_cai_no_default(client_autenticado):
    client_autenticado.cookies.set("qion_wapp_drawer_w", "100")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'data-wapp-drawer-w="720"' in resp.text


def test_wapp_drawer_largura_cookie_acima_do_maximo_cai_no_default(client_autenticado):
    client_autenticado.cookies.set("qion_wapp_drawer_w", "5000")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'data-wapp-drawer-w="720"' in resp.text


def test_wapp_drawer_resizer_aparece_com_drawer_e_some_para_profissional(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="global-drawer-resizer"' in resp.text

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-drawer-resizer@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert 'id="global-drawer-resizer"' not in resp.text


def test_chat_painel_js_carrega_globalmente(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "/static/js/modules/chat-painel.js" in resp.text
    assert "/static/js/pages/mensageria-chat.js" not in resp.text


def test_mensageria_selecionar_pessoa_e_chat_nova_mensagem_carregam_globalmente(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "/static/js/modules/mensageria-selecionar-pessoa.js" in resp.text
    assert "/static/js/modules/chat-nova-mensagem.js" in resp.text


def test_cadastro_rapido_pessoa_js_carrega_globalmente(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "/static/js/modules/cadastro-rapido-pessoa.js" in resp.text


def test_modelo_form_validacao_js_carrega_globalmente(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "/static/js/modules/modelo-form-validacao.js" in resp.text
