import logging
from pathlib import Path

from cryptography.fernet import Fernet

from app.services._credencial_cifrada_utils import gravar_chave_fernet_env
from app.settings import settings

_log = logging.getLogger(__name__)
_ENV_PATH = Path(__file__).parent.parent.parent.parent / ".env"
_ENV_VAR = "QUION_PAGAMENTOS_FERNET_KEY"


def get_fernet() -> Fernet:
    chave = settings.pagamentos_fernet_key
    if not chave:
        chave = Fernet.generate_key().decode()
        gravar_chave_fernet_env(_ENV_PATH, _ENV_VAR, chave)
        settings.pagamentos_fernet_key = chave
    return Fernet(chave.encode() if isinstance(chave, str) else chave)


def cifrar(payload: bytes) -> bytes:
    return get_fernet().encrypt(payload)


def decifrar(token: bytes) -> bytes:
    return get_fernet().decrypt(token)
