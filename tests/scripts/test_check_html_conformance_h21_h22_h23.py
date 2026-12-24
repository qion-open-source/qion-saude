import pytest

import scripts.check_html_conformance as chc

MACROS_UI = (
    '{% macro aviso(outras) -%}<span>{% for p in outras %}<a href="/p/{{ p.id }}">{{ p.nome }}</a>'
    "{% endfor %}</span>{%- endmacro %}\n"
    '{% macro barra(form_id) -%}<form id="{{ form_id }}"><button type="button">Limpar</button></form>'
    "{%- endmacro %}\n"
    '{% macro campo() -%}<input id="campo">{%- endmacro %}\n'
    '{% macro outro_campo() -%}<input id="campo">{%- endmacro %}\n'
)


@pytest.fixture(autouse=True)
def _limpar():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_e_templates_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(chc, "ROOT", tmp_path)
    monkeypatch.setattr(chc, "TEMPLATES", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _locais(regra):
    return [(v[0], v[1]) for v in chc.violations[regra]]


def test_h21_link_literal_dentro_de_link_e_violacao(tmp_path):
    _tpl(tmp_path, "a.html", '<a href="/x">\n  <a href="/y">y</a>\n</a>\n')
    chc.check_h21()
    assert _locais("H21-link-aninhado") == [("a.html", 2)]


def test_h21_include_com_link_dentro_de_link_aponta_o_include(tmp_path):
    _tpl(tmp_path, "partials/nome.html", '<span>\n<a href="/p/1">Ana</a>\n</span>\n')
    _tpl(tmp_path, "partials/linha.html", '<a href="/r/1">\n{% include "partials/nome.html" %}\n</a>\n')
    chc.check_h21()
    assert _locais("H21-link-aninhado") == [("partials/linha.html", 2)]
    assert "partials/nome.html:2" in chc.violations["H21-link-aninhado"][0][2]


def test_h21_macro_com_link_chamada_dentro_de_link_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "pagina.html",
        '{% import "partials/_macros/ui.html" as ui %}\n<a href="/x">\n{{ ui.aviso(outras) }}\n</a>\n',
    )
    chc.check_h21()
    assert _locais("H21-link-aninhado") == [("pagina.html", 3)]


def test_h21_links_irmaos_alternativos_e_abbr_nao_sao_violacao(tmp_path):
    _tpl(
        tmp_path,
        "a.html",
        '{% if x %}\n<a href="/a">\n{% else %}\n<a href="/b">\n{% endif %}\nTexto</a>\n'
        '<a href="/c">c</a>\n<abbr title="t">t</abbr>\n',
    )
    chc.check_h21()
    assert chc.violations["H21-link-aninhado"] == []


def test_h21_noqa_suprime_violacao(tmp_path):
    _tpl(tmp_path, "a.html", '<a href="/x">\n<a href="/y">y</a> {# noqa: H21 #}\n</a>\n')
    chc.check_h21()
    assert chc.violations["H21-link-aninhado"] == []


def test_h22_botao_literal_dentro_de_botao_e_violacao(tmp_path):
    _tpl(tmp_path, "a.html", '<button type="button">\n  <button type="submit">Ok</button>\n</button>\n')
    chc.check_h22()
    assert _locais("H22-botao-aninhado") == [("a.html", 2)]


def test_h22_macro_com_botao_chamada_dentro_de_botao_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "pagina.html",
        '{% import "partials/_macros/ui.html" as ui %}\n<button type="button">\n{{ ui.barra(form_id="f") }}\n'
        "</button>\n",
    )
    chc.check_h22()
    assert _locais("H22-botao-aninhado") == [("pagina.html", 3)]


def test_h22_botoes_irmaos_nao_sao_violacao(tmp_path):
    _tpl(tmp_path, "a.html", '<button type="button">A</button>\n<button type="submit">B</button>\n')
    chc.check_h22()
    assert chc.violations["H22-botao-aninhado"] == []


