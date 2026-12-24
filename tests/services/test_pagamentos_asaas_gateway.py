import json
import re

import httpx
import pytest

from app.services import pagamentos
from app.services.pagamentos.exceptions import CredencialAusenteError, GatewayIndisponivelError

_CHAVE = "chave-de-teste-nunca-em-mensagem"
_COBRANCA = {"id": 42, "valor": 10, "cliente_id": "cus_1", "vencimento": "2026-12-20"}


def _gateway(handler, **kwargs):
    from app.services.pagamentos import asaas

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://asaas.test")
    return asaas.AsaasGateway(api_key=_CHAVE, client=client, **kwargs)


def _roteiro(respostas):
    pedidos = []

    def handler(request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content) if request.content else None
        pedidos.append((request.method, request.url.path, dict(request.url.params), corpo, request.headers))
        status, dados = respostas[(request.method, request.url.path)]
        return httpx.Response(status, json=dados)

    return handler, pedidos


def test_endereco_por_ambiente_e_ambiente_invalido():
    from app.services.pagamentos import asaas

    assert asaas._BASE_URLS == {"producao": "https://api.asaas.com", "sandbox": "https://api-sandbox.asaas.com"}
    assert asaas.AsaasGateway(api_key=_CHAVE, ambiente="sandbox").ambiente == "sandbox"
    with pytest.raises(ValueError, match="Ambiente inválido"):
        asaas.AsaasGateway(api_key=_CHAVE, ambiente="homologacao")


async def test_chave_vai_no_cabecalho_access_token_com_user_agent():
    handler, pedidos = _roteiro({("GET", "/v3/payments/pay_1"): (200, {"status": "PENDING", "billingType": "PIX"})})

    await _gateway(handler).consultar_status("pay_1")

    cabecalhos = pedidos[0][4]
    assert cabecalhos["access_token"] == _CHAVE
    assert cabecalhos["user-agent"] == "qion-saude"
    assert "authorization" not in cabecalhos


async def test_garantir_cliente_reaproveita_o_da_conta_e_desliga_o_aviso_do_asaas():
    achados = {"data": [{"id": "cus_velho", "deleted": True}, {"id": "cus_1", "notificationDisabled": False}]}
    handler, pedidos = _roteiro(
        {("GET", "/v3/customers"): (200, achados), ("PUT", "/v3/customers/cus_1"): (200, {"id": "cus_1"})}
    )

    cliente = await _gateway(handler).garantir_cliente({"id": 7, "nome": "Ana Lima", "cpf": "111.444.777-35"})

    assert cliente == "cus_1"
    assert [(p[0], p[1]) for p in pedidos] == [("GET", "/v3/customers"), ("PUT", "/v3/customers/cus_1")]
    assert pedidos[0][2]["cpfCnpj"] == "11144477735"
    assert pedidos[1][3] == {"notificationDisabled": True}


async def test_garantir_cliente_cria_com_o_celular_e_sem_o_email_quando_a_conta_nao_tem():
    handler, pedidos = _roteiro(
        {("GET", "/v3/customers"): (200, {"data": []}), ("POST", "/v3/customers"): (200, {"id": "cus_9"})}
    )
    pessoa = {"id": 7, "nome": "Ana Lima", "cpf": "11144477735", "email": "ana@t.com", "telefone": "+5511999990000"}

    assert await _gateway(handler).garantir_cliente(pessoa) == "cus_9"
    assert pedidos[1][3] == {
        "name": "Ana Lima",
        "cpfCnpj": "11144477735",
        "externalReference": "7",
        "notificationDisabled": True,
        "mobilePhone": "11999990000",
    }


# ── item 22.17: celular do pagador no cliente do Asaas ──────────────────────


def _pessoa_com_telefone(telefone):
    return {"id": 7, "nome": "Ana Lima", "cpf": "11144477735", "telefone": telefone}


