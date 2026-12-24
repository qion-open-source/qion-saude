import json

import httpx
import pytest

from app.whatsapp import api_client
from app.whatsapp.exceptions import WappError

_CONFIG = {"wapp_token": "tok-teste", "wapp_phone_id": "phone-teste"}


def _cliente_falso(monkeypatch, chamadas):
    def _responder(request):
        chamadas.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "wamid.B1"}]})

    cliente = httpx.AsyncClient(base_url=api_client._BASE_URL, transport=httpx.MockTransport(_responder))
    monkeypatch.setattr(api_client, "_get_client", lambda: cliente)


async def test_texto_sem_numero_vai_pelo_bsuid_no_recipient(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, chamadas)
    wamid = await api_client.enviar_mensagem_texto("", "Oi", _CONFIG, bsuid="US.111")
    assert wamid == "wamid.B1"
    assert chamadas[0]["recipient"] == "US.111"
    assert chamadas[0]["recipient_type"] == "individual"
    assert "to" not in chamadas[0]


async def test_texto_com_numero_vai_pelo_to_mesmo_com_bsuid(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, chamadas)
    await api_client.enviar_mensagem_texto("+5511988887777", "Oi", _CONFIG, bsuid="US.111")
    assert chamadas[0]["to"] == "+5511988887777"
    assert "recipient" not in chamadas[0]


async def test_template_sem_numero_vai_pelo_bsuid_no_recipient(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, chamadas)
    await api_client.enviar_template("", "tpl_x", {"componentes": []}, _CONFIG, bsuid="US.111")
    assert chamadas[0]["recipient"] == "US.111"
    assert chamadas[0]["type"] == "template"
    assert "to" not in chamadas[0]


async def test_envio_sem_numero_e_sem_bsuid_levanta_wapp_error(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, chamadas)
    with pytest.raises(WappError):
        await api_client.enviar_mensagem_texto("", "Oi", _CONFIG, bsuid=None)
    assert chamadas == []


async def test_pedido_do_numero_e_a_mensagem_interativa_request_contact_info(monkeypatch):
    chamadas = []
    _cliente_falso(monkeypatch, chamadas)
    wamid = await api_client.enviar_pedido_numero("", "Compartilhe o número", _CONFIG, bsuid="US.111")
    assert wamid == "wamid.B1"
    assert chamadas[0] == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "recipient": "US.111",
        "type": "interactive",
        "interactive": {
            "type": "request_contact_info",
            "body": {"text": "Compartilhe o número"},
            "action": {"name": "request_contact_info"},
        },
    }
