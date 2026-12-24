import httpx

from app.marca import nome_sistema
from app.services._credencial_cifrada_utils import LazyAsyncClient
from app.services.email.base import BaseEmailGateway
from app.services.email.exceptions import EmailGatewayIndisponivelError

_BASE_URL = "https://api.brevo.com"
_TIMEOUT = 30.0

_client_state = LazyAsyncClient(base_url=_BASE_URL, timeout=_TIMEOUT)


def _get_client() -> httpx.AsyncClient:
    return _client_state.get()


async def fechar() -> None:
    await _client_state.close()


def _motivo_brevo(resp: httpx.Response) -> str:
    # Só a mensagem devolvida pela Brevo (ex.: "Key not found"); a API key vai no cabeçalho e nunca aparece aqui.
    try:
        dados = resp.json()
        motivo = str(dados.get("message") or "") if isinstance(dados, dict) else ""
    except ValueError:
        motivo = resp.text
    motivo = " ".join(motivo.split())[:200]
    return motivo or "sem mensagem"


class BrevoEmailGateway(BaseEmailGateway):
    nome = "brevo"

    def __init__(
        self,
        api_key: str,
        remetente_email: str,
        remetente_nome: str = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._remetente_email = remetente_email
        self._remetente_nome = remetente_nome or nome_sistema()
        self._client = client

    def _cliente(self) -> httpx.AsyncClient:
        return self._client if self._client is not None else _get_client()

    def _headers(self) -> dict:
        return {"api-key": self._api_key, "accept": "application/json", "content-type": "application/json"}

    async def enviar(
        self,
        destinatario_email: str,
        destinatario_nome: str,
        assunto: str,
        corpo_texto: str,
        corpo_html: str | None = None,
        remetente_nome: str | None = None,
    ) -> dict:
        payload = {
            # D23: a cobrança sai com o nome do emissor; o endereço é sempre o remetente verificado da configuração.
            "sender": {"name": remetente_nome or self._remetente_nome, "email": self._remetente_email},
            "to": [{"email": destinatario_email, "name": destinatario_nome}],
            "subject": assunto,
            "htmlContent": corpo_html or corpo_texto,
            "textContent": corpo_texto,
        }
        try:
            resp = await self._cliente().post("/v3/smtp/email", json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            # Item 19.161: esta mensagem vai à tela e ao banco; do erro do httpx, só o tipo.
            raise EmailGatewayIndisponivelError(
                f"Falha de comunicação com a Brevo ao enviar o e-mail ({type(exc).__name__})."
            ) from exc
        if resp.status_code >= 400:
            raise EmailGatewayIndisponivelError(
                f"Brevo respondeu {resp.status_code} ao enviar o e-mail: {_motivo_brevo(resp)}"
            )
        dados = resp.json()
        return {"mensagem_id": dados.get("messageId")}