@pytest.mark.parametrize("telefone", [None, "", "1130000000", "+551130000000", "123", "+14155552671"])
async def test_garantir_cliente_cria_sem_celular_quando_o_telefone_nao_e_celular_do_brasil(telefone):
    handler, pedidos = _roteiro(
        {("GET", "/v3/customers"): (200, {"data": []}), ("POST", "/v3/customers"): (200, {"id": "cus_9"})}
    )

    assert await _gateway(handler).garantir_cliente(_pessoa_com_telefone(telefone)) == "cus_9"
    assert "mobilePhone" not in pedidos[1][3]


async def test_garantir_cliente_completa_o_celular_do_cliente_reaproveitado():
    achados = {"data": [{"id": "cus_1", "notificationDisabled": True, "mobilePhone": None}]}
    handler, pedidos = _roteiro(
        {("GET", "/v3/customers"): (200, achados), ("PUT", "/v3/customers/cus_1"): (200, {"id": "cus_1"})}
    )

    assert await _gateway(handler).garantir_cliente(_pessoa_com_telefone("+5511988887777")) == "cus_1"
    assert [(p[0], p[1]) for p in pedidos] == [("GET", "/v3/customers"), ("PUT", "/v3/customers/cus_1")]
    assert pedidos[1][3] == {"mobilePhone": "11988887777"}


async def test_garantir_cliente_reaproveitado_recebe_aviso_desligado_e_celular_num_so_pedido():
    achados = {"data": [{"id": "cus_1", "notificationDisabled": False}]}
    handler, pedidos = _roteiro(
        {("GET", "/v3/customers"): (200, achados), ("PUT", "/v3/customers/cus_1"): (200, {"id": "cus_1"})}
    )

    assert await _gateway(handler).garantir_cliente(_pessoa_com_telefone("(31) 98429-4661")) == "cus_1"
    assert [p[0] for p in pedidos] == ["GET", "PUT"]
    assert pedidos[1][3] == {"notificationDisabled": True, "mobilePhone": "31984294661"}


@pytest.mark.parametrize("telefone", ["+5511988887777", None])
async def test_garantir_cliente_reaproveitado_com_celular_e_aviso_desligado_fica_como_esta(telefone):
    achados = {"data": [{"id": "cus_1", "notificationDisabled": True, "mobilePhone": "11977776666"}]}
    handler, pedidos = _roteiro({("GET", "/v3/customers"): (200, achados)})

    assert await _gateway(handler).garantir_cliente(_pessoa_com_telefone(telefone)) == "cus_1"
    assert [p[0] for p in pedidos] == ["GET"]


async def test_garantir_cliente_para_antes_de_criar_quando_a_busca_vem_sem_lista():
    handler, pedidos = _roteiro({("GET", "/v3/customers"): (200, {"totalCount": 0})})

    with pytest.raises(GatewayIndisponivelError, match="resposta inesperada"):
        await _gateway(handler).garantir_cliente({"id": 7, "nome": "Ana Lima", "cpf": "11144477735"})
    assert [p[0] for p in pedidos] == ["GET"]


async def test_gerar_cobranca_avulsa_com_forma_a_escolher():
    resposta = {"id": "pay_1", "status": "PENDING", "invoiceUrl": "https://asaas.test/i/1"}
    handler, pedidos = _roteiro({("POST", "/v3/payments"): (200, resposta)})
    transacao = {
        "id": 42,
        "valor": 150.456,
        "cliente_id": "cus_1",
        "vencimento": "2026-12-20",
        "descricao": "Serviços — lançamento nº 42",
    }

    cobranca = await _gateway(handler).gerar_cobranca(transacao)

    assert cobranca == {
        "gateway_cobranca_id": "pay_1",
        "gateway_link_pagamento": "https://asaas.test/i/1",
        "gateway_status_bruto": "PENDING",
    }
    referencia = pedidos[0][3].pop("externalReference")
    assert re.fullmatch(r"42-[0-9a-f]{8}", referencia)
    assert pedidos[0][3] == {
        "customer": "cus_1",
        "billingType": "UNDEFINED",
        "value": 150.46,
        "dueDate": "2026-12-20",
        "description": "Serviços — lançamento nº 42",
    }


