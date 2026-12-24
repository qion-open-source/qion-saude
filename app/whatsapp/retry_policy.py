from datetime import datetime, timedelta

from app.utils import agora
from app.whatsapp.exceptions import (
    WappError,
    WappNumberNotOnWhatsApp,
    WappTemplateRejected,
    WappTokenExpired,
)

_BACKOFF_S = [60, 300, 900]


def deve_tentar_novamente(tentativas: int, erro: WappError) -> bool:
    if isinstance(erro, (WappTokenExpired, WappNumberNotOnWhatsApp, WappTemplateRejected)):
        return False
    return tentativas < len(_BACKOFF_S)


def proximo_agendamento(tentativas: int, erro: WappError) -> datetime:
    idx = min(tentativas - 1, len(_BACKOFF_S) - 1)
    return agora() + timedelta(seconds=_BACKOFF_S[idx])


def status_final(erro: WappError) -> str:
    if isinstance(erro, WappNumberNotOnWhatsApp):
        return "cancelado"
    return "falhou"
