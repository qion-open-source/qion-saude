import scripts.check_js_conformance as cjc


def _js(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_js_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path)


def test_iife_simples_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "modulo.js", "(function () {\n    'use strict';\n    const x = 1;\n}());\n")
    assert cjc.check_j3() == []


def test_iife_de_namespace_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "chat-painel.js", "QiON.ChatPainel = (function () {\n    'use strict';\n    return {};\n}());\n")
    assert cjc.check_j3() == []


def test_comentario_antes_da_iife_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(
        tmp_path,
        "com-comentario.js",
        "// cabeçalho explicativo\n/* bloco\n   multilinha */\n(function () {\n    'use strict';\n}());\n",
    )
    assert cjc.check_j3() == []


def test_funcao_solta_no_topo_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "solta.js", "'use strict';\nfunction foo() {\n    return 1;\n}\n")
    viols = cjc.check_j3()
    assert len(viols) == 1
    assert "solta.js:1" in viols[0]
    assert "(J3)" in viols[0]


def test_qion_js_e_sw_js_sao_excluidos_por_nome(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "qion.js", "window.QiON = window.QiON || {};\n")
    _js(tmp_path, "sw.js", "const SHELL_V = 'v14';\nself.addEventListener('install', () => {});\n")
    assert cjc.check_j3() == []


def test_noqa_j3_suprime_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "excecao.js", "// noqa: J3 -- exceção justificada\nconst x = 1;\n")
    assert cjc.check_j3() == []
