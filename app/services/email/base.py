from abc import ABC, abstractmethod


class BaseEmailGateway(ABC):
    """Interface comum dos gateways de e-mail transacional (orquestrador interno
    do QiON). Genérica (não amarrada a "código de verificação") para permitir
    reuso futuro por outras finalidades de e-mail transacional.
    """

    @abstractmethod
    async def enviar(
        self,
        destinatario_email: str,
        destinatario_nome: str,
        assunto: str,
        corpo_texto: str,
        corpo_html: str | None = None,
        remetente_nome: str | None = None,
    ) -> dict:
        """Envia o e-mail. Retorna dict com pelo menos `mensagem_id` (str | None).
        `remetente_nome` troca, só neste envio, o nome do remetente da configuração."""
