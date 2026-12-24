class EmailGatewayError(Exception):
    pass


class CredencialAusenteError(EmailGatewayError):
    pass


class EmailGatewayIndisponivelError(EmailGatewayError):
    pass
