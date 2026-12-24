import pytest

import scripts.check_html_conformance as chc

BLOCO = "\n".join(f'<div class="linha-{i}">conteudo {i}</div>' for i in range(12))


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
    return chc.violations["H18"]


def test_bloco_identico_em_2_templates_e_violacao(tmp_path, monkeypatch):
    a = _tpl(tmp_path, "a.html", "<p>topo A</p>\n" + BLOCO + "\n<p>fim A</p>\n")
    b = _tpl(tmp_path, "b.html", "<p>topo B</p>\n" + BLOCO + "\n<p>fim B</p>\n")
    monkeypatch.setattr(chc, "all_templates", lambda: [a, b])
    chc.check_h18()
    assert len(_violacoes()) == 1


def test_bloco_curto_abaixo_do_limiar_nao_e_violacao(tmp_path, monkeypatch):
    curto = "\n".join(f"<div>l{i}</div>" for i in range(8))
    a = _tpl(tmp_path, "a.html", "<p>A</p>\n" + curto + "\n")
    b = _tpl(tmp_path, "b.html", "<p>B</p>\n" + curto + "\n")
    monkeypatch.setattr(chc, "all_templates", lambda: [a, b])
    chc.check_h18()
    assert _violacoes() == []


def test_bloco_grande_e_um_span_unico_nao_varios(tmp_path, monkeypatch):
    grande = "\n".join(f"<div>l{i}</div>" for i in range(30))
    a = _tpl(tmp_path, "a.html", grande + "\n")
    b = _tpl(tmp_path, "b.html", "<p>x</p>\n" + grande + "\n")
    monkeypatch.setattr(chc, "all_templates", lambda: [a, b])
    chc.check_h18()
    assert len(_violacoes()) == 1


def test_noqa_h18_acima_do_bloco_suprime(tmp_path, monkeypatch):
    a = _tpl(tmp_path, "a.html", "<p>topo A</p>\n{# noqa: H18 -- depende de H19 #}\n" + BLOCO + "\n")
    b = _tpl(tmp_path, "b.html", "<p>topo B</p>\n" + BLOCO + "\n")
    monkeypatch.setattr(chc, "all_templates", lambda: [a, b])
    chc.check_h18()
    assert _violacoes() == []


def test_par_em_h18_ack_e_ignorado(tmp_path, monkeypatch):
    a = _tpl(tmp_path, "dom/a.html", BLOCO + "\n")
    b = _tpl(tmp_path, "dom/b.html", BLOCO + "\n")
    monkeypatch.setattr(chc, "all_templates", lambda: [a, b])
    monkeypatch.setattr(chc, "H18_ACK", {("dom/a.html", "dom/b.html")})
    chc.check_h18()
    assert _violacoes() == []
