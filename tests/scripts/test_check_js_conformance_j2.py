import pytest

import scripts.check_js_conformance as cjc


def _html(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_tmpl_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "TMPL_DIR", tmp_path)


def test_script_com_src_nao_e_violacao(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", '<script src="/static/js/qion.js"></script>\n')
    assert cjc.check_j2() == []


def test_script_inline_sem_exempt_e_violacao(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", "<script>\nconsole.log('x');\n</script>\n")
    viols = cjc.check_j2()
    assert len(viols) == 1
    assert "pagina.html:1" in viols[0]
    assert "(J2)" in viols[0]


def test_script_inline_com_js_exempt_e_violacao(monkeypatch, tmp_path):
    # Item 24.120: a CSP bloqueia código escrito no HTML; a exceção js-exempt deixou de existir
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(
        tmp_path,
        "pagina.html",
        "{# js-exempt: jinja2-vars #}\n<script>\nconst x = {{ valor }};\n</script>\n",
    )
    viols = cjc.check_j2()
    assert len(viols) == 1
    assert "pagina.html:2" in viols[0]


def test_script_de_dados_json_nao_e_violacao(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(
        tmp_path,
        "pagina.html",
        '<script type="application/json" id="dados-pagina">{{ {"id": 1} | tojson }}</script>\n',
    )
    assert cjc.check_j2() == []


def test_script_inline_na_mesma_linha_de_um_script_com_src_e_violacao(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", '<script src="/static/js/a.js"></script><script>x();</script>\n')
    assert len(cjc.check_j2()) == 1


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param("<p>a</p>\n<script\n>\nx();\n</script>\n", id="fecha-na-linha-de-baixo"),
        pytest.param("<p>a</p>\n<script\n    defer\n>x();</script>\n", id="atributo-em-outra-linha"),
        pytest.param('<p>a</p>\n<script data-src="/a.js">x();</script>\n', id="data-src-nao-e-src"),
        pytest.param('<p>a</p>\n<script data-x="a>b">x();</script>\n', id="maior-que-dentro-de-aspas"),
        # Item 24.154: src= e type= dentro do valor de outro atributo não são atributos.
        pytest.param('<p>a</p>\n<script title="x src=y">x();</script>\n', id="src-no-valor-de-outro-atributo"),
        pytest.param('<p>a</p>\n<script data-t="type=application/json">x();</script>\n', id="json-no-valor-de-outro"),
    ],
)
def test_script_com_codigo_em_forma_aceita_pelo_navegador_e_violacao(monkeypatch, tmp_path, conteudo):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", conteudo)
    viols = cjc.check_j2()
    assert len(viols) == 1
    assert "pagina.html:2" in viols[0]


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param("<script\n    defer\n    src='/static/js/a.js'\n></script>\n", id="src-em-outra-linha"),
        pytest.param("<script type='application/json' id='dados'>{}</script>\n", id="json-com-aspas-simples"),
        pytest.param('<script\n    type="application/json"\n>{}</script>\n', id="json-em-outra-linha"),
    ],
)
def test_script_sem_codigo_em_varias_linhas_ou_aspas_simples_nao_e_violacao(monkeypatch, tmp_path, conteudo):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", conteudo)
    assert cjc.check_j2() == []
