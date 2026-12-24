class PagamentoGatewayError(Exception):
    pass


class CredencialAusenteError(PagamentoGatewayError):
    pass


class GatewayIndisponivelError(PagamentoGatewayError):
    pass


# Item 25.3: o pedido pode ter sido cumprido pelo gateway mesmo sem uma resposta aproveitável.
class RespostaPerdidaError(GatewayIndisponivelError):
    pass


class AssinaturaInvalidaError(PagamentoGatewayError):
    pass
