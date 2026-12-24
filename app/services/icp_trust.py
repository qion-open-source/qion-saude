import logging
import re
from pathlib import Path

_log = logging.getLogger(__name__)


def carregar_certificados_pem(path: str | Path) -> list[bytes] | None:
    """Carrega certificados de um PEM concatenado. Retorna lista de DER ou None."""
    p = Path(path)
    if not p.exists():
        _log.warning("Bundle ICP não encontrado: %s", path)
        return None
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding

        pem_data = p.read_bytes()
        blocs = re.findall(
            rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
            pem_data,
            re.DOTALL,
        )
        certs = [x509.load_pem_x509_certificate(b).public_bytes(Encoding.DER) for b in blocs]
        return certs or None
    except Exception as exc:
        _log.warning("Falha ao carregar bundle ICP: %s", type(exc).__name__)
        return None
