import scripts.check_js_conformance as cjc


def _arquivo(raiz, nome, conteudo):
    p = raiz / nome
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(conteudo, encoding="utf-8")
    return p


def _usar_raiz(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path / "js")
    monkeypatch.setattr(cjc, "TMPL_DIR", tmp_path / "templates")
    (tmp_path / "js").mkdir()
    (tmp_path / "templates").mkdir()


_NAVEGA_SEM_OK = """fetch('/x/status', { method: 'POST' })
    .then(resp => { window.location.href = resp.headers.get('HX-Redirect') || resp.url; });
"""

_NAVEGA_COM_OK = """fetch('/x/status', { method: 'POST' }).then(async (resp) => {
    if (!resp.ok) { QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Falhou.'), 'error'); return; }
    window.location.href = resp.url;
});
"""


def test_navegar_para_a_url_do_fetch_sem_olhar_ok_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "templates/tela.html", "<script>\n" + _NAVEGA_SEM_OK + "</script>\n")
    viols = cjc.check_j15()
    assert len(viols) == 1
    assert "templates/tela.html:3" in viols[0].replace("\\", "/")


def test_navegar_depois_de_olhar_ok_nao_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _NAVEGA_COM_OK)
    assert cjc.check_j15() == []


def test_alert_em_js_e_em_template_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "resp.json().then((d) => alert(d.erro));\n")
    _arquivo(tmp_path, "templates/tela.html", "<script>\nalert('Erro ao finalizar.');\n</script>\n")
    assert len(cjc.check_j15()) == 2


def test_classe_alert_e_window_alert_de_outro_objeto_nao_sao_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "templates/tela.html", '<div class="alert alert-danger">x</div>\n<p>modal.alert(</p>\n')
    assert cjc.check_j15() == []


def test_noqa_j15_suprime(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "alert('teste');  // noqa: J15 -- motivo\n")
    assert cjc.check_j15() == []


def test_sw_js_fica_de_fora(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/sw.js", "alert('x');\n")
    assert cjc.check_j15() == []


# ── item 1.17: `return` quando resp.ok é falso, sem mostrar o motivo ─────────

_SAI_CALADO = """async function carregar() {
    const resp = await fetch('/x/conteudo');
    if (!resp.ok) return;
    return resp.json();
}
"""

_SAI_COM_AVISO = """async function carregar() {
    const resp = await fetch('/x/conteudo');
    if (!resp.ok) {
        QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Falhou.'), 'error');
        return;
    }
    return resp.json();
}
"""

_SAI_COM_MOTIVO_NA_TELA = """async function enviar() {
    const resp = await fetch('/x/salvar', { method: 'POST' });
    const json = await resp.json();
    if (!resp.ok) {
        erroEl.textContent = json.erro || 'Falhou.';
        return;
    }
}
"""


def test_return_calado_quando_ok_e_falso_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _SAI_CALADO)
    viols = cjc.check_j15()
    assert len(viols) == 1
    assert "js/pagina.js:3" in viols[0].replace("\\", "/")


def test_return_de_lista_vazia_na_mesma_linha_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    linha = "fetch('/x/buscar').then(r => { if (!r.ok) return []; return r.json(); });\n"
    _arquivo(tmp_path, "templates/tela.html", "<script>\n" + linha + "</script>\n")
    viols = cjc.check_j15()
    assert len(viols) == 1
    assert "templates/tela.html:2" in viols[0].replace("\\", "/")


def test_return_depois_do_aviso_ou_do_motivo_na_tela_nao_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _SAI_COM_AVISO)
    _arquivo(tmp_path, "js/outra.js", _SAI_COM_MOTIVO_NA_TELA)
    assert cjc.check_j15() == []


def test_throw_quando_ok_e_falso_nao_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "fetch('/x').then((r) => { if (!r.ok) throw new Error('falhou'); });\n")
    assert cjc.check_j15() == []


def test_noqa_j15_suprime_return_calado(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "    if (!resp.ok) return;  // noqa: J15 -- motivo\n")
    assert cjc.check_j15() == []


# ── item 1.41: .json() sem olhar resp.ok e .catch vazio ─────────────────────


