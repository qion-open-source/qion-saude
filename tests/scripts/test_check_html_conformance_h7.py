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
    return chc.violations["H7-label-no-for"]


def test_filter_label_sem_for_em_input_date_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_filtro_data.html",
        """
<div class="filter-bar-group">
    <label class="filter-label">Data inicial</label>
    <input type="date" name="data_inicio" id="data-inicio">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h7()
    assert len(_violacoes()) == 1


def test_filter_label_com_for_em_input_date_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_filtro_data.html",
        """
<div class="filter-bar-group">
    <label class="filter-label" for="data-inicio">Data inicial</label>
    <input type="date" name="data_inicio" id="data-inicio">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h7()
    assert _violacoes() == []


def test_filter_label_sem_for_em_select_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_filtro_select.html",
        """
<div class="filter-bar-group">
    <label class="filter-label">Ação</label>
    <select name="acao" id="acao">
        <option value="">Todas</option>
    </select>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h7()
    assert len(_violacoes()) == 1


def test_filter_label_sem_for_em_input_com_placeholder_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_filtro_busca.html",
        """
<div class="filter-bar-group">
    <label class="filter-label">Paciente</label>
    <input type="text" name="q" id="busca-q" placeholder="Buscar por nome...">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h7()
    assert _violacoes() == []


def test_filter_label_sem_for_em_select_com_placeholder_ainda_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_filtro_select_placeholder.html",
        """
<div class="filter-bar-group">
    <label class="filter-label">Ação</label>
    <select name="acao" id="acao" placeholder="ignorado">
        <option value="">Todas</option>
    </select>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h7()
    assert len(_violacoes()) == 1