async def test_gerar_cobranca_sem_link_na_resposta_vira_erro():
    handler, pedidos = _roteiro(
        {
            ("POST", "/v3/payments"): (200, {"id": "pay_1", "status": "PENDING"}),
            ("DELETE", "/v3/payments/pay_1"): (200, {"id": "pay_1", "deleted": True}),
        }
    )

    with pytest.raises(GatewayIndisponivelError, match="invoiceUrl"):
        await _gateway(handler).gerar_cobranca(_COBRANCA)
    # Item 25.3: a cobrança que o Asaas já criou não fica sem dono.
    assert [(p[0], p[1]) for p in pedidos] == [("POST", "/v3/payments"), ("DELETE", "/v3/payments/pay_1")]


# ── item 25.3: a resposta da criação se perde ───────────────────────────────


def _asaas_que_perde_a_resposta(falha, achar=True, busca=200):
    pedidos = []
    criada = {}

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append((request.method, request.url.path))
        if request.method == "POST":
            criada["referencia"] = json.loads(request.content)["externalReference"]
            if isinstance(falha, Exception):
                raise falha
            return falha
        if request.method == "GET":
            outra = {"id": "pay_outra", "externalReference": "42"}
            minha = {"id": "pay_minha", "externalReference": request.url.params["externalReference"]}
            assert request.url.params["externalReference"] == criada["referencia"]
            return httpx.Response(busca, json={"data": [outra, minha] if achar else [outra]})
        return httpx.Response(200, json={"deleted": True})

    return handler, pedidos


@pytest.mark.parametrize(
    "falha",
    [
        httpx.ReadTimeout("demorou"),
        httpx.Response(502, json={}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={}),
    ],
    ids=["tempo_esgotado", "erro_5xx", "resposta_ilegivel", "resposta_vazia"],
)
async def test_cobranca_criada_sem_resposta_e_procurada_e_cancelada(falha):
    handler, pedidos = _asaas_que_perde_a_resposta(falha)

    with pytest.raises(GatewayIndisponivelError):
        await _gateway(handler).gerar_cobranca(_COBRANCA)

    assert pedidos == [("POST", "/v3/payments"), ("GET", "/v3/payments"), ("DELETE", "/v3/payments/pay_minha")]


@pytest.mark.parametrize(("achar", "busca"), [(False, 200), (True, 500)], ids=["nao_achada", "busca_falhou"])
async def test_cobranca_sem_resposta_que_nao_se_acha_vai_para_o_log(caplog, achar, busca):
    handler, pedidos = _asaas_que_perde_a_resposta(httpx.ReadTimeout("demorou"), achar, busca)

    with pytest.raises(GatewayIndisponivelError, match="criar a cobrança"):
        await _gateway(handler).gerar_cobranca(_COBRANCA)

    assert pedidos == [("POST", "/v3/payments"), ("GET", "/v3/payments")]
    assert "pode ter ficado sem uso no Asaas" in caplog.text
    assert _CHAVE not in caplog.text


@pytest.mark.parametrize(
    "falha", [httpx.ConnectError("sem rede"), httpx.Response(400, json={})], ids=["sem_conexao", "recusa"]
)
async def test_cobranca_que_o_asaas_nao_criou_nao_e_procurada(falha):
    handler, pedidos = _asaas_que_perde_a_resposta(falha)

    with pytest.raises(GatewayIndisponivelError):
        await _gateway(handler).gerar_cobranca(_COBRANCA)

    assert pedidos == [("POST", "/v3/payments")]


@pytest.mark.parametrize(
    ("bruto", "tipo", "status", "forma"),
    [
        ("RECEIVED", "PIX", "PAID", "pix"),
        ("CONFIRMED", "CREDIT_CARD", "PAID", "credito"),
        ("CONFIRMED", "PIX", "PENDING", "pix"),
        ("OVERDUE", "BOLETO", "PENDING", "boleto"),
        ("PENDING", "UNDEFINED", "PENDING", None),
        ("REFUNDED", "PIX", None, "pix"),
        ("RECEIVED_IN_CASH", "UNDEFINED", "PAID", "dinheiro"),
        ("RECEIVED", "RECEIVED_IN_CASH", "PAID", "dinheiro"),
    ],
)
async def test_consultar_status_segue_a_d12(bruto, tipo, status, forma):
    handler, _ = _roteiro({("GET", "/v3/payments/pay_1"): (200, {"status": bruto, "billingType": tipo})})

    assert await _gateway(handler).consultar_status("pay_1") == {
        "status": status,
        "gateway_status_bruto": bruto,
        "forma_pagamento": forma,
    }


