import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_e_templates_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório. CR6 também resolve {% include %} via TEMPLATES, então ambos
    # precisam apontar para tmp_path durante o teste.
    monkeypatch.setattr(chc, "ROOT", tmp_path)
    monkeypatch.setattr(chc, "TEMPLATES", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["CR6-filtro-busca-sem-page-size-no-include"]


def _partial_paginacao_direta(tmp_path):
    _tpl(tmp_path, "partials/lista.html", '{% include "partials/paginacao.html" %}')


def test_gatilho_sem_page_size_no_include_via_partial_e_violacao(tmp_path, monkeypatch):
    _partial_paginacao_direta(tmp_path)
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
{% include "partials/lista.html" %}
<input id="busca" name="q" hx-get="/modulo/buscar" hx-target="#tabela" hx-include="#busca"
    hx-trigger="input changed delay:350ms">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p, tmp_path / "partials" / "lista.html"])
    chc.check_cr6()
    assert len(_violacoes()) >= 1


def test_gatilho_com_page_size_no_include_sem_violacao(tmp_path, monkeypatch):
    _partial_paginacao_direta(tmp_path)
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
{% include "partials/lista.html" %}
<input id="busca" name="q" hx-get="/modulo/buscar" hx-target="#tabela"
    hx-include="#busca, [name='page_size']" hx-trigger="input changed delay:350ms">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p, tmp_path / "partials" / "lista.html"])
    chc.check_cr6()
    assert _violacoes() == []


def test_gatilho_com_noqa_cr6_sem_violacao(tmp_path, monkeypatch):
    # noqa precisa estar DENTRO da tag (antes do '>' de fechamento) -- o regex de
    # elemento-gatilho da CR6 para no primeiro '>', diferente da CR5 (que acumula
    # até </select>, incluindo texto após a abertura da tag).
    _partial_paginacao_direta(tmp_path)
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
{% include "partials/lista.html" %}
<input id="busca" name="q" hx-get="/modulo/buscar" hx-target="#tabela" hx-include="#busca"
    hx-trigger="input changed delay:350ms" {# noqa: CR6 -- motivo legítimo #}>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p, tmp_path / "partials" / "lista.html"])
    chc.check_cr6()
    assert _violacoes() == []


def test_div_auto_refresh_sem_page_size_e_violacao(tmp_path, monkeypatch):
    _partial_paginacao_direta(tmp_path)
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
{% include "partials/lista.html" %}
<div id="lista-fila" hx-get="/modulo/buscar" hx-target="#lista-fila" hx-include="#form-filtros"
    hx-trigger="every 30s [document.visibilityState=='visible']">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p, tmp_path / "partials" / "lista.html"])
    chc.check_cr6()
    assert len(_violacoes()) >= 1


def test_gatilho_em_tela_sem_paginacao_configuravel_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
<input id="busca" name="q" hx-get="/modulo/buscar" hx-target="#tabela" hx-include="#busca"
    hx-trigger="input changed delay:350ms">
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_cr6()
    assert _violacoes() == []


def test_gatilho_com_hx_trigger_irrelevante_sem_violacao(tmp_path, monkeypatch):
    _partial_paginacao_direta(tmp_path)
    p = _tpl(
        tmp_path,
        "modulo/index.html",
        """
{% include "partials/lista.html" %}
<select id="ordenacao" name="ordenacao" hx-get="/modulo/buscar" hx-target="#tabela"
    hx-include="#busca" hx-trigger="click">
</select>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p, tmp_path / "partials" / "lista.html"])
    chc.check_cr6()
    assert _violacoes() == []
