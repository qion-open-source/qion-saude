import logging
import secrets

import httpx
import phonenumbers

from app.marca import nome_sistema
from app.services._credencial_cifrada_utils import LazyAsyncClient
from app.services.pagamentos.base import BasePaymentGateway
from app.services.pagamentos.exceptions import GatewayIndisponivelError, RespostaPerdidaError

_BASE_URLS = {"producao": "https://api.asaas.com", "sandbox": "https://api-sandbox.asaas.com"}
_TIMEOUT = 30.0
# O Asaas exige User-Agent nas contas criadas desde 13/06/2024; fica em ASCII porque vai em cabeçalho HTTP.
_USER_AGENT = "qion-saude"

# Só o que muda a situação da cobrança (D12 e D13); o webhook reconsulta a cobrança antes de agir.
EVENTOS_WEBHOOK = (
    "PAYMENT_CONFIRMED",
    "PAYMENT_RECEIVED",
    "PAYMENT_OVERDUE",
    "PAYMENT_DELETED",
    "PAYMENT_RESTORED",
    "PAYMENT_REFUNDED",
    "PAYMENT_PARTIALLY_REFUNDED",
    "PAYMENT_RECEIVED_IN_CASH_UNDONE",
    "PAYMENT_CHARGEBACK_REQUESTED",
    "PAYMENT_CHARGEBACK_DISPUTE",
    "PAYMENT_AWAITING_CHARGEBACK_REVERSAL",
)

_FORMAS = {"PIX": "pix", "BOLETO": "boleto", "CREDIT_CARD": "credito", "DEBIT_CARD": "debito"}
_EM_ABERTO = frozenset({"PENDING", "OVERDUE", "CONFIRMED", "AWAITING_RISK_ANALYSIS"})

_log = logging.getLogger(__name__)

_clients = {ambiente: LazyAsyncClient(base_url=url, timeout=_TIMEOUT) for ambiente, url in _BASE_URLS.items()}


async def fechar() -> None:
    for estado in _clients.values():
        await estado.close()


def situacao_da_cobranca(status: str | None, billing_type: str | None) -> str | None:
    # D12: RECEIVED dá baixa; CONFIRMED só no cartão (Pix em conta PF fica em CONFIRMED até 72 h e pode voltar).
    if status in ("RECEIVED", "RECEIVED_IN_CASH") or (status == "CONFIRMED" and billing_type == "CREDIT_CARD"):
        return "PAID"
    if status in _EM_ABERTO:
        return "PENDING"
    return None


def forma_de_pagamento(status: str | None, billing_type: str | None) -> str | None:
    if "RECEIVED_IN_CASH" in (status, billing_type):
        return "dinheiro"
    return _FORMAS.get(billing_type or "")


def _celular(telefone: str | None) -> str | None:
    # Item 22.17: o Asaas recusa o estorno de boleto de cliente sem celular; vai com DDD e sem o 55 (11990000000).
    try:
        numero = phonenumbers.parse((telefone or "").strip(), "BR")
    except phonenumbers.NumberParseException:
        return None
    if numero.country_code != 55 or not phonenumbers.is_valid_number(numero):
        return None
    if phonenumbers.number_type(numero) != phonenumbers.PhoneNumberType.MOBILE:
        return None
    return str(numero.national_number)


def _motivo(resp: httpx.Response) -> str:
    # Só as descrições devolvidas pelo Asaas; a chave vai no cabeçalho e nunca aparece aqui.
    try:
        dados = resp.json()
    except ValueError:
        return "sem mensagem"
    erros = dados.get("errors") if isinstance(dados, dict) else None
    if not isinstance(erros, list):
        return "sem mensagem"
    textos = [str(e.get("description") or "") for e in erros if isinstance(e, dict)]
    return " ".join(" ".join(textos).split())[:200] or "sem mensagem"


def _lista(dados: dict, acao: str) -> list:
    # Sem a lista esperada não há como saber o que já existe na conta: para antes de qualquer escrita.
    lista = dados.get("data")
    if not isinstance(lista, list):
        raise GatewayIndisponivelError(f"O Asaas devolveu uma resposta inesperada ao {acao}.")
    return [item for item in lista if isinstance(item, dict)]


def _campo(dados: dict, campo: str, acao: str) -> str:
    valor = dados.get(campo)
    if not valor or not isinstance(valor, str):
        raise GatewayIndisponivelError(f"O Asaas devolveu uma resposta sem {campo} ao {acao}.")
    return valor


