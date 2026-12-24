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
    return chc.violations["H14-comentario-codigo-morto"]


def test_comentario_de_prosa_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_prosa.html",
        """
<!-- Grupo: Atendimento -->
<div class="card">conteúdo</div>
<!-- Dropzone: arraste arquivos aqui para anexar -->
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h14()
    assert _violacoes() == []


def test_comentario_com_tag_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_tag.html",
        """
<!-- <button class="btn">Antigo botão desativado</button> -->
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h14()
    assert len(_violacoes()) == 1


def test_comentario_com_onclick_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_onclick.html",
        """
<!-- onclick="abrirModal('x')" TODO reativar depois -->
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h14()
    assert len(_violacoes()) == 1


def test_comentario_com_diretiva_jinja_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_jinja.html",
        """
<!-- {% if user.admin %}<a href="/x">painel</a>{% endif %} -->
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h14()
    assert len(_violacoes()) == 1


def test_noqa_h14_suprime_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "noqa.html",
        """
<!-- noqa: H14 -- exemplo de markup citado na documentação: <div hx-get="/x"> -->
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h14()
    assert _violacoes() == []
