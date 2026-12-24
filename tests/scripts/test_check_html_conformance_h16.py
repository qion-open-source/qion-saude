import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_registros():
    chc.violations.clear()
    chc.warnings.clear()
    yield
    chc.violations.clear()
    chc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _avisos():
    return chc.warnings["H16-no-indicator"]


def test_form_sem_hx_indicator_gera_aviso(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "sem_indicator.html",
        """
<form hx-post="/documentos/{{ d.id }}/finalizar"
      hx-disabled-elt="find button[type='submit']">
    <button type="submit">Finalizar</button>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h16()
    assert len(_avisos()) == 1
    # aviso NÃO é violação -- não entra em `violations`
    assert chc.violations.get("H16-no-indicator") is None


def test_form_com_hx_indicator_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "com_indicator.html",
        """
<form hx-post="/documentos/{{ d.id }}/finalizar"
      hx-disabled-elt="find button[type='submit']"
      hx-indicator="#spinner-finalizar">
    <button type="submit">Finalizar</button>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h16()
    assert _avisos() == []


def test_noqa_h16_suprime_aviso(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "noqa.html",
        """
<button type="button" hx-post="/pessoas/{{ p.id }}/toggle"> {# noqa: H16 #}
    Alternar
</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h16()
    assert _avisos() == []


def test_weasyprint_doc_e_excluido(tmp_path, monkeypatch):
    pdf = tmp_path / "app" / "templates" / "documentos" / "pdf.html"
    pdf.parent.mkdir(parents=True)
    pdf.write_text('<form hx-post="/x"><button type="submit">x</button></form>', encoding="utf-8")
    monkeypatch.setattr(chc, "all_templates", lambda: [pdf])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", {pdf})
    chc.check_h16()
    assert _avisos() == []


def test_aviso_nao_afeta_exit_code(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "form.html",
        '<form hx-post="/x"><button type="submit">Ok</button></form>',
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    for nome in dir(chc):
        if nome.startswith("check_") and nome != "check_h16":
            monkeypatch.setattr(chc, nome, lambda: None)
    monkeypatch.setattr(chc.sys, "argv", ["check_html_conformance.py", "--summary"])
    rc = chc.main()
    assert _avisos()  # aviso presente
    assert rc == 0  # mas o build não é bloqueado