def test_h22_noqa_suprime_violacao(tmp_path):
    _tpl(tmp_path, "a.html", "<button>\n<button>x</button> {# noqa: H22 #}\n</button>\n")
    chc.check_h22()
    assert chc.violations["H22-botao-aninhado"] == []


def test_h23_id_repetido_na_mesma_pagina_e_violacao_na_segunda(tmp_path):
    _tpl(tmp_path, "a.html", '<div id="lista"></div>\n<span id="lista"></span>\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("a.html", 2)]
    assert "a.html:1" in chc.violations["H23-id-repetido"][0][2]


def test_h23_id_repetido_por_include_aponta_o_partial(tmp_path):
    _tpl(tmp_path, "partials/busca.html", '<input id="q">\n')
    _tpl(tmp_path, "pagina.html", '<input id="q">\n{% include "partials/busca.html" %}\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("partials/busca.html", 1)]
    assert "pagina.html:1" in chc.violations["H23-id-repetido"][0][2]


def test_h23_mesmo_partial_incluido_duas_vezes_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/aviso.html", '<div id="aviso"></div>\n')
    _tpl(tmp_path, "pagina.html", '{% include "partials/aviso.html" %}\n{% include "partials/aviso.html" %}\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("partials/aviso.html", 1)]


def test_h23_ids_em_ramos_de_if_elif_else_nao_colidem(tmp_path):
    _tpl(
        tmp_path,
        "form.html",
        '{% if a %}\n<form id="form-msg">\n{% elif b %}\n<form id="form-msg">\n{% else %}\n'
        '<form id="form-msg">\n{% endif %}\n</form>\n',
    )
    chc.check_h23()
    assert chc.violations["H23-id-repetido"] == []


def test_h23_id_dentro_de_if_e_de_novo_fora_colide(tmp_path):
    _tpl(tmp_path, "a.html", '{% if a %}\n<div id="x"></div>\n{% endif %}\n<div id="x"></div>\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("a.html", 4)]


def test_h23_id_fixo_no_corpo_de_for_e_violacao_e_no_else_nao(tmp_path):
    _tpl(tmp_path, "a.html", '{% for i in itens %}\n<div id="linha"></div>\n{% else %}\n<p id="v"></p>\n{% endfor %}\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("a.html", 2)]
    assert "for" in chc.violations["H23-id-repetido"][0][2]


def test_h23_id_dinamico_data_id_e_corpo_de_macro_nao_contam(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "a.html",
        '{% for i in itens %}\n<tr id="row-{{ i.id }}" data-id="fixo"></tr>\n{% endfor %}\n'
        '<div data-id="fixo" aria-describedby="fixo"></div>\n',
    )
    chc.check_h23()
    assert chc.violations["H23-id-repetido"] == []


def test_h23_id_em_comentario_ou_script_nao_conta(tmp_path):
    _tpl(
        tmp_path,
        "a.html",
        '<div id="x"></div>\n{# <div id="x"> #}\n<!-- <div id="x"> -->\n<script>const s = \'<div id="x">\';</script>\n',
    )
    chc.check_h23()
    assert chc.violations["H23-id-repetido"] == []


def test_h23_noqa_suprime_violacao(tmp_path):
    _tpl(
        tmp_path,
        "pdf.html",
        '{% for s in secoes %}\n<div id="rodape-pdf"></div>{# noqa: H23 -- running element #}\n{% endfor %}\n',
    )
    chc.check_h23()
    assert chc.violations["H23-id-repetido"] == []


def test_h23_mesmo_ponto_alcancado_por_duas_paginas_aparece_uma_vez(tmp_path):
    _tpl(tmp_path, "partials/aviso.html", '<div id="aviso"></div>\n')
    _tpl(tmp_path, "pagina_x.html", '{% include "partials/aviso.html" %}\n{% include "partials/aviso.html" %}\n')
    _tpl(tmp_path, "pagina_y.html", '{% include "partials/aviso.html" %}\n{% include "partials/aviso.html" %}\n')
    chc.check_h23()
    assert _locais("H23-id-repetido") == [("partials/aviso.html", 1)]
