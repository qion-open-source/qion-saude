import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório, então ROOT precisa apontar para lá durante o teste.
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["CR4-controles-extras-search-bar"]


def test_select_dentro_de_search_bar_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_select.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <select id="filtro" name="categoria_id">
        <option value="">Todas</option>
    </select>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert len(_violacoes()) >= 1


def test_input_date_dentro_de_search_bar_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_date.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <input type="date" id="data" name="data_inicio">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert len(_violacoes()) >= 1


def test_textarea_dentro_de_search_bar_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_textarea.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <textarea id="obs" name="obs"></textarea>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert len(_violacoes()) >= 1


def test_dois_inputs_nao_checkbox_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_dois_inputs.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <input type="text" id="filtro-orgao" name="orgao_regulador">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert len(_violacoes()) >= 1


def test_checkbox_nao_conta_para_o_limite(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "checkbox_ok.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <input type="checkbox" name="ativo" value="1">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert _violacoes() == []


def test_template_canonico_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "canonico.html",
        """
<div class="search-bar">
    <label for="busca" class="sr-only">Buscar</label>
    <input type="search" id="busca" name="q" aria-label="Buscar registros">
    <span id="busca-indicador" class="htmx-indicator" aria-hidden="true"></span>
    <button type="button" class="btn btn-ghost" data-clear="#busca" aria-label="Limpar busca">Limpar</button>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert _violacoes() == []


def test_noqa_cr4_suprime_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "noqa.html",
        """
<div class="search-bar">
    <input type="search" id="busca" name="q">
    <select id="filtro" name="categoria_id"></select> {# noqa: CR4 #}
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert _violacoes() == []


def test_filter_bar_nao_e_afetada(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "filter_bar.html",
        """
<form id="form-filtros-x" class="filter-bar">
    <select name="categoria_id"></select>
    <input type="date" name="data_inicio">
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr4()
    assert _violacoes() == []
