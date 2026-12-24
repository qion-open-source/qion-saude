import datetime
import logging


def _make_cert_pem() -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AC Startup Teste")])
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
    return cert.public_bytes(serialization.Encoding.PEM)


# ── nível de assinatura logado ────────────────────────────────────────────────


def test_startup_loga_bb_sem_tsa_sem_bundle(monkeypatch, caplog):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "tsa_url", "")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "")

    from app.main import _verificar_icp_startup

    with caplog.at_level(logging.INFO, logger="app.icp"):
        _verificar_icp_startup()

    assert "B-B" in caplog.text


def test_startup_loga_bt_com_tsa_sem_bundle(monkeypatch, caplog):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "tsa_url", "http://timestamp.iti.gov.br/")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "")

    from app.main import _verificar_icp_startup

    with caplog.at_level(logging.INFO, logger="app.icp"):
        _verificar_icp_startup()

    assert "B-T" in caplog.text


def test_startup_loga_blt_com_tsa_e_bundle_valido(monkeypatch, caplog, tmp_path):
    import app.settings as _s

    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(_make_cert_pem())

    monkeypatch.setattr(_s.settings, "tsa_url", "http://timestamp.iti.gov.br/")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", str(bundle))

    from app.main import _verificar_icp_startup

    with caplog.at_level(logging.INFO, logger="app.icp"):
        _verificar_icp_startup()

    assert "B-LT" in caplog.text


def test_startup_bt_quando_bundle_path_invalido(monkeypatch, caplog):
    """Bundle configurado mas arquivo ausente → sem LTV → B-T (não B-LT)."""
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "tsa_url", "http://timestamp.iti.gov.br/")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "/nao/existe/bundle.pem")

    from app.main import _verificar_icp_startup

    with caplog.at_level(logging.INFO, logger="app.icp"):
        _verificar_icp_startup()

    assert "B-T" in caplog.text
    assert "B-LT" not in caplog.text


# ── nunca lança exceção ───────────────────────────────────────────────────────


def test_startup_nao_lanca_excecao_icp_ausente(monkeypatch):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "tsa_url", "")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "")

    from app.main import _verificar_icp_startup

    _verificar_icp_startup()  # não deve propagar exceção


def test_startup_nao_lanca_excecao_bundle_corrompido(monkeypatch, tmp_path):
    import app.settings as _s

    bundle = tmp_path / "corrompido.pem"
    bundle.write_bytes(b"dados invalidos")

    monkeypatch.setattr(_s.settings, "tsa_url", "http://timestamp.iti.gov.br/")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", str(bundle))

    from app.main import _verificar_icp_startup

    _verificar_icp_startup()  # não deve propagar exceção


def test_startup_nao_lanca_excecao_mesmo_com_falha_interna(monkeypatch):
    """Força falha interna via monkeypatch para garantir que o try/except funciona."""
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "tsa_url", "http://timestamp.iti.gov.br/")
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "")

    import app.services.icp_trust as _trust

    monkeypatch.setattr(
        _trust,
        "carregar_certificados_pem",
        lambda _: (_ for _ in ()).throw(RuntimeError("erro simulado")),
    )

    from app.main import _verificar_icp_startup

    _verificar_icp_startup()  # não deve propagar exceção