def test_then_que_so_le_o_json_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "fetch('/x').then((r) => r.json()).then((d) => mostrar(d));\n")
    _arquivo(tmp_path, "templates/tela.html", "<script>\nfetch('/y')\n    .then(r => r.json())\n</script>\n")
    viols = [v.replace("\\", "/") for v in cjc.check_j15()]
    assert len(viols) == 2
    assert any("js/pagina.js:1" in v for v in viols)
    assert any("templates/tela.html:3" in v for v in viols)


def test_ternario_que_devolve_vazio_sem_aviso_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "fetch('/x/buscar').then((r) => r.ok ? r.json() : []);\n")
    viols = cjc.check_j15()
    assert len(viols) == 1
    assert "js/pagina.js:1" in viols[0].replace("\\", "/")


def test_catch_vazio_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", "fetch('/x').then(tratar).catch(() => {});\n")
    _arquivo(tmp_path, "js/outra.js", "fetch('/y').then(tratar).catch((e) => { });\n")
    assert len(cjc.check_j15()) == 2


def test_json_depois_de_olhar_ok_e_catch_com_corpo_nao_sao_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _NAVEGA_COM_OK)
    linhas = (
        "fetch('/x').then((r) => r.json().then((data) => ({ ok: r.ok, data })));\n"
        "fetch('/y').then((r) => (!r.ok || r.redirected) ? [] : r.json().catch(() => []));\n"
        "fetch('/z').then(tratar).catch(() => { QiON.UI.showToast('Erro de rede.', 'error'); });\n"
    )
    _arquivo(tmp_path, "js/outra.js", linhas)
    assert cjc.check_j15() == []


def test_noqa_j15_suprime_json_sem_ok_e_catch_vazio(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    linhas = (
        "fetch('/x').then((r) => r.json());  // noqa: J15 -- motivo\n"
        "fetch('/y').then(tratar).catch(() => {});  // noqa: J15 -- motivo\n"
    )
    _arquivo(tmp_path, "js/pagina.js", linhas)
    assert cjc.check_j15() == []


# ── item 1.44: .text() da resposta posto na tela sem olhar ok e redirected ──

_TEXTO_NA_TELA_SEM_OK = """async function analisar() {
    const resp = await fetch('/x/importar/analisar', { method: 'POST' });
    container.innerHTML = await resp.text();
}
"""

_TEXTO_NA_TELA_SEM_REDIRECTED = """async function remover() {
    const resp = await fetch('/x/remover', { method: 'POST' });
    if (!resp.ok) {
        QiON.UI.showToast(await QiON.UI.mensagemErro(resp, 'Falhou.'), 'error');
        return;
    }
    container.innerHTML = await resp.text();
}
"""

_TEXTO_NA_TELA_COM_OK = """async function analisar() {
    const resp = await fetch('/x/importar/analisar', { method: 'POST' });
    if (!resp.ok || resp.redirected) {
        mostrarErro(await QiON.UI.mensagemErro(resp, 'Falhou.'));
        return;
    }
    container.innerHTML = await resp.text();
}
"""


def test_texto_da_resposta_na_tela_sem_olhar_ok_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _TEXTO_NA_TELA_SEM_OK)
    _arquivo(tmp_path, "templates/tela.html", "<script>\n" + _TEXTO_NA_TELA_SEM_REDIRECTED + "</script>\n")
    viols = [v.replace("\\", "/") for v in cjc.check_j15()]
    assert len(viols) == 2
    assert any("js/pagina.js:3" in v for v in viols)
    assert any("templates/tela.html:8" in v for v in viols)


def test_texto_na_tela_depois_de_olhar_ok_e_redirected_nao_e_violacao(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    _arquivo(tmp_path, "js/pagina.js", _TEXTO_NA_TELA_COM_OK)
    _arquivo(tmp_path, "js/outra.js", "const corpo = await resp.text();\n")
    assert cjc.check_j15() == []


def test_noqa_j15_suprime_texto_na_tela(tmp_path, monkeypatch):
    _usar_raiz(monkeypatch, tmp_path)
    linhas = "const resp = await fetch('/x');\ncontainer.innerHTML = await resp.text();  // noqa: J15 -- motivo\n"
    _arquivo(tmp_path, "js/pagina.js", linhas)
    assert cjc.check_j15() == []
