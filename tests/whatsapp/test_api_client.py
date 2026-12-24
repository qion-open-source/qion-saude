import json
import re

import httpx
import pytest

from app.whatsapp import api_client
from app.whatsapp.exceptions import WappError


def test_graph_api_version_nao_e_mais_v19():
    assert api_client._GRAPH_API_VERSION != "v19.0"
    assert "v19.0" not in api_client._BASE_URL


def test_graph_api_version_segue_formato_esperado():
    assert re.fullmatch(r"v\d+\.0", api_client._GRAPH_API_VERSION)
    assert api_client._BASE_URL == f"https://graph.facebook.com/{api_client._GRAPH_API_VERSION}"


_CONFIG_EXCLUSAO = {"wapp_token": "tok-teste", "wapp_waba_id": "waba-teste"}


def _cliente_falso(monkeypatch, status, corpo, chamadas):
    def _responder(request):
        chamadas.append(request)
        return httpx.Response(status, json=corpo)

    cliente = httpx.AsyncClient(base_url=api_client._BASE_URL, transport=httpx.MockTransport(_responder))
    monkeypatch.setattr(api_client, "_get_client", lambda: cliente)


async def test_excluir_template_envia_delete_com_nome_e_hsm_id(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, 200, {"success": True}, chamadas)
    await api_client.excluir_template("tpl_x", "hsm-9", _CONFIG_EXCLUSAO)
    assert len(chamadas) == 1
    req = chamadas[0]
    assert req.method == "DELETE"
    assert req.url.path.endswith("/waba-teste/message_templates")
    assert req.url.params["name"] == "tpl_x"
    assert req.url.params["hsm_id"] == "hsm-9"
    assert req.headers["Authorization"] == "Bearer tok-teste"


async def test_excluir_template_recusado_pela_meta_levanta_wapp_error(monkeypatch):
    _cliente_falso(monkeypatch, 400, {"error": {"code": 100, "message": "falha simulada"}}, [])
    with pytest.raises(WappError):
        await api_client.excluir_template("tpl_x", "hsm-9", _CONFIG_EXCLUSAO)


async def test_excluir_template_sem_success_levanta_wapp_error(monkeypatch):
    _cliente_falso(monkeypatch, 200, {"success": False}, [])
    with pytest.raises(WappError):
        await api_client.excluir_template("tpl_x", "hsm-9", _CONFIG_EXCLUSAO)


_CONFIG_LEITURA = {"wapp_token": "tok-teste", "wapp_phone_id": "phone-teste"}


async def test_marcar_como_lida_envia_status_read_com_o_wamid(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, 200, {"success": True}, chamadas)
    await api_client.marcar_como_lida("wamid.X1", _CONFIG_LEITURA)
    assert len(chamadas) == 1
    req = chamadas[0]
    assert req.method == "POST"
    assert req.url.path.endswith("/phone-teste/messages")
    assert json.loads(req.content) == {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.X1"}
    assert req.headers["Authorization"] == "Bearer tok-teste"


async def test_marcar_como_lida_recusada_pela_meta_levanta_wapp_error(monkeypatch):
    _cliente_falso(monkeypatch, 400, {"error": {"code": 131009, "message": "falha simulada"}}, [])
    with pytest.raises(WappError):
        await api_client.marcar_como_lida("wamid.X1", _CONFIG_LEITURA)


async def test_marcar_como_lida_sem_success_levanta_wapp_error(monkeypatch):
    _cliente_falso(monkeypatch, 200, {"success": False}, [])
    with pytest.raises(WappError):
        await api_client.marcar_como_lida("wamid.X1", _CONFIG_LEITURA)


_CONFIG_MIDIA = {"wapp_token": "tok-teste"}


def _cliente_falso_bytes(monkeypatch, status, conteudo, chamadas):
    def _responder(request):
        chamadas.append(request)
        return httpx.Response(status, content=conteudo)

    cliente = httpx.AsyncClient(base_url=api_client._BASE_URL, transport=httpx.MockTransport(_responder))
    monkeypatch.setattr(api_client, "_get_client", lambda: cliente)


async def test_obter_midia_faz_get_no_id_com_token_e_devolve_o_json(monkeypatch):
    chamadas = []
    corpo = {"url": "https://lookaside.fbsbx.com/x", "mime_type": "audio/ogg", "sha256": "abc", "file_size": 10}
    _cliente_falso(monkeypatch, 200, corpo, chamadas)
    assert await api_client.obter_midia("midia-1", _CONFIG_MIDIA) == corpo
    assert chamadas[0].method == "GET"
    assert chamadas[0].url.path.endswith("/midia-1")
    assert chamadas[0].headers["Authorization"] == "Bearer tok-teste"


async def test_obter_midia_recusada_pela_meta_levanta_wapp_error(monkeypatch):
    _cliente_falso(monkeypatch, 400, {"error": {"code": 100, "message": "falha simulada"}}, [])
    with pytest.raises(WappError):
        await api_client.obter_midia("midia-1", _CONFIG_MIDIA)


async def test_baixar_midia_faz_get_na_url_com_token_e_devolve_os_bytes(monkeypatch):
    chamadas = []
    _cliente_falso_bytes(monkeypatch, 200, b"conteudo-binario", chamadas)
    resultado = await api_client.baixar_midia("https://lookaside.fbsbx.com/x", _CONFIG_MIDIA)
    assert resultado == b"conteudo-binario"
    assert str(chamadas[0].url) == "https://lookaside.fbsbx.com/x"
    assert chamadas[0].headers["Authorization"] == "Bearer tok-teste"


async def test_baixar_midia_com_url_sem_https_levanta_wapp_error_sem_pedido(monkeypatch):
    chamadas = []
    _cliente_falso_bytes(monkeypatch, 200, b"x", chamadas)
    with pytest.raises(WappError):
        await api_client.baixar_midia("http://lookaside.fbsbx.com/x", _CONFIG_MIDIA)
    assert chamadas == []


async def test_baixar_midia_com_status_diferente_de_200_levanta_wapp_error_sem_vazar_dados(monkeypatch):
    _cliente_falso_bytes(monkeypatch, 404, b"<html>tok-teste</html>", [])
    with pytest.raises(WappError) as erro:
        await api_client.baixar_midia("https://lookaside.fbsbx.com/segredo", _CONFIG_MIDIA)
    assert "404" in str(erro.value)
    assert "tok-teste" not in str(erro.value)
    assert "segredo" not in str(erro.value)
