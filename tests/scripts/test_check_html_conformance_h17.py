import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["H17-img-no-cache-bust"]


def test_img_static_sem_cache_bust_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "sem_v.html",
        '<img src="/static/img/marca/qion-icone-ciano.png" alt="QiON" class="logo">',
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h17()
    assert len(_violacoes()) == 1


def test_img_static_com_cache_bust_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "com_v.html",
        '<img src="/static/img/marca/qion-icone-ciano.png?v={{ _sv }}" alt="QiON" class="logo">',
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h17()
    assert _violacoes() == []


def test_img_externa_nao_e_sinalizada(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "externa.html",
        '<img src="https://cdn.example.com/logo.png" alt="externa">',
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h17()
    assert _violacoes() == []


def test_noqa_h17_suprime_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "noqa.html",
        '<img src="/static/img/x.png" alt="x"> {# noqa: H17 #}',
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h17()
    assert _violacoes() == []


def test_weasyprint_doc_e_excluido(tmp_path, monkeypatch):
    pdf = tmp_path / "app" / "templates" / "documentos" / "pdf.html"
    pdf.parent.mkdir(parents=True)
    pdf.write_text('<img src="/static/img/marca/logo.png" alt="QiON">', encoding="utf-8")
    monkeypatch.setattr(chc, "all_templates", lambda: [pdf])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", {pdf})
    chc.check_h17()
    assert _violacoes() == []