class AsaasGateway(BasePaymentGateway):
    nome = "asaas"

    def __init__(
        self,
        api_key: str,
        webhook_token: str = "",
        ambiente: str = "producao",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if ambiente not in _BASE_URLS:
            raise ValueError("Ambiente inválido.")
        self._api_key = api_key
        self._webhook_token = webhook_token
        self.ambiente = ambiente
        self._client = client

    def _cliente(self) -> httpx.AsyncClient:
        return self._client if self._client is not None else _clients[self.ambiente].get()

    def _headers(self) -> dict:
        return {"access_token": self._api_key, "User-Agent": _USER_AGENT}

    async def _pedir(
        self,
        metodo: str,
        caminho: str,
        acao: str,
        params: dict | None = None,
        corpo: dict | None = None,
        aceitar_404: bool = False,
    ) -> dict | None:
        try:
            resp = await self._cliente().request(metodo, caminho, params=params, json=corpo, headers=self._headers())
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # Sem conexão, o pedido nem saiu daqui.
            raise GatewayIndisponivelError(f"Falha de comunicação com o Asaas ao {acao}.") from exc
        except httpx.HTTPError as exc:
            raise RespostaPerdidaError(f"Falha de comunicação com o Asaas ao {acao}.") from exc
        if aceitar_404 and resp.status_code == 404:
            return None
        if resp.status_code == 401:
            raise GatewayIndisponivelError(
                "O Asaas recusou a chave de API. Confira a chave e o ambiente (produção ou teste) da credencial."
            )
        if resp.status_code >= 400:
            erro = RespostaPerdidaError if resp.status_code >= 500 else GatewayIndisponivelError
            raise erro(f"O Asaas respondeu {resp.status_code} ao {acao}: {_motivo(resp)}")
        try:
            dados = resp.json()
        except ValueError:
            dados = None
        if not isinstance(dados, dict):
            raise RespostaPerdidaError(f"O Asaas devolveu uma resposta inesperada ao {acao}.")
        return dados

    async def garantir_cliente(self, pessoa: dict) -> str:
        cpf = "".join(c for c in str(pessoa.get("cpf") or "") if c.isdigit())
        if not cpf:
            raise ValueError("O pagador não tem CPF cadastrado.")
        celular = _celular(pessoa.get("telefone"))
        acao = "procurar o cliente"
        achados = _lista(await self._pedir("GET", "/v3/customers", acao, params={"cpfCnpj": cpf, "limit": 10}), acao)
        cliente = next((c for c in achados if not c.get("deleted")), None)
        if cliente:
            cliente_id = _campo(cliente, "id", acao)
            mudancas = {}
            if not cliente.get("notificationDisabled"):
                # Cliente que já existia na conta: sem isto o Asaas avisaria o pagador por conta própria.
                mudancas["notificationDisabled"] = True
            if celular and not cliente.get("mobilePhone"):
                # Item 22.17: completa só o celular que falta; o que já está no Asaas não muda.
                mudancas["mobilePhone"] = celular
            if mudancas:
                await self._pedir("PUT", f"/v3/customers/{cliente_id}", "atualizar o cliente", corpo=mudancas)
            return cliente_id
        # E-mail e telefone fixo não vão, porque o aviso ao pagador é do sistema; o celular vai pelo item 22.17.
        corpo = {
            "name": pessoa["nome"],
            "cpfCnpj": cpf,
            "externalReference": str(pessoa["id"]),
            "notificationDisabled": True,
        }
        if celular:
            corpo["mobilePhone"] = celular
        acao = "criar o cliente"
        return _campo(await self._pedir("POST", "/v3/customers", acao, corpo=corpo), "id", acao)

    async def gerar_cobranca(self, transacao: dict) -> dict:
        # D10: cobrança avulsa em que o pagador escolhe Pix, boleto ou cartão na fatura.
        # Item 25.3: referência única por tentativa, para achar só a cobrança deste pedido se a resposta se perder.
        referencia = f"{transacao['id']}-{secrets.token_hex(4)}"
        corpo = {
            "customer": transacao["cliente_id"],
            "billingType": "UNDEFINED",
            "value": round(float(transacao["valor"]), 2),
            "dueDate": transacao["vencimento"],
            "description": transacao.get("descricao") or "",
            "externalReference": referencia,
        }
        acao = "criar a cobrança"
        dados = None
        try:
            dados = await self._pedir("POST", "/v3/payments", acao, corpo=corpo)
            return {
                "gateway_cobranca_id": _campo(dados, "id", acao),
                "gateway_link_pagamento": _campo(dados, "invoiceUrl", acao),
                "gateway_status_bruto": dados.get("status"),
            }
        except GatewayIndisponivelError as exc:
            # Recusa (4xx) ou falta de conexão não cria nada; nos outros casos a cobrança pode existir no Asaas.
            if dados is not None or isinstance(exc, RespostaPerdidaError):
                await self._desfazer_criacao(referencia, (dados or {}).get("id"))
            raise

    async def _desfazer_criacao(self, referencia: str, cobranca_id: str | None) -> None:
        # Nunca levanta: quem chama já vai devolver o erro da criação, que é o que a tela mostra.
        acao = "procurar a cobrança sem resposta"
        try:
            ids = [cobranca_id]
            if not cobranca_id:
                params = {"externalReference": referencia, "limit": 10}
                achadas = _lista(await self._pedir("GET", "/v3/payments", acao, params=params), acao)
                minhas = [c for c in achadas if c.get("externalReference") == referencia and not c.get("deleted")]
                ids = [c.get("id") for c in minhas]
            canceladas = [c for c in ids if c and await self.cancelar_cobranca(c)]
        except GatewayIndisponivelError:
            canceladas = []
        if canceladas:
            _log.warning("Cobrança %s criada sem resposta completa foi cancelada no Asaas.", ", ".join(canceladas))
        else:
            _log.warning("Cobrança de referência %s pode ter ficado sem uso no Asaas: conferir por lá.", referencia)

    async def consultar_status(self, gateway_cobranca_id: str) -> dict:
        acao = "consultar a cobrança"
        dados = await self._pedir("GET", f"/v3/payments/{gateway_cobranca_id}", acao, aceitar_404=True)
        if dados is None:
            # A conta não conhece a cobrança: não está em aberto nem paga; quem chama só registra.
            return {"status": None, "gateway_status_bruto": "NOT_FOUND", "forma_pagamento": None}
        # Cobrança removida (no painel do Asaas ou pelo sistema) não está em aberto, seja qual for o status que traga.
        bruto = "DELETED" if dados.get("deleted") is True else dados.get("status")
        tipo = dados.get("billingType")
        return {
            "status": situacao_da_cobranca(bruto, tipo),
            "gateway_status_bruto": bruto,
            "forma_pagamento": forma_de_pagamento(bruto, tipo),
        }

    async def cancelar_cobranca(self, gateway_cobranca_id: str) -> bool:
        dados = await self._pedir(
            "DELETE", f"/v3/payments/{gateway_cobranca_id}", "cancelar a cobrança", aceitar_404=True
        )
        if dados is None:
            return False
        if dados.get("deleted") is not True:
            raise GatewayIndisponivelError("O Asaas não confirmou o cancelamento da cobrança.")
        return True

    async def cobranca_existe(self, gateway_cobranca_id: str) -> bool:
        # Troca de chave (item 22.6): 404 quer dizer que a cobrança não é da conta desta chave.
        dados = await self._pedir("GET", f"/v3/payments/{gateway_cobranca_id}", "conferir a cobrança", aceitar_404=True)
        return dados is not None

    async def registrar_webhook(self, url: str, token: str, email: str) -> str:
        acao = "listar os webhooks"
        existentes = _lista(await self._pedir("GET", "/v3/webhooks", acao, params={"limit": 100}), acao)
        corpo = {
            "name": f"{nome_sistema()} - cobranças",
            "url": url,
            "email": email,
            "enabled": True,
            "interrupted": False,
            "apiVersion": 3,
            "authToken": token,
            "sendType": "SEQUENTIALLY",
            "events": list(EVENTOS_WEBHOOK),
        }
        # O mesmo endereço já registrado é atualizado (token regravado, fila religada); a conta aceita até 10 webhooks.
        existente = next((w for w in existentes if w.get("url") == url), None)
        if existente:
            webhook_id = _campo(existente, "id", acao)
            await self._pedir("PUT", f"/v3/webhooks/{webhook_id}", "atualizar o webhook", corpo=corpo)
            return webhook_id
        acao = "registrar o webhook"
        return _campo(await self._pedir("POST", "/v3/webhooks", acao, corpo=corpo), "id", acao)

    def verificar_assinatura(self, body: bytes, signature: str) -> bool:
        # No Asaas a "assinatura" é o token do cabeçalho asaas-access-token; sem token gravado, nada passa.
        if not self._webhook_token or not signature:
            return False
        return secrets.compare_digest(self._webhook_token.encode(), signature.encode())
