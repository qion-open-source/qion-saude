import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório, então ROOT precisa apontar para lá durante o teste.
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["H10-no-cache-bust"]


def test_base_html_like_com_asset_sem_v_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "base.html",
        """
<html lang="pt-br">
<head>
<link rel="stylesheet" href="/static/css/tokens.css">
</head>
<body></body>
</html>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", set())
    chc.check_h10()
    assert len(_violacoes()) >= 1


def test_pagina_standalone_com_asset_sem_v_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "login.html",
        """
<html lang="pt-br">
<head>
<script src="/static/js/login.js"></script>
</head>
<body></body>
</html>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", set())
    chc.check_h10()
    assert len(_violacoes()) >= 1


def test_documento_weasyprint_com_asset_sem_v_nao_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "pdf.html",
        """
<html lang="pt-br">
<head>
<link rel="stylesheet" href="/static/css/print.css">
</head>
<body></body>
</html>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", {p})
    chc.check_h10()
    assert _violacoes() == []


def test_template_comum_com_extra_head_sem_v_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "index.html",
        """
{% extends "base.html" %}
{% block extra_head %}
<link rel="stylesheet" href="/static/css/dashboard.css">
{% endblock %}
{% block content %}
{% endblock %}
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", set())
    chc.check_h10()
    assert len(_violacoes()) >= 1


def test_template_comum_com_extra_head_com_v_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "perfil_clinico.html",
        """
{% extends "base.html" %}
{% block extra_head %}
<link rel="stylesheet" href="/static/css/galeria-viewer.css?v={{ _sv }}">
{% endblock %}
{% block content %}
{% endblock %}
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    monkeypatch.setattr(chc, "WEASYPRINT_DOCS", set())
    chc.check_h10()
    assert _violacoes() == []
