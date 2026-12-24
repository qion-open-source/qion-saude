import pytest

import scripts.check_pdf_conformance as cpc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cpc.violations.clear()
    yield
    cpc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório, então ROOT precisa apontar para lá durante o teste.
    monkeypatch.setattr(cpc, "ROOT", tmp_path)


def _arquivo(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_css_falso(monkeypatch, path):
    monkeypatch.setattr(cpc, "PDF_CSS", path)


def _usar_templates_falsos(monkeypatch, *paths):
    monkeypatch.setattr(cpc, "PDF_TEMPLATES", list(paths))


def test_hex_dentro_do_root_nao_e_violacao(tmp_path, monkeypatch):
    css = _arquivo(
        tmp_path,
        "pdf.css",
        """
:root {
    --pdf-cor-nota: #777777;
}

.foo {
    color: var(--pdf-cor-nota);
}
""",
    )
    _usar_css_falso(monkeypatch, css)
    cpc.check_pdf1()
    assert cpc.violations["PDF1"] == []


def test_hex_fora_do_root_e_violacao(tmp_path, monkeypatch):
    css = _arquivo(
        tmp_path,
        "pdf.css",
        """
:root {
    --pdf-cor-nota: #777777;
}

.foo {
    color: #888888;
}
""",
    )
    _usar_css_falso(monkeypatch, css)
    cpc.check_pdf1()
    assert len(cpc.violations["PDF1"]) == 1


def test_hex_fora_do_root_com_noqa_nao_e_violacao(tmp_path, monkeypatch):
    css = _arquivo(
        tmp_path,
        "pdf.css",
        """
:root {
    --pdf-cor-nota: #777777;
}

.foo {
    color: #888888; /* noqa: PDF1 */
}
""",
    )
    _usar_css_falso(monkeypatch, css)
    cpc.check_pdf1()
    assert cpc.violations["PDF1"] == []


def test_safe_fora_da_allowlist_e_violacao(tmp_path, monkeypatch):
    tpl = _arquivo(tmp_path, "pdf.html", "<div>{{ campo_livre | safe }}</div>\n")
    _usar_templates_falsos(monkeypatch, tpl)
    cpc.check_pdf2()
    assert len(cpc.violations["PDF2"]) == 1


def test_safe_na_allowlist_nao_e_violacao(tmp_path, monkeypatch):
    tpl = _arquivo(tmp_path, "pdf.html", "<div>{{ cabecalho_logomarca | safe }}</div>\n")
    _usar_templates_falsos(monkeypatch, tpl)
    cpc.check_pdf2()
    assert cpc.violations["PDF2"] == []


def test_safe_escapado_corretamente_nao_e_violacao(tmp_path, monkeypatch):
    tpl = _arquivo(
        tmp_path,
        "pdf.html",
        "<div>{{ campo_livre | e | replace('\\n', '<br>'|safe) | safe }}</div>\n",
    )
    _usar_templates_falsos(monkeypatch, tpl)
    cpc.check_pdf2()
    assert cpc.violations["PDF2"] == []


def test_safe_fora_da_allowlist_com_noqa_nao_e_violacao(tmp_path, monkeypatch):
    tpl = _arquivo(
        tmp_path,
        "pdf.html",
        "<div>{{ campo_livre | safe }}</div> {# noqa: PDF2 #}\n",
    )
    _usar_templates_falsos(monkeypatch, tpl)
    cpc.check_pdf2()
    assert cpc.violations["PDF2"] == []