async def test_cancelar_cobranca_e_cobranca_que_ja_nao_existe():
    handler, _ = _roteiro(
        {
            ("DELETE", "/v3/payments/pay_1"): (200, {"deleted": True, "id": "pay_1"}),
            ("DELETE", "/v3/payments/pay_2"): (404, {}),
        }
    )
    gateway = _gateway(handler)

    assert await gateway.cancelar_cobranca("pay_1") is True
    assert await gateway.cancelar_cobranca("pay_2") is False


async def test_cancelamento_que_o_asaas_nao_confirma_e_erro():
    handler, _ = _roteiro({("DELETE", "/v3/payments/pay_1"): (200, {"deleted": False, "id": "pay_1"})})

    with pytest.raises(GatewayIndisponivelError, match="não confirmou o cancelamento"):
        await _gateway(handler).cancelar_cobranca("pay_1")


async def test_cobranca_removida_no_asaas_nao_conta_como_em_aberto():
    removida = {"status": "PENDING", "billingType": "PIX", "deleted": True}
    handler, _ = _roteiro({("GET", "/v3/payments/pay_1"): (200, removida)})

    assert await _gateway(handler).consultar_status("pay_1") == {
        "status": None,
        "gateway_status_bruto": "DELETED",
        "forma_pagamento": "pix",
    }


async def test_cobranca_que_a_conta_nao_conhece_volta_sem_situacao():
    handler, _ = _roteiro({("GET", "/v3/payments/pay_1"): (404, {})})

    assert await _gateway(handler).consultar_status("pay_1") == {
        "status": None,
        "gateway_status_bruto": "NOT_FOUND",
        "forma_pagamento": None,
    }


async def test_cobranca_existe_na_conta_da_chave_ou_nao():
    handler, pedidos = _roteiro(
        {
            ("GET", "/v3/payments/pay_1"): (200, {"id": "pay_1", "status": "PENDING"}),
            ("GET", "/v3/payments/pay_2"): (404, {}),
            ("GET", "/v3/payments/pay_3"): (403, {"errors": [{"description": "Sem acesso."}]}),
        }
    )
    gateway = _gateway(handler)

    assert await gateway.cobranca_existe("pay_1") is True
    assert await gateway.cobranca_existe("pay_2") is False
    with pytest.raises(GatewayIndisponivelError, match="respondeu 403 ao conferir a cobrança: Sem acesso."):
        await gateway.cobranca_existe("pay_3")
    assert {p[4]["access_token"] for p in pedidos} == {_CHAVE}


async def test_registrar_webhook_cria_quando_o_endereco_nao_esta_na_conta():
    from app.services.pagamentos import asaas

    outros = {"data": [{"id": "wh_outro", "url": "https://outro.example/webhook"}]}
    handler, pedidos = _roteiro(
        {("GET", "/v3/webhooks"): (200, outros), ("POST", "/v3/webhooks"): (200, {"id": "wh_1"})}
    )
    url = "https://clinica.example/api/v1/webhooks/pagamentos/asaas/abc"

    assert await _gateway(handler).registrar_webhook(url, "t" * 64, "adm@t.com") == "wh_1"
    corpo = pedidos[1][3]
    assert (corpo["url"], corpo["email"], corpo["authToken"]) == (url, "adm@t.com", "t" * 64)
    assert (corpo["enabled"], corpo["interrupted"], corpo["apiVersion"], corpo["sendType"]) == (
        True,
        False,
        3,
        "SEQUENTIALLY",
    )
    assert corpo["events"] == list(asaas.EVENTOS_WEBHOOK)
    assert {"PAYMENT_RECEIVED", "PAYMENT_CONFIRMED", "PAYMENT_REFUNDED"} <= set(corpo["events"])


