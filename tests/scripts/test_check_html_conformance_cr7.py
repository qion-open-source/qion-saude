import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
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
    return chc.violations["CR7-hx-include-colisao-name"]


def test_hx_include_para_container_com_name_duplicado_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<form id="form-filtros">
  <input id="busca" name="q" hx-include="this" hx-trigger="input changed">
  <input id="sugestao" name="q" hx-include="this" hx-trigger="input changed">
</form>
<input id="gatilho" hx-get="/x" hx-include="#form-filtros" hx-trigger="change">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr7()
    assert len(_violacoes()) == 1


def test_hx_include_enumerando_campos_reais_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="tipo" name="tipo">
<input id="busca" name="q">
<input id="gatilho" hx-get="/x" hx-include="#tipo, #busca, [name='page_size']" hx-trigger="change">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr7()
    assert _violacoes() == []


def test_pag_include_para_container_com_name_duplicado_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/modulo/lista.html",
        """
{% set _pag_include = "#form-filtros" %}
<form id="form-filtros">
  <input id="busca" name="q">
  <input id="sugestao" name="q">
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr7()
    assert len(_violacoes()) == 1


def test_noqa_cr7_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<form id="form-filtros">
  <input id="busca" name="q" hx-include="this" hx-trigger="input changed">
  <input id="sugestao" name="q" hx-include="this" hx-trigger="input changed">
</form>
<input id="gatilho" hx-get="/x" hx-include="#form-filtros" hx-trigger="change"> {# noqa: CR7 -- motivo #}
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr7()
    assert _violacoes() == []


def test_selector_de_campo_individual_sem_bloco_maior_sem_violacao(tmp_path, monkeypatch):
    # #busca é o próprio campo (input, elemento vazio) -- hx-include apontando pra ele
    # mesmo nao pode conter "2 campos", so ha 1 name= possivel.
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="busca" name="q" hx-get="/x" hx-include="#busca" hx-trigger="input changed">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr7()
    assert _violacoes() == []
