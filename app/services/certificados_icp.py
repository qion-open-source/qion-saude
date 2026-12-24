import hashlib
import logging
import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from app.repositories import certificados_icp as repo
from app.services import auditoria
from app.services.arquivos_util import MAX_BYTES_CERTIFICADO
from app.services.recusas import AcessoNegadoError, RegistroNaoEncontradoError
from app.settings import settings

_log = logging.getLogger(__name__)
_ENV_PATH = Path(__file__).parent.parent.parent / ".env"
_MSG_CERTIFICADO_NAO_ENCONTRADO = "Certificado não encontrado"
_MSG_CERTIFICADO_DE_OUTRO_USUARIO = "Certificado pertence a outro usuário"


def _get_fernet():
    from cryptography.fernet import Fernet

    key_str = settings.icp_fernet_key
    if not key_str:
        key_str = Fernet.generate_key().decode()
        try:
            from dotenv import set_key

            _ENV_PATH.touch(exist_ok=True)
            set_key(str(_ENV_PATH), "QUION_ICP_FERNET_KEY", key_str)
        except Exception as exc:
            _log.warning(
                "[certificados_icp] falha ao persistir QUION_ICP_FERNET_KEY em .env "
                "— chave válida apenas nesta sessão: %s",
                type(exc).__name__,
            )
        settings.icp_fernet_key = key_str
    return Fernet(key_str.encode())


def importar_a1(
    pfx_bytes: bytes,
    senha: bytes,
    alias: str,
    usuario_id: int,
    conn: sqlite3.Connection,
) -> int:
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, pkcs12

    if len(pfx_bytes) > MAX_BYTES_CERTIFICADO:
        raise ValueError(f"Arquivo muito grande. Máximo {MAX_BYTES_CERTIFICADO // (1024 * 1024)} MB.")
    try:
        p12 = pkcs12.load_pkcs12(pfx_bytes, senha)
    except Exception as e:
        raise ValueError("Certificado inválido ou senha incorreta") from e

    cert = p12.cert.certificate

    from cryptography.x509.oid import NameOID

    try:
        titular = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    except IndexError:
        titular = f"Certificado #{cert.serial_number}"

    validade_ate = cert.not_valid_after_utc.date().isoformat()
    # Item 25.7: importar um certificado já vencido revogava o ativo, que ainda podia estar válido.
    if esta_vencido(validade_ate):
        raise ValueError("Certificado vencido. Importe um certificado dentro da validade.")

    der = cert.public_bytes(Encoding.DER)
    thumbprint = hashlib.sha256(der).hexdigest()

    # Re-serializa sem senha — a proteção fica por conta do Fernet
    # p12.cert é PKCS12Certificate; serialize_key_and_certificates exige x509.Certificate
    pfx_sem_senha = pkcs12.serialize_key_and_certificates(
        name=None,
        key=p12.key,
        cert=p12.cert.certificate if p12.cert else None,
        cas=p12.additional_certs or None,
        encryption_algorithm=NoEncryption(),
    )
    pfx_cifrado = _get_fernet().encrypt(pfx_sem_senha)

    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.revogar_todos(usuario_id, conn)
        cert_id = repo.criar(
            {
                "usuario_id": usuario_id,
                "tipo": "a1",
                "alias": alias.strip() or titular,
                "pfx_cifrado": pfx_cifrado,
                "titular": titular,
                "thumbprint": thumbprint,
                "validade_ate": validade_ate,
            },
            conn,
        )
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "certificados_icp",
            cert_id,
            depois=dict(repo.buscar_por_id(cert_id, usuario_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return cert_id


def revogar(cert_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        dono = repo.buscar_usuario_id(cert_id, conn)
        if dono is None:
            raise RegistroNaoEncontradoError(_MSG_CERTIFICADO_NAO_ENCONTRADO)
        # 404 × 403 (especificacao_crud_lista_gerenciavel.md §4.7): o certificado de outro usuário existe.
        if dono != usuario_id:
            raise AcessoNegadoError(_MSG_CERTIFICADO_DE_OUTRO_USUARIO)
        antes = repo.buscar_por_id(cert_id, usuario_id, conn)
        ok = repo.revogar_por_id(cert_id, usuario_id, conn)
        if ok:
            auditoria.registrar(
                conn,
                usuario_id,
                "SOFT_DELETE",
                "certificados_icp",
                cert_id,
                antes=dict(antes) if antes else None,
                depois=dict(repo.buscar_por_id(cert_id, usuario_id, conn)),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if not ok:
        raise RegistroNaoEncontradoError(_MSG_CERTIFICADO_NAO_ENCONTRADO)


def buscar_ativo(usuario_id: int, conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_ativo(usuario_id, conn)
    if not row:
        return None
    d = dict(row)
    hoje = _hoje_utc()
    validade = date.fromisoformat(d["validade_ate"])
    d["dias_restantes"] = (validade - hoje).days
    d["vencido"] = esta_vencido(d["validade_ate"])
    d["alerta_vencimento"] = 0 < d["dias_restantes"] <= 30
    # Heurístico ICP-Brasil: CN termina com :CPF:NÚMERO, :CNPJ:NÚMERO
    # ou diretamente :NÚMERO (11 dígitos = CPF, 14 dígitos = CNPJ),
    # conforme usado por ACs como SyngularID, Certisign, Serpro, etc.
    titular = d.get("titular", "")
    _icp_re = re.compile(r":(CPF:|CNPJ:)?\d{11}(\d{3})?$")
    d["eh_auto_assinado"] = not bool(_icp_re.search(titular))
    return d


# Item 19.185: validade_ate é a data em UTC do fim da validade (importar_a1); o "hoje" da comparação também.
def _hoje_utc() -> date:
    return datetime.now(UTC).date()


def esta_vencido(validade_ate: str) -> bool:
    return date.fromisoformat(validade_ate) <= _hoje_utc()


def ativo_vencido(usuario_id: int, conn: sqlite3.Connection) -> bool:
    row = repo.buscar_ativo(usuario_id, conn)
    return row is not None and esta_vencido(row["validade_ate"])


def carregar_signer_a1(usuario_id: int, conn: sqlite3.Connection):
    """Retorna pyhanko.sign.signers.SimpleSigner pronto para uso."""
    row = repo.buscar_ativo(usuario_id, conn)
    if not row:
        raise ValueError("Nenhum certificado A1 ativo para este usuário")
    if row["tipo"] != "a1":
        raise ValueError("Certificado ativo não é do tipo A1")

    pfx_bytes = _get_fernet().decrypt(bytes(row["pfx_cifrado"]))

    import pyhanko.sign.signers as _signers  # lazy

    return _signers.SimpleSigner.load_pkcs12_data(pfx_bytes, other_certs=(), passphrase=None)
