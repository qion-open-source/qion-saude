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
    return chc.violations["CR9-hx-get-sem-target"]


def test_hx_get_com_target_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="busca" name="q" hx-get="/modulo/buscar"
       hx-trigger="input changed delay:300ms" hx-target="#tabela-modulo">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []


def test_widget_autocarregado_load_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<div class="bloco-skeleton" hx-get="/dashboard/bloco/hoje"
     hx-trigger="load" hx-swap="outerHTML"></div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []


def test_widget_autocarregado_revealed_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<div class="bloco-skeleton" hx-get="/dashboard/bloco/total"
     hx-trigger="revealed" hx-swap="outerHTML"></div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []


def test_widget_reativo_from_externo_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div id="grade-slots" hx-get="/atendimento/slots"
     hx-trigger="change from:#data_hora_inicio"
     hx-include="#data_hora_inicio" hx-swap="innerHTML"></div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []


def test_polling_every_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/modulo/sidebar.html",
        """
<div hx-get="/mensageria/sidebar"
     hx-trigger="every 30s [document.visibilityState==='visible']"
     hx-swap="innerHTML"></div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []


def test_hx_get_com_trigger_de_acao_sem_target_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<select id="filtro-status" hx-get="/modulo/buscar" hx-trigger="change"></select>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert len(_violacoes()) == 1


def test_hx_get_sem_trigger_sem_target_e_violacao(tmp_path, monkeypatch):
    # Sem hx-trigger: o gatilho implícito do HTMX é uma ação do próprio elemento
    # (click), não um autocarregamento -- ainda exige hx-target.
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<a href="#" hx-get="/modulo/pagina/2">Próxima</a>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert len(_violacoes()) == 1


def test_noqa_cr9_suprime(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<select id="filtro-status" hx-get="/modulo/buscar" hx-trigger="change"></select>  {# noqa: CR9 -- motivo #}
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr9()
    assert _violacoes() == []
