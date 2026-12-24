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


def _violacoes(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "t.html"
    p.write_bytes(conteudo)
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h26()
    return [(arquivo, lineno) for arquivo, lineno, _ in chc.violations["H26-bom-no-inicio"]]


def test_template_sem_bom_e_ok(tmp_path, monkeypatch):
    assert _violacoes(tmp_path, monkeypatch, b"{% if itens %}\n<p>a</p>\n{% endif %}\n") == []


def test_template_com_bom_no_inicio_e_violacao(tmp_path, monkeypatch):
    assert _violacoes(tmp_path, monkeypatch, b"\xef\xbb\xbf{% if itens %}\n") == [("t.html", 1)]


def test_bom_fora_do_inicio_fica_fora(tmp_path, monkeypatch):
    assert _violacoes(tmp_path, monkeypatch, b"<p>a</p>\n\xef\xbb\xbf<p>b</p>\n") == []


def test_template_vazio_e_ok(tmp_path, monkeypatch):
    assert _violacoes(tmp_path, monkeypatch, b"") == []
