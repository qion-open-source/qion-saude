import argparse
import datetime

import httpx
import pytest

import scripts.icp_bundle as icp_bundle
from scripts.icp_bundle import cmd_validate


# Os certificados destes testes são raízes geradas na hora, fora da lista de raízes do ITI (item 19.46).
@pytest.fixture(autouse=True)
def _aceita_raizes_de_teste(monkeypatch):
    monkeypatch.setattr(icp_bundle, "_raiz_da_lista", lambda cert: True, raising=False)


# Item 19.131 (T1): a sondagem da TSA em cmd_validate chama httpx.get de verdade; aqui ela só anota a URL.
@pytest.fixture
def sondas_tsa(monkeypatch):
    sondas = []
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: sondas.append(url))
    return sondas


def _ns() -> argparse.Namespace:
    return argparse.Namespace(cmd="validate")


def _make_cert_pem(expired: bool = False) -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AC Validate Teste")])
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


# ── QUION_ICP_FERNET_KEY ──────────────────────────────────────────────────────


def test_fernet_ausente_e_aviso_nao_erro(monkeypatch):
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


def test_fernet_invalida_e_erro(monkeypatch):
    monkeypatch.setenv("QUION_ICP_FERNET_KEY", "chave-invalida-nao-fernet")
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) != 0


def test_fernet_valida_ok(monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.setenv("QUION_ICP_FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


# ── QUION_TSA_URL ─────────────────────────────────────────────────────────────


def test_tsa_ausente_e_aviso_nao_erro(monkeypatch):
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


def test_tsa_malformada_e_erro(monkeypatch):
    monkeypatch.setenv("QUION_TSA_URL", "nao-e-uma-url-valida")
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) != 0


def test_tsa_valida_probe_falha_e_aviso(monkeypatch):
    # porta inativa → ConnectError → aviso, não erro
    monkeypatch.setenv("QUION_TSA_URL", "http://localhost:19999/nao-existe")
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


def test_tsa_http_aceita(monkeypatch, sondas_tsa):
    monkeypatch.setenv("QUION_TSA_URL", "http://timestamp.iti.gov.br/")
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0
    assert sondas_tsa == ["http://timestamp.iti.gov.br/"]


def test_tsa_https_aceita(monkeypatch, sondas_tsa):
    monkeypatch.setenv("QUION_TSA_URL", "https://tsa.example.com/")
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0
    assert sondas_tsa == ["https://tsa.example.com/"]


# ── QUION_ICP_TRUST_BUNDLE_PATH ───────────────────────────────────────────────


def test_bundle_ausente_e_aviso_nao_erro(monkeypatch):
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


def test_bundle_arquivo_nao_encontrado_e_erro(monkeypatch):
    monkeypatch.setenv("QUION_ICP_TRUST_BUNDLE_PATH", "/nao/existe/bundle.pem")
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    assert cmd_validate(_ns()) != 0


def test_bundle_vazio_e_erro(monkeypatch, tmp_path):
    p = tmp_path / "bundle.pem"
    p.write_bytes(b"")
    monkeypatch.setenv("QUION_ICP_TRUST_BUNDLE_PATH", str(p))
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    assert cmd_validate(_ns()) != 0


def test_bundle_com_cert_valido_ok(monkeypatch, tmp_path):
    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem(expired=False))
    monkeypatch.setenv("QUION_ICP_TRUST_BUNDLE_PATH", str(p))
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    assert cmd_validate(_ns()) == 0


def test_bundle_com_cert_expirado_e_aviso_nao_erro(monkeypatch, tmp_path):
    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem(expired=True))
    monkeypatch.setenv("QUION_ICP_TRUST_BUNDLE_PATH", str(p))
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    # cert expirado no bundle → aviso, não erro
    assert cmd_validate(_ns()) == 0


# ── códigos de saída compostos ────────────────────────────────────────────────


def test_todas_variaveis_ausentes_retorna_zero(monkeypatch):
    monkeypatch.delenv("QUION_ICP_FERNET_KEY", raising=False)
    monkeypatch.delenv("QUION_TSA_URL", raising=False)
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) == 0


def test_erro_duro_sobrepoe_avisos(monkeypatch, tmp_path):
    # fernet válida + TSA malformada (erro) + bundle ausente (aviso)
    from cryptography.fernet import Fernet

    monkeypatch.setenv("QUION_ICP_FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("QUION_TSA_URL", "malformada")
    monkeypatch.delenv("QUION_ICP_TRUST_BUNDLE_PATH", raising=False)
    assert cmd_validate(_ns()) != 0
