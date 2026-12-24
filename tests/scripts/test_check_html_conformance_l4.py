import pytest

import scripts.check_html_conformance as chc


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
    return chc.violations["L4-voltar-sem-anchor"]


def test_voltar_sem_anchor_em_rota_coberta_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "identity/usuarios/detalhes.html",
        '<a href="/identity/usuarios/" class="btn btn-ghost">← Voltar</a>\n',
    )
    monkeypatch.setattr(chc, "page_templates", lambda: [p])
    chc.check_l4()
    assert len(_violacoes()) == 1


def test_voltar_com_anchor_e_conforme(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "pops/imprimir.html",
        '<a href="/pops/?_anchor=pop-row-1" class="btn btn-ghost">← Voltar</a>\n',
    )
    monkeypatch.setattr(chc, "page_templates", lambda: [p])
    chc.check_l4()
    assert _violacoes() == []


def test_arquivo_fora_de_record_page_names_e_ignorado(tmp_path, monkeypatch):
    # index.html (listagem) nunca entra em RECORD_PAGE_NAMES -- L4 não se aplica a ela mesmo
    # com "← Voltar" sem _anchor= para uma das rotas cobertas.
    p = _tpl(
        tmp_path,
        "pops/index.html",
        '<a href="/pops/" class="btn btn-ghost">← Voltar</a>\n',
    )
    assert p.name not in chc.RECORD_PAGE_NAMES
    monkeypatch.setattr(chc, "page_templates", lambda: [p])
    chc.check_l4()
    assert _violacoes() == []


def test_href_dinamico_fica_fora_do_alcance_do_regex(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "pacientes/detalhes.html",
        '<a href="{{ _back_url }}" class="btn btn-ghost">← Voltar</a>\n',
    )
    monkeypatch.setattr(chc, "page_templates", lambda: [p])
    chc.check_l4()
    assert _violacoes() == []


def test_noqa_l4_suprime(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "identity/usuarios/detalhes.html",
        '<a href="/identity/usuarios/" class="btn btn-ghost">← Voltar</a> {# noqa: L4 #}\n',
    )
    monkeypatch.setattr(chc, "page_templates", lambda: [p])
    chc.check_l4()
    assert _violacoes() == []
