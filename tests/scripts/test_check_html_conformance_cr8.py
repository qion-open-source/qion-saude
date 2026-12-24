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
    return chc.violations["CR8-data-clear-todos-changed-guard"]


def test_dois_campos_ambos_com_changed_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="a" hx-trigger="input changed delay:300ms" hx-get="/x">
<input id="b" hx-trigger="change changed" hx-get="/x">
<button data-clear="#a, #b" aria-label="Limpar">Limpar</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr8()
    assert len(_violacoes()) == 1


def test_dois_campos_um_sem_changed_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="c" hx-trigger="input changed delay:300ms" hx-get="/x">
<select id="d" hx-trigger="change" hx-get="/x"></select>
<button data-clear="#c, #d" aria-label="Limpar">Limpar</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr8()
    assert _violacoes() == []


def test_um_campo_so_com_changed_sem_violacao(tmp_path, monkeypatch):
    # Escopo de 1 campo (busca isolada): campo ja vazio + Limpar = idempotente, nao e bug.
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="busca" hx-trigger="input changed delay:300ms" hx-get="/x">
<button data-clear="#busca" aria-label="Limpar busca">Limpar</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr8()
    assert _violacoes() == []


def test_noqa_cr8_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="e" hx-trigger="input changed delay:300ms" hx-get="/x">
<input id="f" hx-trigger="change changed" hx-get="/x">
<button data-clear="#e, #f" aria-label="Limpar"> {# noqa: CR8 -- motivo #}
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr8()
    assert _violacoes() == []


def test_selector_input_name_e_resolvido(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input type="hidden" name="periodo" hx-trigger="change changed" hx-get="/x">
<input id="busca" hx-trigger="input changed delay:300ms" hx-get="/x">
<button data-clear="input[name='periodo'], #busca" aria-label="Limpar">Limpar</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr8()
    assert len(_violacoes()) == 1
