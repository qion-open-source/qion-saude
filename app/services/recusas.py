# Item 1.125: o serviço diz que tipo de recusa é; a rota escolhe o código por erros.status_da_recusa.
class RegistroNaoEncontradoError(ValueError):
    pass


class AcessoNegadoError(ValueError):
    pass


class AcaoNaoPermitidaError(ValueError):
    pass