async def test_registrar_webhook_atualiza_o_que_ja_tem_o_mesmo_endereco():
    url = "https://clinica.example/api/v1/webhooks/pagamentos/asaas/abc"
    handler, pedidos = _roteiro(
        {
            ("GET", "/v3/webhooks"): (200, {"data": [{"id": "wh_7", "url": url}]}),
            ("PUT", "/v3/webhooks/wh_7"): (200, {"id": "wh_7"}),
        }
    )

    assert await _gateway(handler).registrar_webhook(url, "n" * 64, "adm@t.com") == "wh_7"
    assert [(p[0], p[1]) for p in pedidos] == [("GET", "/v3/webhooks"), ("PUT", "/v3/webhooks/wh_7")]
    assert (pedidos[1][3]["authToken"], pedidos[1][3]["interrupted"]) == ("n" * 64, False)


async def test_registrar_webhook_para_antes_de_escrever_quando_a_lista_nao_vem():
    handler, pedidos = _roteiro({("GET", "/v3/webhooks"): (200, {"hasMore": False})})

    with pytest.raises(GatewayIndisponivelError, match="resposta inesperada"):
        await _gateway(handler).registrar_webhook("https://clinica.example/w", "t" * 64, "adm@t.com")
    assert [p[0] for p in pedidos] == ["GET"]


async def test_erros_do_asaas_viram_mensagem_sem_a_chave():
    erro_400 = {
        "errors": [{"code": "invalid_dueDate", "description": "A data de vencimento não pode ser inferior à hoje"}]
    }
    handler, _ = _roteiro({("POST", "/v3/payments"): (400, erro_400), ("GET", "/v3/payments/pay_1"): (401, {})})
    gateway = _gateway(handler)
    transacao = {"id": 1, "valor": 10, "cliente_id": "cus_1", "vencimento": "2020-01-01"}

    with pytest.raises(GatewayIndisponivelError) as recusa:
        await gateway.gerar_cobranca(transacao)
    with pytest.raises(GatewayIndisponivelError) as chave:
        await gateway.consultar_status("pay_1")

    assert "400" in str(recusa.value) and "data de vencimento" in str(recusa.value)
    assert "recusou a chave" in str(chave.value)
    assert _CHAVE not in str(recusa.value) + str(chave.value)


async def test_falha_de_rede_vira_gateway_indisponivel():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede")

    with pytest.raises(GatewayIndisponivelError, match="Falha de comunicação"):
        await _gateway(handler).consultar_status("pay_1")


async def test_fechar_encerra_os_clientes_dos_dois_ambientes():
    from app.services.pagamentos import asaas

    for ambiente in ("producao", "sandbox"):
        asaas.AsaasGateway(api_key=_CHAVE, ambiente=ambiente)._cliente()
    await asaas.fechar()

    assert all(estado._client is None for estado in asaas._clients.values())


def test_token_do_webhook_conferido_por_igualdade_e_sem_token_nada_passa():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    com_token = _gateway(handler, webhook_token="segredo-do-webhook")

    assert com_token.verificar_assinatura(b"{}", "segredo-do-webhook") is True
    assert com_token.verificar_assinatura(b"{}", "outro") is False
    assert com_token.verificar_assinatura(b"{}", "") is False
    assert _gateway(handler).verificar_assinatura(b"{}", "") is False


def test_fabrica_usa_a_conta_da_propria_credencial():
    credencial = {"provedor": "asaas", "api_key": _CHAVE, "webhook_token": "tok", "ambiente": "sandbox"}

    gateway = pagamentos.obter_gateway_da_credencial(credencial)

    assert (gateway.nome, gateway.ambiente) == ("asaas", "sandbox")
    assert gateway.verificar_assinatura(b"", "tok") is True
    with pytest.raises(CredencialAusenteError):
        pagamentos.obter_gateway_da_credencial({**credencial, "api_key": ""})
    with pytest.raises(CredencialAusenteError):
        pagamentos.obter_gateway_da_credencial({**credencial, "provedor": "outro"})
