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


def _linhas_violadas(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "t.html"
    p.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h24()
    return [lineno for _, lineno, _ in chc.violations["H24-dropdown-sem-pai-relative"]]


def test_pai_direto_com_relative_e_ok(tmp_path, monkeypatch):
    conteudo = '<div class="form-group relative">\n<input>\n<div class="dropdown-results"></div>\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []


def test_relative_so_no_irmao_e_violacao(tmp_path, monkeypatch):
    conteudo = (
        '<div class="form-group">\n'
        '<div class="field-clear-wrap relative"><input></div>\n'
        '<div class="dropdown-results"></div>\n'
        "</div>"
    )
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [3]


def test_tags_jinja_em_varias_linhas_preservam_o_numero_da_linha(tmp_path, monkeypatch):
    conteudo = (
        "{% for legado in\n   legados %}\n"
        '<div class="form-group">\n'
        '<div id="r-{{ loop.index0 }}" class="dropdown-results"></div>\n'
        "</div>\n{% endfor %}"
    )
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [4]


def test_noqa_suprime(tmp_path, monkeypatch):
    conteudo = '<div class="form-group">\n<div class="dropdown-results"></div>{# noqa: H24 #}\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []
