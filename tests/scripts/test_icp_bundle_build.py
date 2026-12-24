import argparse
import datetime
import zipfile

import pytest

import scripts.icp_bundle as icp_bundle
from scripts.icp_bundle import cmd_build


# Os certificados destes testes são raízes geradas na hora, fora da lista de raízes do ITI (item 19.46).
@pytest.fixture(autouse=True)
def _aceita_raizes_de_teste(monkeypatch):
    monkeypatch.setattr(icp_bundle, "_raiz_da_lista", lambda cert: True, raising=False)


def _ns(**kwargs) -> argparse.Namespace:
    defaults = {"from_dir": None, "from_archive": None, "url": None, "out": None}
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _make_cert_pem(cn: str = "AC Teste", expired: bool = False) -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now().replace(tzinfo=None)
    delta = datetime.timedelta(days=-1 if expired else 3650)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + delta)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


def _make_cert_der(cn: str = "AC Raiz DER") -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now().replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.DER)


# ── build --from-dir ──────────────────────────────────────────────────────────


def test_build_from_dir_pem_cria_bundle(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem())

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.exists()
    assert b"-----BEGIN CERTIFICATE-----" in out.read_bytes()


def test_build_from_dir_der_cria_bundle(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.crt").write_bytes(_make_cert_der())

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert b"-----BEGIN CERTIFICATE-----" in out.read_bytes()


def test_build_from_dir_misto_inclui_ambos(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "a.pem").write_bytes(_make_cert_pem("AC A"))
    (cert_dir / "b.cer").write_bytes(_make_cert_der("AC B"))

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.read_bytes().count(b"-----BEGIN CERTIFICATE-----") == 2


def test_build_from_dir_dedup_nao_duplica(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    pem = _make_cert_pem("AC Unica")
    (cert_dir / "a.pem").write_bytes(pem)
    (cert_dir / "b.pem").write_bytes(pem)

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.read_bytes().count(b"-----BEGIN CERTIFICATE-----") == 1


def test_build_from_dir_descarta_expirado(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "valido.pem").write_bytes(_make_cert_pem("AC Valida"))
    (cert_dir / "expirado.pem").write_bytes(_make_cert_pem("AC Expirada", expired=True))

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.read_bytes().count(b"-----BEGIN CERTIFICATE-----") == 1


def test_build_from_dir_todos_expirados_falha(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "expirado.pem").write_bytes(_make_cert_pem(expired=True))

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc != 0


def test_build_from_dir_idempotente(tmp_path):
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Raiz Idempotente"))

    out = tmp_path / "bundle.pem"
    cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))
    first = out.read_bytes()

    cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))
    second = out.read_bytes()

    assert first == second


def test_build_from_dir_nao_encontrado_falha(tmp_path):
    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_dir=str(tmp_path / "nao_existe"), out=str(out)))
    assert rc != 0


# ── build --from-archive ──────────────────────────────────────────────────────


def test_build_from_archive_zip_pem(tmp_path):
    pem = _make_cert_pem("AC ZIP PEM")
    zip_path = tmp_path / "cadeia.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("certs/raiz.pem", pem)

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_archive=str(zip_path), out=str(out)))

    assert rc == 0
    assert b"-----BEGIN CERTIFICATE-----" in out.read_bytes()


def test_build_from_archive_zip_der(tmp_path):
    der = _make_cert_der("AC ZIP DER")
    zip_path = tmp_path / "cadeia.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("certs/raiz.crt", der)

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_archive=str(zip_path), out=str(out)))

    assert rc == 0
    assert b"-----BEGIN CERTIFICATE-----" in out.read_bytes()


def test_build_from_archive_nao_encontrado_falha(tmp_path):
    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_archive=str(tmp_path / "nao_existe.zip"), out=str(out)))
    assert rc != 0


def test_build_from_archive_dedup(tmp_path):
    pem = _make_cert_pem("AC ZIP Dedup")
    zip_path = tmp_path / "cadeia.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("a.pem", pem)
        zf.writestr("b.pem", pem)

    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(from_archive=str(zip_path), out=str(out)))

    assert rc == 0
    assert out.read_bytes().count(b"-----BEGIN CERTIFICATE-----") == 1


# ── sem fonte ─────────────────────────────────────────────────────────────────


def test_build_sem_fonte_sem_env_falha(tmp_path, monkeypatch):
    monkeypatch.delenv("QUION_ICP_CHAIN_URL", raising=False)
    out = tmp_path / "bundle.pem"
    rc = cmd_build(_ns(out=str(out)))
    assert rc != 0


def test_build_bundle_consumivel_por_icp_trust(tmp_path):
    """Bundle gerado deve ser parseável por carregar_certificados_pem."""
    from app.services.icp_trust import carregar_certificados_pem

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Compatibilidade"))

    out = tmp_path / "bundle.pem"
    cmd_build(_ns(from_dir=str(cert_dir), out=str(out)))

    result = carregar_certificados_pem(out)
    assert result is not None
    assert len(result) == 1
