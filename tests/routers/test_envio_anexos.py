from app.services import arquivos_util


def _js(client, caminho):
    resp = client.get(caminho)
    assert resp.status_code == 200
    return resp.text


def test_limite_por_envio_fica_abaixo_do_corte_da_cloudflare():
    assert arquivos_util.MAX_BYTES_POR_ENVIO == 100 * 1024 * 1024 - 64 * 1024
    assert arquivos_util.MAX_BYTES_POR_ENVIO < 104_857_601
    assert arquivos_util.limites_envio_navegador() == {
        "max_arquivo": 20 * 1024 * 1024,
        "max_grande": 100 * 1024 * 1024,
        "max_envio": 100 * 1024 * 1024 - 64 * 1024,
        "extensoes_grandes": ".mp4,.rar,.stl",
    }


def test_envio_anexos_js_confere_tamanho_mostra_progresso_e_avisa_falha(client):
    js = _js(client, "/static/js/modules/envio-anexos.js")

    assert "const problema = conferirTamanho(_arquivos(form), _limites(caixa));" in js
    assert "evt.preventDefault();" in js
    assert "evt.detail.xhr.upload.addEventListener('progress'" in js
    assert "i.value = '';" in js
    assert "Nada foi enviado." in js
    assert "O envio não terminou: a conexão caiu ou o envio passou de" in js
    assert "e foi recusado. Envie em partes menores." in js


def test_htmx_js_deixa_falha_de_envio_de_anexos_para_o_aviso_da_tela(client):
    js = _js(client, "/static/js/modules/htmx.js")

    assert "if (status >= 400 && _ehEnvioAnexos(evt.detail.elt)) return;" in js
    assert "        if (_ehEnvioAnexos(evt.detail.elt)) return;\n        QiON.UI.showToast('Sem conexão" in js


def test_progresso_do_envio_mostra_enviado_e_total_pelo_format_js(client):
    js = _js(client, "/static/js/modules/envio-anexos.js")

    assert "${QiON.Format.fmtMbParaBaixo(e.loaded)} de `" in js
    assert "${QiON.Format.fmtMbParaCima(e.total)}${estimativa}`;" in js
