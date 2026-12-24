import scripts.check_js_conformance as cjc


def _js(tmp_path, name, content):
    p = tmp_path / "app" / "static" / "js" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _html(tmp_path, name, content):
    p = tmp_path / "app" / "templates" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _prep(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path / "app" / "static" / "js")
    monkeypatch.setattr(cjc, "TMPL_DIR", tmp_path / "app" / "templates")
    (tmp_path / "app" / "templates").mkdir(parents=True, exist_ok=True)


def test_funcao_referenciada_em_html_nao_e_dead_code(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "pagina.js", "function abrirModal() {\n    return 1;\n}\n")
    _html(tmp_path, "pagina.html", '<button onclick="abrirModal()">Abrir</button>\n')
    assert cjc.check_j5() == []


def test_funcao_sem_nenhuma_referencia_e_dead_code(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "pagina.js", "function funcaoOrfa() {\n    return 1;\n}\n")
    viols = cjc.check_j5()
    assert len(viols) == 1
    assert "funcaoOrfa" in viols[0]
    assert "(J5)" in viols[0]


def test_funcao_referenciada_em_outro_js_nao_e_dead_code(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "utils.js", "function ajudante() {\n    return 1;\n}\n")
    _js(tmp_path, "pagina.js", "document.addEventListener('click', ajudante);\n")
    assert cjc.check_j5() == []


def test_window_alias_referenciado_nao_e_dead_code(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "pagina.js", "window.fecharModal = function () {\n    return 1;\n};\n")
    _html(tmp_path, "pagina.html", '<button onclick="fecharModal()">Fechar</button>\n')
    assert cjc.check_j5() == []


def test_funcao_definida_so_em_sw_js_nao_e_avaliada(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "sw.js", "function instalarCache() {\n    return 1;\n}\n")
    assert cjc.check_j5() == []


def test_funcao_indentada_nao_e_top_level_e_e_ignorada(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "pagina.js", "(function () {\n    function interna() {\n        return 1;\n    }\n}());\n")
    assert cjc.check_j5() == []


def test_window_alias_sem_nenhuma_referencia_e_dead_code(monkeypatch, tmp_path):
    _prep(monkeypatch, tmp_path)
    _js(tmp_path, "pagina.js", "window.aliasOrfao = function () {\n    return 1;\n};\n")
    viols = cjc.check_j5()
    assert len(viols) == 1
    assert "aliasOrfao" in viols[0]
    assert "(J5)" in viols[0]
