from app.settings import settings


def cobranca_whatsapp_habilitada() -> bool:
    # Ligada por servidor (item 22.7): QUION_COBRANCA_HABILITADA=true no .env; sem a variável, fica desligada.
    return settings.cobranca_habilitada
