import pytest

import scripts.check_js_conformance as cjc


def _mk(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path / "js")
    monkeypatch.setattr(cjc, "TMPL_DIR", tmp_path / "tmpl")
    (tmp_path / "js").mkdir()
    (tmp_path / "tmpl").mkdir()


def _com_alias(tmp_path):
    _mk(tmp_path, "js/ui.js", "(function () {\n    window.abrirModal = function () {};\n}());\n")


def test_data_acao_com_alias_em_js_estatico_nao_e_violacao(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", '<button data-acao="abrirModal" data-acao-args=\'["m"]\'>x</button>\n')
    assert cjc.check_j4() == []


def test_data_acao_sem_alias_em_lugar_nenhum_e_violacao(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _mk(tmp_path, "js/ui.js", "(function () {}());\n")
    _mk(tmp_path, "tmpl/pagina.html", '<button data-acao="fazerAlgoInexistente">x</button>\n')
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "fazerAlgoInexistente" in viols[0]
    assert "(J4)" in viols[0]


def test_data_ao_mudar_sem_alias_e_violacao(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", '<select data-ao-mudar="trocarTipo"></select>\n')
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "trocarTipo" in viols[0]


def test_alias_em_bloco_script_do_template_nao_conta(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _mk(
        tmp_path,
        "tmpl/pagina.html",
        '<script>\n    window.semArquivo = function () {};\n</script>\n<button data-acao="semArquivo">x</button>\n',
    )
    assert len(cjc.check_j4()) == 1


def test_print_nativo_nao_exige_alias(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", '<button data-acao="print">imprimir</button>\n')
    assert cjc.check_j4() == []


@pytest.mark.parametrize(
    "linha",
    [
        "<button onclick=\"abrirModal('m')\">x</button>",
        '<select onchange="abrirModal()"></select>',
        "<div onclick=\"if(event.target===this)abrirModal('m')\">x</div>",
        "<button onclick=\"document.getElementById('x').value='1'\">x</button>",
        "<div hx-on::after-swap=\"abrirModal('m')\"></div>",
        "<div data-hx-on::after-swap=\"abrirModal('m')\"></div>",
        '<div hx-get="/x" hx-trigger="every 30s [document.visibilityState===\'visible\']"></div>',
    ],
)
def test_codigo_escrito_em_atributo_e_violacao_mesmo_com_alias(tmp_path, monkeypatch, linha):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", linha + "\n")
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "pagina.html:1" in viols[0]
    assert "(J4)" in viols[0]


def test_hx_trigger_sem_filtro_nao_e_violacao(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", '<div hx-get="/x" hx-trigger="pollVisivel, chatLido from:body"></div>\n')
    assert cjc.check_j4() == []


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param("<button\nonclick=\"abrirModal('m')\">x</button>\n", id="onclick-no-comeco-da-linha"),
        pytest.param('<button\n    class="a"onclick="abrirModal()">x</button>\n', id="onclick-colado-na-aspa"),
        pytest.param('<p>a</p>\n<button onclick\n="abrirModal()">x</button>\n', id="igual-na-linha-de-baixo"),
        pytest.param('<p>a</p>\n<div hx-trigger="every 30s\n    [aberto()]"></div>\n', id="filtro-em-outra-linha"),
        pytest.param("<p>a</p>\n<div hx-trigger='keyup from:\"#b\" [aberto()]'></div>\n", id="filtro-aspas-misturadas"),
        pytest.param("<p>a</p>\n<div hx-trigger=click[aberto()]></div>\n", id="filtro-sem-aspas"),
    ],
)
def test_codigo_em_forma_aceita_pelo_navegador_e_violacao(tmp_path, monkeypatch, conteudo):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", conteudo)
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "pagina.html:2" in viols[0]


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param("<p>a</p>\n<button data-acao='semAlias'>x</button>\n", id="aspas-simples"),
        pytest.param("<p>a</p>\n<button data-acao=semAlias>x</button>\n", id="sem-aspas"),
        pytest.param('<p>a</p>\n<select data-ao-mudar=\n"semAlias"></select>\n', id="valor-em-outra-linha"),
    ],
)
def test_acao_sem_alias_com_outras_aspas_e_violacao(tmp_path, monkeypatch, conteudo):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", conteudo)
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "pagina.html:2: ação 'semAlias'" in viols[0]


# Item 24.154: formas que o navegador ou o htmx aceitam e o verificador deixava passar.
@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param('<p>a</p>\n<a {{ attrs }}onclick="abrirModal()">x</a>\n', id="colado-no-fim-da-expressao"),
        pytest.param('<p>a</p>\n<a {% if a %}onclick="abrirModal()"{% endif %}>x</a>\n', id="colado-no-fim-do-bloco"),
        pytest.param('<p>a</p>\n<form action="javascript:abrirModal()"></form>\n', id="javascript-no-action"),
        pytest.param("<p>a</p>\n<button formaction='javascript:a()'>x</button>\n", id="javascript-no-formaction"),
        pytest.param('<p>a</p>\n<a href="&#106;ava\nscript:a()">x</a>\n', id="javascript-com-entidade-e-quebra"),
        pytest.param('<p>a</p>\n<iframe srcdoc="<p>x</p>"></iframe>\n', id="srcdoc"),
        pytest.param('<p>a</p>\n<div hx-trigger="click&#91;aberto()]"></div>\n', id="filtro-com-entidade"),
    ],
)
def test_codigo_colado_no_jinja_em_endereco_ou_com_entidade_e_violacao(tmp_path, monkeypatch, conteudo):
    _dirs(monkeypatch, tmp_path)
    _com_alias(tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", conteudo)
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "pagina.html:2" in viols[0]


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param('<a href="/ajuda?tema=javascript:">x</a>\n', id="javascript-no-meio-do-endereco"),
        pytest.param('<div data-srcdoc="x" data-action="javascript:"></div>\n', id="atributo-data"),
        pytest.param('<div hx-trigger="click, {{ evento }}"></div>\n', id="hx-trigger-sem-filtro"),
        pytest.param('<svg><animate attributeName="x" values="0;10;0" to="5"/></svg>\n', id="animacao-sem-codigo"),
        pytest.param('<div data-to="javascript:a()" data-values="javascript:"></div>\n', id="data-to-e-data-values"),
    ],
)
def test_valor_parecido_com_codigo_nao_e_violacao(tmp_path, monkeypatch, conteudo):
    _dirs(monkeypatch, tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", conteudo)
    assert cjc.check_j4() == []


# Item 24.155: a animação de SVG troca o href do link pelo valor de values=, to=, from= ou by=
@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param('<svg><a><animate attributeName="href" values="javascript:a()"/></a></svg>\n', id="values"),
        pytest.param('<svg><a><set attributeName="href" to="javascript:a()"/></a></svg>\n', id="set-to"),
        pytest.param('<svg><a><animate attributeName="href" from="javascript:a()"/></a></svg>\n', id="from"),
        pytest.param('<svg><a><animate attributeName="href" by="javascript:a()"/></a></svg>\n', id="by"),
        pytest.param('<svg><animate attributeName="href" values="/x; java&#115;cript:a()"/></svg>\n', id="lista"),
    ],
)
def test_javascript_em_animacao_de_svg_e_violacao(tmp_path, monkeypatch, conteudo):
    _dirs(monkeypatch, tmp_path)
    _mk(tmp_path, "tmpl/pagina.html", conteudo)
    viols = cjc.check_j4()
    assert len(viols) == 1
    assert "pagina.html:1: javascript: na animação de SVG" in viols[0]
