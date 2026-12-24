from abc import ABC, abstractmethod


class BasePaymentGateway(ABC):
    """Interface comum dos gateways de pagamento (orquestrador interno do QiON).

    `consultar_status()` é de primeira classe, não opcional: o aviso do webhook
    não é fonte de verdade, e a cobrança é reconsultada antes de qualquer baixa —
    todo gateway usa a mesma interface.
    """

    @abstractmethod
    async def gerar_cobranca(self, transacao: dict) -> dict:
        """Cria a cobrança no gateway. Retorna dict com pelo menos
        `gateway_cobranca_id`, `gateway_link_pagamento` e `gateway_status_bruto`.
        """

    @abstractmethod
    async def consultar_status(self, gateway_cobranca_id: str) -> dict:
        """Lê o estado atual da cobrança no gateway (fonte de verdade). Retorna
        dict com `status` (PENDING/PAID/FAILED/EXPIRED), `gateway_status_bruto`
        e `forma_pagamento` (str | None).
        """

    @abstractmethod
    def verificar_assinatura(self, body: bytes, signature: str) -> bool:
        """Valida a assinatura do webhook. Sem segredo gravado ou sem assinatura,
        rejeita, em qualquer ambiente."""
