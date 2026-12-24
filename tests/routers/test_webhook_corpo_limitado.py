import pytest
from starlette.requests import Request

_TETO = 1_048_576


def _pedido_que_nao_pode_ser_lido(content_length: str) -> Request:
    async def receive():
        raise AssertionError("o corpo foi lido")

    scope = {"type": "http", "method": "POST", "headers": [(b"content-length", content_length.encode())]}
    return Request(scope, receive)


# Item 25.5: rota pública não junta na memória o corpo de quem ainda não provou quem é.
async def test_content_length_acima_do_teto_recusa_sem_ler_o_corpo():
    from app import corpo_limitado

    assert await corpo_limitado.ler_corpo_com_teto(_pedido_que_nao_pode_ser_lido(str(_TETO + 1)), _TETO) is None


def test_teto_dos_webhooks_e_1_mib():
    from app import corpo_limitado

    assert corpo_limitado.TETO_CORPO_WEBHOOK == _TETO


@pytest.fixture
def chamadas_whatsapp(monkeypatch):
    chamadas = []

    async def _registra(body, signature, conn):
        chamadas.append(len(body))
        return {"ok": True}

    monkeypatch.setattr("app.whatsapp.webhook_handler.handle_post_webhook", _registra)
    return chamadas


def test_webhook_whatsapp_acima_do_teto_responde_413_sem_conferir_a_assinatura(client, chamadas_whatsapp):
    resp = client.post("/whatsapp/webhook", content=b"x" * (_TETO + 1), headers={"X-Hub-Signature-256": "x"})

    assert resp.status_code == 413
    assert chamadas_whatsapp == []


def test_webhook_whatsapp_no_teto_segue_para_a_assinatura(client, chamadas_whatsapp):
    resp = client.post("/whatsapp/webhook", content=b"x" * _TETO, headers={"X-Hub-Signature-256": "x"})

    assert resp.status_code == 200
    assert chamadas_whatsapp == [_TETO]


@pytest.fixture
def chamadas_asaas(monkeypatch):
    chamadas = []

    async def _registra(webhook_id_publico, body, token, conn):
        chamadas.append(len(body))
        return {"ok": True}

    monkeypatch.setattr("app.services.pagamentos_webhook.handle_webhook_asaas", _registra)
    return chamadas


def test_webhook_asaas_acima_do_teto_responde_413_sem_conferir_o_token(client, chamadas_asaas):
    resp = client.post("/api/v1/webhooks/pagamentos/asaas/w-pf", content=b"x" * (_TETO + 1))

    assert resp.status_code == 413
    assert chamadas_asaas == []


def test_webhook_asaas_no_teto_segue_para_o_token(client, chamadas_asaas):
    resp = client.post("/api/v1/webhooks/pagamentos/asaas/w-pf", content=b"x" * _TETO)

    assert resp.status_code == 200
    assert chamadas_asaas == [_TETO]
