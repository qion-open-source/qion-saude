from urllib.parse import quote

import httpx

from app.services._credencial_cifrada_utils import LazyAsyncClient
from app.whatsapp import rate_limiter
from app.whatsapp.exceptions import (
    WappError,
    WappNumberNotOnWhatsApp,
    WappRateLimited,
    WappTemplateRejected,
    WappTokenExpired,
)

_GRAPH_API_VERSION = "v25.0"
_GRAPH_API_VERSION_VERIFICADA_EM = "2026-07-22"  # data da última confirmação manual/pesquisa da versão vigente
_BASE_URL = f"https://graph.facebook.com/{_GRAPH_API_VERSION}"
_client_state = LazyAsyncClient(base_url=_BASE_URL, timeout=30.0)


# Sem Authorization fixo no cliente: a credencial vem de usuario_whatsapp_config
# (do administrador vigente) e é resolvida por chamada — pode mudar sem restart
# (reconfiguração, transferência de administrador).
def _get_client() -> httpx.AsyncClient:
    return _client_state.get()


def _auth_headers(config: dict) -> dict:
    return {"Authorization": f"Bearer {config['wapp_token']}"}


async def fechar() -> None:
    await _client_state.close()


def _levantar_erro(data: dict) -> None:
    code = data.get("error", {}).get("code", 0)
    msg = data.get("error", {}).get("message", str(data))
    if code == 190:
        raise WappTokenExpired(msg)
    if code == 130429:
        raise WappRateLimited(msg)
    if code in (131026, 131051):
        raise WappNumberNotOnWhatsApp(msg)
    if 132000 <= code <= 132999:
        raise WappTemplateRejected(msg)
    raise WappError(f"{code}: {msg}")


# Item 3.28: sem número, o envio vai pelo BSUID no campo "recipient" (a Meta usa "to" quando vêm os dois).
def _destino(numero: str, bsuid: str | None) -> dict:
    if numero:
        return {"to": numero}
    if bsuid:
        return {"recipient_type": "individual", "recipient": bsuid}
    raise WappError("envio sem número e sem BSUID")


async def enviar_mensagem_texto(numero: str, corpo: str, config: dict, bsuid: str | None = None) -> str:
    await rate_limiter.throttle(numero or bsuid or "")
    payload = {
        "messaging_product": "whatsapp",
        **_destino(numero, bsuid),
        "type": "text",
        "text": {"body": corpo},
    }
    resp = await _get_client().post(f"/{config['wapp_phone_id']}/messages", json=payload, headers=_auth_headers(config))
    data = resp.json()
    if resp.status_code != 200:
        _levantar_erro(data)
    return data["messages"][0]["id"]


async def enviar_template(numero: str, template_nome: str, params: dict, config: dict, bsuid: str | None = None) -> str:
    await rate_limiter.throttle(numero or bsuid or "")
    payload = {
        "messaging_product": "whatsapp",
        **_destino(numero, bsuid),
        "type": "template",
        "template": {
            "name": template_nome,
            "language": {"code": params.get("idioma", "pt_BR")},
            "components": params.get("componentes", []),
        },
    }
    resp = await _get_client().post(f"/{config['wapp_phone_id']}/messages", json=payload, headers=_auth_headers(config))
    data = resp.json()
    if resp.status_code != 200:
        _levantar_erro(data)
    return data["messages"][0]["id"]


# Item 3.28: botão da Meta para a pessoa compartilhar o número; mensagem livre, só com a janela de 24 h aberta.
async def enviar_pedido_numero(numero: str, corpo: str, config: dict, bsuid: str | None = None) -> str:
    await rate_limiter.throttle(numero or bsuid or "")
    payload = {
        "messaging_product": "whatsapp",
        **_destino(numero, bsuid),
        "type": "interactive",
        "interactive": {
            "type": "request_contact_info",
            "body": {"text": corpo},
            "action": {"name": "request_contact_info"},
        },
    }
    resp = await _get_client().post(f"/{config['wapp_phone_id']}/messages", json=payload, headers=_auth_headers(config))
    data = resp.json()
    if resp.status_code != 200:
        _levantar_erro(data)
    return data["messages"][0]["id"]


# Marcar a última recebida como lida marca também as anteriores da conversa (documentação da Meta, item 3.16).
async def marcar_como_lida(wamid: str, config: dict) -> None:
    payload = {"messaging_product": "whatsapp", "status": "read", "message_id": wamid}
    resp = await _get_client().post(f"/{config['wapp_phone_id']}/messages", json=payload, headers=_auth_headers(config))
    data = resp.json()
    if resp.status_code != 200 or not data.get("success"):
        _levantar_erro(data)


async def fazer_upload_midia(caminho: str, mime_type: str, config: dict) -> str:
    import pathlib

    path = pathlib.Path(caminho)
    content = path.read_bytes()
    resp = await _get_client().post(
        f"/{config['wapp_phone_id']}/media",
        data={"messaging_product": "whatsapp", "type": mime_type},
        files={"file": (path.name, content, mime_type)},
        headers=_auth_headers(config),
    )
    data = resp.json()
    if resp.status_code != 200:
        _levantar_erro(data)
    return data["id"]


async def obter_midia(midia_id: str, config: dict) -> dict:
    resp = await _get_client().get(f"/{quote(midia_id, safe='')}", headers=_auth_headers(config))
    data = resp.json()
    if resp.status_code != 200:
        _levantar_erro(data)
    return data


async def baixar_midia(url: str, config: dict) -> bytes:
    if not url.startswith("https://"):
        raise WappError("download da mídia: URL não https")
    resp = await _get_client().get(url, headers=_auth_headers(config))
    if resp.status_code != 200:
        try:
            data = resp.json()
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("error"):
            _levantar_erro(data)
        raise WappError(f"download da mídia: HTTP {resp.status_code}")
    return resp.content


async def listar_templates(config: dict) -> list[dict]:
    templates: list[dict] = []
    proxima_url: str | None = f"/{config['wapp_waba_id']}/message_templates"
    params: dict | None = {"limit": 250}
    while proxima_url:
        resp = await _get_client().get(proxima_url, params=params, headers=_auth_headers(config))
        data = resp.json()
        if resp.status_code != 200:
            _levantar_erro(data)
        templates.extend(data.get("data", []))
        proxima_url = data.get("paging", {}).get("next")
        params = None
    return templates


async def excluir_template(nome: str, hsm_id: str, config: dict) -> None:
    resp = await _get_client().delete(
        f"/{config['wapp_waba_id']}/message_templates",
        params={"name": nome, "hsm_id": hsm_id},
        headers=_auth_headers(config),
    )
    data = resp.json()
    if resp.status_code != 200 or not data.get("success"):
        _levantar_erro(data)


async def verificar_numero(numero: str, config: dict) -> bool:
    payload = {
        "messaging_product": "whatsapp",
        "contacts": [{"wa_id": numero.lstrip("+")}],
    }
    resp = await _get_client().post(f"/{config['wapp_phone_id']}/contacts", json=payload, headers=_auth_headers(config))
    if resp.status_code != 200:
        return False
    contacts = resp.json().get("contacts", [])
    return bool(contacts and contacts[0].get("wa_id"))
