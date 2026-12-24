import scripts.check_js_conformance as cjc


def _js(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_js_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path)


def test_const_let_nao_e_violacao(monkeypatch, tmp_path):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "modulo.js", "const x = 1;\nlet y = 2;\n")
    assert cjc.check_j1() == []


def test_var_solto_e_violacao(monkeypatch, tmp_path):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "legado.js", "var x = 1;\n")
    viols = cjc.check_j1()
    assert len(viols) == 1
    assert "legado.js:1" in viols[0]
    assert "(J1)" in viols[0]


def test_var_dentro_de_css_var_nao_e_violacao(monkeypatch, tmp_path):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "tema.js", "el.style.setProperty('--cor', 'var(--acento)');\n")
    assert cjc.check_j1() == []


def test_var_em_comentario_nao_e_violacao(monkeypatch, tmp_path):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "comentado.js", "// var x = 1; (legado, não migrado)\nconst x = 2;\n")
    assert cjc.check_j1() == []


def test_sw_js_e_excluido(monkeypatch, tmp_path):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "sw.js", "var CACHE_NAME = 'v1';\n")
    assert cjc.check_j1() == []
