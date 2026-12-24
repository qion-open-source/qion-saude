import json

import httpx
import pytest
from cryptography.fernet import Fernet

from app.services import email_config
from app.services.email import obter_gateway_email
from app.services.email.brevo import BrevoEmailGateway
from app.services.email.exceptions import CredencialAusenteError, EmailGatewayIndisponivelError
from app.settings import settings


@pytest.fixture
def fernet_key(monkeypatch):
    chave = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "email_fernet_key", chave)
    return chave


def _criar_usuario(db, papel: str, email: str) -> int:
    cur = db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)", (f"U {papel}", email, email))
    cur2 = db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', ?)",
        (cur.lastrowid, email, papel),
    )
    db.commit()
    return cur2.lastrowid


# ── BrevoEmailGateway (mock de httpx — nenhum teste toca rede) ────────────────


def _gateway_mock(handler, *, api_key="xkeysib-fake-x", remetente_email="no-reply@qion.example"):
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(base_url="https://api.brevo.com", transport=transport)
    return BrevoEmailGateway(api_key=api_key, remetente_email=remetente_email, client=client)


def test_brevo_sem_remetente_nome_usa_nome_da_marca(monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    gw = BrevoEmailGateway(api_key="k", remetente_email="a@b.c")
    assert gw._remetente_nome == "Clínica Exemplo"


async def test_enviar_mapeia_resposta_e_envia_cabecalho_api_key():
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturado["url"] = str(request.url)
        capturado["api_key"] = request.headers.get("api-key")
        capturado["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "msg_1"})

    gw = _gateway_mock(handler)
    out = await gw.enviar(
        destinatario_email="fulano@t.com",
        destinatario_nome="Fulano",
        assunto="Seu código de verificação QiON",
        corpo_texto="Seu código é 123456.",
    )
    assert out == {"mensagem_id": "msg_1"}
    assert capturado["url"].endswith("/v3/smtp/email")
    assert capturado["api_key"] == "xkeysib-fake-x"
    assert capturado["body"]["sender"] == {"name": "QiON", "email": "no-reply@qion.example"}
    assert capturado["body"]["to"] == [{"email": "fulano@t.com", "name": "Fulano"}]
    assert capturado["body"]["subject"] == "Seu código de verificação QiON"
    assert capturado["body"]["textContent"] == "Seu código é 123456."
    assert capturado["body"]["htmlContent"] == "Seu código é 123456."


async def test_enviar_com_nome_de_remetente_do_envio_mantem_o_endereco_da_configuracao():
    corpos = []

    def handler(request: httpx.Request) -> httpx.Response:
        corpos.append(json.loads(request.content))
        return httpx.Response(201, json={"messageId": "msg_2"})

    gw = _gateway_mock(handler)
    campos = {"destinatario_email": "fulano@t.com", "destinatario_nome": "Fulano", "assunto": "A", "corpo_texto": "B"}
    await gw.enviar(**campos, remetente_nome="Clínica Sol")
    await gw.enviar(**campos, remetente_nome="")

    assert corpos[0]["sender"] == {"name": "Clínica Sol", "email": "no-reply@qion.example"}
    assert corpos[1]["sender"] == {"name": "QiON", "email": "no-reply@qion.example"}


async def test_enviar_erro_http_vira_gateway_indisponivel():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"code": "internal_error", "message": "boom"})

    gw = _gateway_mock(handler)
    with pytest.raises(EmailGatewayIndisponivelError):
        await gw.enviar(destinatario_email="fulano@t.com", destinatario_nome="Fulano", assunto="x", corpo_texto="y")


async def test_enviar_erro_de_rede_vira_gateway_indisponivel():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("falha de rede", request=request)

    gw = _gateway_mock(handler)
    with pytest.raises(EmailGatewayIndisponivelError):
        await gw.enviar(destinatario_email="fulano@t.com", destinatario_nome="Fulano", assunto="x", corpo_texto="y")


async def test_enviar_erro_de_rede_leva_so_o_tipo_do_erro():
    # Item 19.161: a mensagem vai à tela do e-mail de teste e ao detalhe da cobrança; o texto do httpx fica de fora.
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("segredo-do-erro", request=request)

    gw = _gateway_mock(handler)
    with pytest.raises(EmailGatewayIndisponivelError) as erro:
        await gw.enviar(destinatario_email="fulano@t.com", destinatario_nome="Fulano", assunto="x", corpo_texto="y")
    assert str(erro.value) == "Falha de comunicação com a Brevo ao enviar o e-mail (ConnectError)."


# ── obter_gateway_email (factory) ──────────────────────────────────────────


def test_obter_gateway_email_sem_config_ativa_levanta_credencial_ausente(db_conn, fernet_key):
    with pytest.raises(CredencialAusenteError):
        obter_gateway_email(db_conn)


def test_obter_gateway_email_retorna_brevo_com_credencial_decifrada(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-real", "remetente_email": "no-reply@qion.example"}, db_conn)

    gw = obter_gateway_email(db_conn)
    assert isinstance(gw, BrevoEmailGateway)
    assert gw._api_key == "xkeysib-fake-real"
    assert gw._remetente_email == "no-reply@qion.example"


async def test_enviar_erro_http_traz_codigo_e_mensagem_da_brevo_sem_a_api_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": "unauthorized", "message": "unrecognised IP address 203.0.113.7"})

    gw = _gateway_mock(handler)
    with pytest.raises(EmailGatewayIndisponivelError) as exc_info:
        await gw.enviar(destinatario_email="fulano@t.com", destinatario_nome="Fulano", assunto="x", corpo_texto="y")
    assert "401" in str(exc_info.value)
    assert "unrecognised IP address 203.0.113.7" in str(exc_info.value)
    assert "xkeysib-fake-x" not in str(exc_info.value)


async def test_enviar_erro_http_sem_json_usa_o_texto_da_resposta():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="Bad Gateway")

    gw = _gateway_mock(handler)
    with pytest.raises(EmailGatewayIndisponivelError) as exc_info:
        await gw.enviar(destinatario_email="fulano@t.com", destinatario_nome="Fulano", assunto="x", corpo_texto="y")
    assert "502" in str(exc_info.value)
    assert "Bad Gateway" in str(exc_info.value)
