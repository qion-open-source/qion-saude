class WappError(Exception):
    pass


class WappTokenExpired(WappError):
    pass


class WappRateLimited(WappError):
    pass


class WappNumberNotOnWhatsApp(WappError):
    pass


class WappTemplateRejected(WappError):
    pass
