import argparse
import datetime
import hashlib
import logging

import pytest

import scripts.icp_bundle as icp_bundle
from scripts.icp_bundle import ICPBundleError, _verify_zip_hash, cmd_deploy


# Raízes geradas na hora, fora da lista do ITI, e nenhum aviso real pelo heartbeat (item 19.46).
@pytest.fixture(autouse=True)
def _aceita_raizes_de_teste(monkeypatch, tmp_path):
    monkeypatch.setattr(icp_bundle, "_raiz_da_lista", lambda cert: True, raising=False)
    monkeypatch.setenv("QION_HEARTBEAT_ARQUIVO", str(tmp_path / "sem-heartbeat.url"))


def _ns(**kwargs) -> argparse.Namespace:
    defaults = {
        "from_dir": None,
        "from_archive": None,
        "url": None,
        "out": None,
        "skip_hash_check": True,
    }
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _make_cert_pem(cn: str = "AC Deploy Teste", expired: bool = False) -> bytes:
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


# ── deploy básico ─────────────────────────────────────────────────────────────


def test_deploy_from_dir_instala_bundle(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem())

    out = tmp_path / "bundle.pem"
    rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.exists()
    assert b"-----BEGIN CERTIFICATE-----" in out.read_bytes()


def test_deploy_sem_fonte_falha(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)
    monkeypatch.delenv("QUION_ICP_CHAIN_URL", raising=False)

    out = tmp_path / "bundle.pem"
    rc = cmd_deploy(_ns(out=str(out)))
    assert rc != 0


def test_deploy_todos_expirados_falha(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "exp.pem").write_bytes(_make_cert_pem(expired=True))

    out = tmp_path / "bundle.pem"
    rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))
    assert rc != 0


# ── .env update ───────────────────────────────────────────────────────────────


def test_deploy_grava_env_path(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem())

    out = tmp_path / "bundle.pem"
    rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    env_file = tmp_path / ".env"
    assert env_file.exists()
    content = env_file.read_text()
    assert "QUION_ICP_TRUST_BUNDLE_PATH" in content
    assert str(out) in content


def test_deploy_env_idempotente(tmp_path, monkeypatch):
    """Dois deploys com certs diferentes não duplicam a entrada no .env."""
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    out = tmp_path / "bundle.pem"

    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Idem v1"))
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    # cert diferente → freshness falha → segundo deploy executa → set_key chamado novamente
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Idem v2"))
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    env_content = (tmp_path / ".env").read_text()
    assert env_content.count("QUION_ICP_TRUST_BUNDLE_PATH") == 1


# ── freshness ─────────────────────────────────────────────────────────────────


def test_deploy_freshness_skip_se_igual(tmp_path, monkeypatch, caplog):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Freshness"))

    out = tmp_path / "bundle.pem"
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    with caplog.at_level(logging.INFO, logger="icp_bundle"):
        rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert "já atualizado" in caplog.text
    # backup não criado (segunda chamada foi pulada pelo freshness check)
    assert not out.with_suffix(".bak").exists()


def test_deploy_freshness_instala_se_diferente(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    out = tmp_path / "bundle.pem"

    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC v1"))
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))
    v1 = out.read_bytes()

    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC v2"))
    rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert out.read_bytes() != v1


# ── escrita atômica + backup ──────────────────────────────────────────────────


def test_deploy_backup_criado_na_atualizacao(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    out = tmp_path / "bundle.pem"

    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Bak v1"))
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))
    v1_content = out.read_bytes()

    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Bak v2"))
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    bak = out.with_suffix(".bak")
    assert bak.exists()
    assert bak.read_bytes() == v1_content


def test_deploy_sem_tmp_remanescente(tmp_path, monkeypatch):
    import scripts.icp_bundle as _mod

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem())

    out = tmp_path / "bundle.pem"
    rc = cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    assert rc == 0
    assert not out.with_suffix(".tmp").exists()


def test_deploy_bundle_consumivel_por_icp_trust(tmp_path, monkeypatch):
    """Bundle instalado pelo deploy deve ser parseável por carregar_certificados_pem."""
    import scripts.icp_bundle as _mod
    from app.services.icp_trust import carregar_certificados_pem

    monkeypatch.setattr(_mod, "_PROJ_DIR", tmp_path)

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "raiz.pem").write_bytes(_make_cert_pem("AC Compatib Deploy"))

    out = tmp_path / "bundle.pem"
    cmd_deploy(_ns(from_dir=str(cert_dir), out=str(out)))

    result = carregar_certificados_pem(out)
    assert result is not None
    assert len(result) == 1


# ── _verify_zip_hash ──────────────────────────────────────────────────────────


def test_verify_zip_hash_ok(monkeypatch):
    import scripts.icp_bundle as _mod

    zip_data = b"conteudo fake do zip para teste"
    sha512 = hashlib.new("sha512", zip_data).hexdigest()
    zip_url = "https://acraiz.icpbrasil.gov.br/cadeia/ACcompactado.zip"

    class _FakeResp:
        text = f"{sha512}  ACcompactado.zip\n"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(_mod, "_httpx_get_gov", lambda *a, **k: _FakeResp())
    _verify_zip_hash(zip_data, zip_url)  # não deve levantar


def test_verify_zip_hash_falha_hash_incorreto(monkeypatch):
    import scripts.icp_bundle as _mod

    zip_data = b"conteudo fake do zip para teste"
    zip_url = "https://acraiz.icpbrasil.gov.br/cadeia/ACcompactado.zip"

    class _FakeResp:
        text = f"{'a' * 128}  ACcompactado.zip\n"  # hash errado

        def raise_for_status(self):
            pass

    monkeypatch.setattr(_mod, "_httpx_get_gov", lambda *a, **k: _FakeResp())

    with pytest.raises(ICPBundleError, match="Integridade"):
        _verify_zip_hash(zip_data, zip_url)


def test_verify_zip_hash_arquivo_nao_listado_levanta(monkeypatch):
    import scripts.icp_bundle as _mod

    zip_url = "https://acraiz.icpbrasil.gov.br/cadeia/ACcompactado.zip"

    class _FakeResp:
        text = "abc123  outroarquivo.zip\n"  # nome diferente do ZIP

        def raise_for_status(self):
            pass

    monkeypatch.setattr(_mod, "_httpx_get_gov", lambda *a, **k: _FakeResp())

    with pytest.raises(ICPBundleError, match="não encontrado"):
        _verify_zip_hash(b"qualquer", zip_url)


def test_verify_zip_hash_lista_indisponivel_levanta(monkeypatch):
    import scripts.icp_bundle as _mod

    def _falha(*a, **k):
        raise OSError("timeout simulado")

    monkeypatch.setattr(_mod, "_httpx_get_gov", _falha)

    with pytest.raises(ICPBundleError, match="indisponível"):
        _verify_zip_hash(b"qualquer", "https://acraiz.icpbrasil.gov.br/cadeia/ACcompactado.zip")
