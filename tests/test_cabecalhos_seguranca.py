import pytest
from fastapi import Response

_ESPERADOS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "permissions-policy": "geolocation=(), microphone=(), payment=(), usb=()",
    "x-frame-options": "SAMEORIGIN",
}
_NAVEGACAO = {"sec-fetch-mode": "navigate", "accept": "text/html,application/xhtml+xml"}


def _cabecalhos(resp):
    return {nome: resp.headers.get(nome) for nome in _ESPERADOS}


@pytest.fixture
def rota_com_referrer_proprio():
    from app.main import app

    def _rota():
        return Response("ok", headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    app.add_api_route("/_teste/referrer-proprio", _rota, methods=["GET"])
    yield "/_teste/referrer-proprio"
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/_teste/referrer-proprio"]


def test_tela_html_sai_com_os_cabecalhos_de_seguranca(client):
    resp = client.get("/identity/login")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert _cabecalhos(resp) == _ESPERADOS


def test_resposta_que_nao_e_html_sai_com_os_cabecalhos_de_seguranca(client):
    resp = client.get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert _cabecalhos(resp) == _ESPERADOS


def test_redirecionamento_e_pagina_inexistente_saem_com_os_cabecalhos(client_autenticado):
    respostas = [
        client_autenticado.get("/", follow_redirects=False),
        client_autenticado.get("/rota-que-nao-existe", headers=_NAVEGACAO),
    ]
    assert [r.status_code // 100 for r in respostas] == [3, 4]
    assert [_cabecalhos(r) for r in respostas] == [_ESPERADOS, _ESPERADOS]


def test_pagina_de_erro_interno_sai_com_os_cabecalhos_de_seguranca(client_autenticado):
    from app.dependencies import get_db
    from app.main import app

    def _get_db_com_erro():
        raise RuntimeError("erro simulado")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = _get_db_com_erro
    resp = client_autenticado.get("/profissional/", headers=_NAVEGACAO)
    assert resp.status_code == 500
    assert _cabecalhos(resp) == _ESPERADOS


def test_cabecalho_que_a_rota_ja_manda_nao_e_trocado(client, rota_com_referrer_proprio):
    resp = client.get(rota_com_referrer_proprio)
    assert resp.status_code == 200
    assert resp.headers.get_list("referrer-policy") == ["no-referrer"]
    assert resp.headers.get("x-content-type-options") == "nosniff"
