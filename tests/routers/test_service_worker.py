import re


def _sw(client):
    resp = client.get("/sw.js")
    assert resp.status_code == 200
    return resp.text


def test_sw_limite_de_tempo_vale_so_para_arquivos_estaticos(client):
    sw = _sw(client)

    assert "setTimeout(() => ctrl.abort(), 8000)" not in sw
    assert sw.count("setTimeout(") == 1
    assert "estatico ? setTimeout(() => ctrl.abort(), LIMITE_ESTATICO_MS) : null" in sw


def test_sw_copia_guardada_de_pagina_sai_marcada_como_desatualizada(client):
    sw = _sw(client)

    assert "if (cached) return estatico ? cached : marcarCopiaGuardada(cached);" in sw
    assert "X-Toast-Warning" not in sw
    assert "pode estar desatualizada" in sw
    assert '<div class="alert alert-warning" role="status">' in sw


def test_sw_nao_intercepta_a_midia_recebida_do_whatsapp(client):
    sw = _sw(client)

    assert "    if (url.pathname.startsWith('/mensageria/chat/midia/')) return;" in sw


def test_sw_nao_intercepta_anexos_de_paciente_e_de_atendimento(client):
    sw = _sw(client)

    m = re.search(r"    if \(/(.+)/\.test\(url\.pathname\)\) return;", sw)
    assert m is not None
    regra = re.compile(m.group(1))
    assert regra.search("/pacientes/12/anexos/3/preview")
    assert regra.search("/pacientes/12/anexos/3/baixar")
    assert regra.search("/atendimento/5/anexos/9/preview")
    assert regra.search("/atendimento/5/anexos/9/baixar")
    assert not regra.search("/pacientes/12")
    assert not regra.search("/pacientes/12/perfil-clinico/galeria")
    assert not regra.search("/atendimento/5/anexos/9/editar-data")
    assert not regra.search("/documentos/1/pdf")


def test_sw_versao_do_cache_e_v23(client):
    assert "const SHELL_V = 'v23';" in _sw(client)


def test_sw_refaz_pedido_sem_opcoes_fora_dos_arquivos_estaticos(client):
    sw = _sw(client)

    assert "const response = estatico ? await fetch(req, { signal: ctrl.signal }) : await fetch(req);" in sw
    assert sw.count("fetch(req, {") == 1


def test_sw_nao_guarda_nem_le_do_cache_parcial_htmx(client):
    sw = _sw(client)

    assert "if (response.ok && !isHtmx && (estatico || ehPaginaHtml(response))) {" in sw
    assert "const cached = isHtmx ? undefined : await caches.match(req);" in sw
    assert sw.count(".put(req, response.clone())") == 1


def test_sw_guarda_so_pagina_html_e_arquivo_estatico(client):
    sw = _sw(client)

    assert "function ehPaginaHtml(response) {" in sw
    assert "return (response.headers.get('Content-Type') || '').startsWith('text/html');" in sw
    assert "if (url.pathname.startsWith('/atendimento/eventos')) return;" not in sw
