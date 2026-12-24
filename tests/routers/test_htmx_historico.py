# Item 3.43: a página não guarda a lista no localStorage do navegador ao paginar (histórico do htmx).
def test_pagina_desliga_o_cache_do_historico_do_htmx(client_autenticado):
    resp = client_autenticado.get("/pessoas/")

    assert resp.status_code == 200
    assert """<meta name="htmx-config" content='{"historyCacheSize":0,"allowEval":false}'>""" in resp.text


def test_configuracao_do_htmx_vem_antes_do_script_do_htmx(client_autenticado):
    texto = client_autenticado.get("/pessoas/").text

    assert 'name="htmx-config"' in texto
    assert texto.index('name="htmx-config"') < texto.index("/static/vendor/htmx/htmx.min.js")


def test_modulo_htmx_apaga_a_copia_do_historico_ja_gravada(client_autenticado):
    resp = client_autenticado.get("/static/js/modules/htmx.js")

    assert resp.status_code == 200
    assert "localStorage.removeItem('htmx-history-cache')" in resp.text


# Item 19.171: no Voltar sem cópia guardada o htmx 1.9 não lê o HX-Redirect; o módulo leva a aba ao destino.
def test_modulo_htmx_leva_a_aba_ao_destino_no_voltar_sem_sessao(client_autenticado):
    texto = client_autenticado.get("/static/js/modules/htmx.js").text

    assert "document.addEventListener('htmx:historyCacheMissLoad', (evt) => {" in texto
    assert "const destino = evt.detail.xhr.getResponseHeader('HX-Redirect');" in texto
    assert "if (destino) window.location.assign(destino);" in texto
