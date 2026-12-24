import datetime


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


# ── arquivo não encontrado ─────────────────────────────────────────────────────


def test_arquivo_inexistente_retorna_none(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    result = carregar_certificados_pem(tmp_path / "nao_existe.pem")
    assert result is None


# ── arquivo vazio / sem blocos PEM ────────────────────────────────────────────


def test_pem_vazio_retorna_none(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "vazio.pem"
    p.write_bytes(b"")
    assert carregar_certificados_pem(p) is None


def test_pem_sem_blocos_retorna_none(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "texto.pem"
    p.write_bytes(b"apenas texto sem blocos de certificado")
    assert carregar_certificados_pem(p) is None


# ── bloco PEM inválido ────────────────────────────────────────────────────────


def test_bloco_pem_invalido_retorna_none(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "invalido.pem"
    p.write_bytes(b"-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n")
    assert carregar_certificados_pem(p) is None


# ── certificado único válido ──────────────────────────────────────────────────


def test_pem_unico_retorna_lista_com_um_der(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem())
    result = carregar_certificados_pem(p)
    assert result is not None
    assert len(result) == 1
    assert isinstance(result[0], bytes)


def test_resultado_e_der_valido(tmp_path):
    from cryptography import x509

    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem("AC Raiz"))
    result = carregar_certificados_pem(p)
    assert result is not None
    cert = x509.load_der_x509_certificate(result[0])
    assert cert is not None


# ── PEM concatenado ───────────────────────────────────────────────────────────


def test_pem_concatenado_retorna_dois(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem("AC A") + b"\n" + _make_cert_pem("AC B"))
    result = carregar_certificados_pem(p)
    assert result is not None
    assert len(result) == 2


# ── accept path como str ──────────────────────────────────────────────────────


def test_aceita_path_como_str(tmp_path):
    from app.services.icp_trust import carregar_certificados_pem

    p = tmp_path / "bundle.pem"
    p.write_bytes(_make_cert_pem())
    result = carregar_certificados_pem(str(p))
    assert result is not None
    assert len(result) == 1
