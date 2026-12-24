from pathlib import Path

from app.settings import settings

RAIZ = Path(__file__).resolve().parents[2]
PADRAO = "https://github.com/qion-open-source/qion-saude"


def test_sobre_e_publica_e_mostra_versao_aviso_e_codigo(client):
    resp = client.get("/sobre")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert settings.versao in resp.text
    assert "Copyright (C) 2026 C S VALERIO &amp; CIA" in resp.text
    assert f'href="{PADRAO}"' in resp.text
    for caminho in ("/sobre/licenca", "/sobre/terceiros", "/sobre/marca"):
        assert f'href="{caminho}"' in resp.text


def test_sobre_usa_o_endereco_configurado(client, monkeypatch):
    monkeypatch.setattr(settings, "codigo_fonte_url", "https://exemplo.org/fork.git", raising=False)

    resp = client.get("/sobre")

    assert resp.status_code == 200
    assert 'href="https://exemplo.org/fork.git"' in resp.text
    assert PADRAO not in resp.text


def test_codigo_fonte_url_vazio_ou_invalido_usa_o_padrao(monkeypatch):
    import app.routers.sobre as sobre

    for valor in ("", "   ", "javascript:alert(1)", "github.com/x/y", "https://a b"):
        monkeypatch.setattr(settings, "codigo_fonte_url", valor, raising=False)
        assert sobre.codigo_fonte_url() == PADRAO, valor


def test_codigo_fonte_url_aceita_https_e_http(monkeypatch):
    import app.routers.sobre as sobre

    for valor in ("https://exemplo.org/fork", "http://intranet.local/sistema"):
        monkeypatch.setattr(settings, "codigo_fonte_url", valor, raising=False)
        assert sobre.codigo_fonte_url() == valor


def test_textos_legais_em_texto_puro(client):
    marca = (RAIZ / "LICENSES" / "LicenseRef-QiON-Marca.txt").read_text(encoding="utf-8").splitlines()[0]
    esperado = {
        "/sobre/licenca": "GNU AFFERO GENERAL PUBLIC LICENSE",
        "/sobre/terceiros": "# Componentes de terceiros",
        "/sobre/marca": marca,
    }
    for caminho, trecho in esperado.items():
        resp = client.get(caminho)
        assert resp.status_code == 200, caminho
        assert resp.headers["content-type"].startswith("text/plain"), caminho
        assert trecho in resp.text, caminho


def test_texto_desconhecido_ou_ausente_da_404(client, monkeypatch, tmp_path):
    assert client.get("/sobre/nada").status_code == 404
    import app.routers.sobre as sobre

    monkeypatch.setattr(sobre, "raiz_projeto", lambda: tmp_path)

    assert client.get("/sobre/licenca").status_code == 404
    resp = client.get("/sobre")
    assert resp.status_code == 200
    assert "Copyright (C)" not in resp.text


def test_texto_desconhecido_mostra_a_pagina_do_sistema(client):
    resp = client.get("/sobre/nada", headers={"sec-fetch-mode": "navigate", "accept": "text/html"})
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Texto não encontrado" in resp.text


def test_menu_lateral_tem_link_para_sobre(client_autenticado):
    resp = client_autenticado.get("/dashboard")

    assert resp.status_code == 200
    assert 'href="/sobre"' in resp.text


def test_login_tem_link_para_sobre():
    texto = (RAIZ / "app" / "templates" / "identity" / "login.html").read_text(encoding="utf-8")

    assert 'href="/sobre"' in texto
