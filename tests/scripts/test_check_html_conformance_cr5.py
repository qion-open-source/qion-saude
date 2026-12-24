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
    return chc.violations["CR5-select-dinamico-sem-tomselect"]


def test_select_com_for_sem_tomselect_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_sem_tomselect.html",
        """
<form id="form-filtros-x" class="filter-bar">
    <select id="filtro" name="categoria_id">
        <option value="">Todas</option>
        {% for c in categorias %}
        <option value="{{ c.id }}">{{ c.nome }}</option>
        {% endfor %}
    </select>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr5()
    assert len(_violacoes()) >= 1


def test_select_com_for_e_data_tomselect_ainda_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "bom_data_tomselect.html",
        """
<form id="form-filtros-x" class="filter-bar">
    <select id="filtro" name="categoria_id" data-tomselect>
        <option value="">Todas</option>
        {% for c in categorias %}
        <option value="{{ c.id }}">{{ c.nome }}</option>
        {% endfor %}
    </select>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr5()
    assert len(_violacoes()) >= 1


def test_select_com_for_e_noqa_cr5_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "bom_noqa.html",
        """
<form id="form-filtros-x" class="filter-bar">
    <select id="filtro" name="entidade"> {# noqa: CR5 -- enum fixo definido em código #}
        <option value="">Todas</option>
        {% for e in entidades %}
        <option value="{{ e }}">{{ e }}</option>
        {% endfor %}
    </select>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr5()
    assert _violacoes() == []


def test_select_com_option_literal_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "bom_literal.html",
        """
<form id="form-filtros-x" class="filter-bar">
    <select id="tipo" name="tipo">
        <option value="">Todos</option>
        <option value="receita">Receita</option>
        <option value="despesa">Despesa</option>
    </select>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr5()
    assert _violacoes() == []


def test_select_com_for_fora_de_filter_bar_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "fora_de_filter_bar.html",
        """
<form id="form-criar-x">
    <select id="categoria_id" name="categoria_id">
        <option value="">Selecione</option>
        {% for c in categorias %}
        <option value="{{ c.id }}">{{ c.nome }}</option>
        {% endfor %}
    </select>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr5()
    assert _violacoes() == []
