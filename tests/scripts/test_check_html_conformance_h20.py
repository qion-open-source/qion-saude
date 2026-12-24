import pytest

import scripts.check_html_conformance as chc

MACROS_UI = (
    '{% macro form_shell(action_url) -%}<form method="post" action="{{ action_url }}">'
    "{{ caller() }}</form>{%- endmacro %}\n"
    '{% macro filter_bar(form_id) -%}<form id="{{ form_id }}" class="filter-bar"></form>{%- endmacro %}\n'
    "{% macro page_header(titulo) -%}<h1>{{ titulo }}</h1>{{ caller() }}{%- endmacro %}\n"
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


def _violacoes():
    return chc.violations["H20-form-aninhado"]


def test_form_literal_dentro_de_form_e_violacao(tmp_path):
    _tpl(tmp_path, "a.html", '<form id="externo">\n  <form id="interno"></form>\n</form>\n')
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("a.html", 2)]


def test_include_de_partial_com_form_dentro_de_form_e_violacao_na_linha_do_include(tmp_path):
    _tpl(tmp_path, "partials/widget.html", '<div>\n<form id="optin-form"></form>\n</div>\n')
    _tpl(
        tmp_path,
        "partials/modal.html",
        '<form id="form-msg">\n  <input name="x">\n  {% include "partials/widget.html" %}\n</form>\n',
    )
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("partials/modal.html", 3)]
    assert "partials/widget.html:2" in _violacoes()[0][2]


def test_dois_form_em_if_else_com_um_fechamento_nao_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/campo.html", "<input name='y'>\n")
    _tpl(
        tmp_path,
        "fila_form.html",
        '{% if mensagem %}\n<form id="form-msg" action="/editar">\n{% else %}\n'
        '<form id="form-msg" action="/nova">\n{% endif %}\n'
        "{% include 'partials/campo.html' %}\n</form>\n",
    )
    chc.check_h20()
    assert _violacoes() == []


def test_include_depois_do_fechamento_nao_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/widget.html", "<form id='w'></form>\n")
    _tpl(tmp_path, "pagina.html", '<form id="f"></form>\n{% include "partials/widget.html" %}\n')
    chc.check_h20()
    assert _violacoes() == []


def test_include_recursivo_aponta_o_include_mais_externo(tmp_path):
    _tpl(tmp_path, "partials/b.html", "<form id='b'></form>\n")
    _tpl(tmp_path, "partials/a.html", '<div>{% include "partials/b.html" %}</div>\n')
    _tpl(tmp_path, "pagina.html", '<form id="f">\n{% include "partials/a.html" %}\n</form>\n')
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("pagina.html", 2)]


def test_form_aberto_num_partial_e_fechado_em_outro_nao_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/preambulo.html", '<div class="card"><form method="post">\n')
    _tpl(tmp_path, "partials/acoes.html", "<button>Salvar</button>\n</form></div>\n")
    _tpl(
        tmp_path,
        "modelo_form.html",
        '{% include "partials/preambulo.html" %}\n<input name="nome">\n{% include "partials/acoes.html" %}\n',
    )
    chc.check_h20()
    assert _violacoes() == []


def test_macro_com_form_chamada_dentro_de_form_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "pagina.html",
        '{% import "partials/_macros/ui.html" as ui %}\n<form id="f">\n{{ ui.filter_bar(form_id="x") }}\n</form>\n',
    )
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("pagina.html", 3)]


def test_form_dentro_de_call_de_macro_com_form_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "pagina.html",
        '{% call ui.form_shell(action_url="/a") %}\n<form id="dentro"></form>\n{% endcall %}\n',
    )
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("pagina.html", 2)]


def test_form_dentro_de_call_de_macro_sem_form_nao_e_violacao(tmp_path):
    _tpl(tmp_path, "partials/_macros/ui.html", MACROS_UI)
    _tpl(
        tmp_path,
        "pagina.html",
        '{% call ui.page_header("x") %}<a href="/">Voltar</a>{% endcall %}\n<form id="f"></form>\n',
    )
    chc.check_h20()
    assert _violacoes() == []


def test_form_em_comentario_ou_script_nao_conta(tmp_path):
    _tpl(
        tmp_path,
        "pagina.html",
        '<form id="f">\n{# <form> antigo #}\n<!-- <form> -->\n<script>const s = "<form>";</script>\n</form>\n',
    )
    chc.check_h20()
    assert _violacoes() == []


def test_noqa_h20_suprime_violacao(tmp_path):
    _tpl(tmp_path, "pagina.html", '<form id="f">\n<form id="g"></form> {# noqa: H20 #}\n</form>\n')
    chc.check_h20()
    assert _violacoes() == []


def test_include_ciclico_termina_sem_violacao(tmp_path):
    _tpl(tmp_path, "partials/a.html", '{% include "partials/b.html" %}\n')
    _tpl(tmp_path, "partials/b.html", '{% include "partials/a.html" %}\n')
    chc.check_h20()
    assert _violacoes() == []


def test_mesmo_ponto_alcancado_por_duas_paginas_aparece_uma_vez(tmp_path):
    _tpl(tmp_path, "partials/widget.html", "<form id='w'></form>\n")
    _tpl(tmp_path, "partials/modal.html", '<form id="m">\n{% include "partials/widget.html" %}\n</form>\n')
    _tpl(tmp_path, "pagina_x.html", '{% include "partials/modal.html" %}\n')
    _tpl(tmp_path, "pagina_y.html", '{% include "partials/modal.html" %}\n')
    chc.check_h20()
    assert [(v[0], v[1]) for v in _violacoes()] == [("partials/modal.html", 2)]
