from pathlib import PureWindowsPath

import pytest

import scripts.check_html_conformance as chc

RAIZ_WINDOWS = PureWindowsPath("C:/Dev/qion")


@pytest.fixture(autouse=True)
def _limpar(monkeypatch):
    monkeypatch.setattr(chc, "ROOT", RAIZ_WINDOWS)
    chc.violations.clear()
    chc.warnings.clear()
    yield
    chc.violations.clear()
    chc.warnings.clear()


def test_add_grava_caminho_com_barra_normal_mesmo_no_windows():
    chc.add("X", RAIZ_WINDOWS / "app" / "templates" / "partials" / "a.html", 3, "<div>")
    assert chc.violations["X"] == [("app/templates/partials/a.html", 3, "<div>")]


def test_add_warning_grava_caminho_com_barra_normal_mesmo_no_windows():
    chc.add_warning("Y", RAIZ_WINDOWS / "app" / "templates" / "b.html", 7, "<span>")
    assert chc.warnings["Y"] == [("app/templates/b.html", 7, "<span>")]
