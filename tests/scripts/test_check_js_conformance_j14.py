import scripts.check_js_conformance as cjc


def _js(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_js_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path)


def test_url_repetida_em_2_arquivos_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "fetch('/pessoas/novo-inline');\n")
    _js(tmp_path, "b.js", "const u = '/pessoas/novo-inline';\n")
    viols = cjc.check_j14()
    assert len(viols) == 1
    assert "(url)" in viols[0]


def test_mensagem_ao_usuario_repetida_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    msg = "showToast('Erro de conexão. Tente novamente.', 'error');\n"
    _js(tmp_path, "a.js", msg)
    _js(tmp_path, "b.js", msg)
    viols = cjc.check_j14()
    assert len(viols) == 1 and "(msg)" in viols[0]


def test_abort_error_e_id_erro_sao_categorias(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "if (e.name === 'AbortError') {}\ndocument.getElementById('erro-conteudo');\n")
    _js(tmp_path, "b.js", "if (x === 'AbortError') {}\nconst el = document.getElementById('erro-conteudo');\n")
    cats = {v.split("(")[1].split(")")[0] for v in cjc.check_j14()}
    assert cats == {"erro-js", "id-erro"}


def test_id_dom_generico_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "getElementById('pessoa-id');\ngetElementById('form-msg');\n")
    _js(tmp_path, "b.js", "getElementById('pessoa-id');\ngetElementById('form-msg');\n")
    assert cjc.check_j14() == []


def test_use_strict_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "(function () {\n    'use strict';\n}());\n")
    _js(tmp_path, "b.js", "(function () {\n    'use strict';\n}());\n")
    assert cjc.check_j14() == []


def test_string_so_num_arquivo_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "fetch('/atendimento');\n")
    assert cjc.check_j14() == []


def test_noqa_j14_suprime(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "fetch('/atendimento');  // noqa: J14\n")
    _js(tmp_path, "b.js", "fetch('/atendimento');\n")
    assert cjc.check_j14() == []


def test_string_em_comentario_e_ignorada(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "// veja '/atendimento' aqui\nconst x = 1;\n")
    _js(tmp_path, "b.js", "fetch('/atendimento');\n")
    assert cjc.check_j14() == []
