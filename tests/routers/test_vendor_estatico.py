import re
from pathlib import Path

CSS_FA = Path(__file__).resolve().parents[2] / "app" / "static" / "vendor" / "fontawesome" / "css" / "all.min.css"


def test_htmx_e_font_awesome_servidos_localmente(client):
    assert client.get("/static/vendor/htmx/htmx.min.js").status_code == 200
    assert client.get("/static/vendor/fontawesome/css/all.min.css").status_code == 200


def test_fontes_citadas_no_css_do_font_awesome_existem():
    assert CSS_FA.is_file()
    urls = re.findall(r"url\(([^)]+)\)", CSS_FA.read_text(encoding="utf-8"))
    assert urls
    for bruta in urls:
        rel = re.split(r"[?#]", bruta.strip("'\""))[0]
        assert (CSS_FA.parent / rel).resolve().is_file(), rel


def test_pagina_com_base_html_carrega_htmx_e_icones_locais(client_autenticado):
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert "/static/vendor/htmx/htmx.min.js?v=" in resp.text
    assert "/static/vendor/fontawesome/css/all.min.css?v=" in resp.text
    assert "unpkg.com" not in resp.text
    assert "cdnjs.cloudflare.com" not in resp.text
