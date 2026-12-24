import datetime
import hashlib

import pytest

from app.repositories import certificados_icp as repo
from app.services import certificados_icp as svc
from app.utils import agora

# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture()
def fernet_key(monkeypatch):
    from cryptography.fernet import Fernet

    import app.settings as _s

    key = Fernet.generate_key().decode()
    monkeypatch.setattr(_s.settings, "icp_fernet_key", key)
    return key


def _gerar_pfx(senha: bytes = b"senha123", cn: str = "DR TESTE:CPF:00000000000", vencido: bool = False) -> bytes:
    """Gera certificado auto-assinado em formato .pfx para testes."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=30) if vencido else now)
        .not_valid_after(now - datetime.timedelta(days=2) if vencido else now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"test",
        key=key,
        cert=cert,
        cas=None,
        encryption_algorithm=BestAvailableEncryption(senha),
    )


@pytest.fixture()
def pfx_valido():
    return _gerar_pfx(b"senha123", "DR TESTE:CPF:00000000000")


@pytest.fixture()
def seed(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'h')")
    db_conn.commit()
    return db_conn


# ── importar_a1 ───────────────────────────────────────────────────────────────


def test_importar_a1_sucesso(seed, fernet_key, pfx_valido):
    cert_id = svc.importar_a1(pfx_valido, b"senha123", "Meu cert", 1, seed)
    assert isinstance(cert_id, int) and cert_id > 0


# Item 19.179: carregar_signer_a1 usa SimpleSigner.load_pkcs12_data, que só existe a partir do pyhanko 0.32.0.
def test_carregar_signer_a1_assina_com_o_pfx_importado(seed, fernet_key, pfx_valido):
    import asyncio

    from cryptography.hazmat.primitives.serialization import pkcs12

    svc.importar_a1(pfx_valido, b"senha123", "Meu cert", 1, seed)
    signer = svc.carregar_signer_a1(1, seed)

    cert = pkcs12.load_pkcs12(pfx_valido, b"senha123").cert.certificate
    assert signer.signing_cert.serial_number == cert.serial_number
    assinatura = asyncio.run(signer.async_sign_general_data(b"conteudo", "sha256"))
    assert assinatura["content_type"].native == "signed_data"


# Item 25.7: importar um certificado vencido revogava o ativo.
def test_importar_a1_vencido_e_recusado_e_mantem_o_ativo(seed, fernet_key, pfx_valido):
    ativo_id = svc.importar_a1(pfx_valido, b"senha123", "Atual", 1, seed)
    with pytest.raises(ValueError, match="Certificado vencido"):
        svc.importar_a1(_gerar_pfx(vencido=True), b"senha123", "Velho", 1, seed)
    assert repo.buscar_ativo(1, seed)["id"] == ativo_id


def _parar_relogio(monkeypatch, em_utc: datetime.datetime, local: datetime.datetime) -> None:
    class _Relogio(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return em_utc.astimezone(tz) if tz else local

    # raising=False: antes do item 19.185 o módulo não tinha datetime; depois, deixa de ter agora.
    monkeypatch.setattr(svc, "datetime", _Relogio, raising=False)
    monkeypatch.setattr(svc, "agora", lambda: local, raising=False)


@pytest.mark.parametrize(("dias", "vencido"), [(-1, True), (0, True), (1, False)], ids=["ontem", "hoje", "amanha"])
def test_esta_vencido_conta_o_dia_da_validade_como_vencido(monkeypatch, dias, vencido):
    meio_dia = datetime.datetime(2027, 1, 10, 15, 0, tzinfo=datetime.UTC)
    _parar_relogio(monkeypatch, meio_dia, datetime.datetime(2027, 1, 10, 12, 0))
    validade = (datetime.date(2027, 1, 10) + datetime.timedelta(days=dias)).isoformat()
    assert svc.esta_vencido(validade) is vencido


# Item 19.185: a validade gravada é a data em UTC; às 23:30 de Brasília já é o dia seguinte em UTC.
def test_esta_vencido_compara_com_a_data_em_utc(monkeypatch):
    _parar_relogio(
        monkeypatch, datetime.datetime(2027, 1, 10, 2, 30, tzinfo=datetime.UTC), datetime.datetime(2027, 1, 9, 23, 30)
    )
    assert svc.esta_vencido("2027-01-10") is True


def test_ativo_vencido_sem_certificado_e_falso(seed):
    assert svc.ativo_vencido(1, seed) is False


def test_ativo_vencido_com_certificado_vencido_e_verdadeiro(seed):
    ontem = (agora().date() - datetime.timedelta(days=1)).isoformat()
    seed.execute(
        "INSERT INTO certificados_icp (usuario_id, tipo, titular, thumbprint, validade_ate) "
        "VALUES (1, 'a1', 'Prof', 'ab12', ?)",
        (ontem,),
    )
    seed.commit()
    assert svc.ativo_vencido(1, seed) is True


def test_importar_a1_senha_errada_lanca(seed, fernet_key, pfx_valido):
    with pytest.raises(ValueError, match="inválido ou senha incorreta"):
        svc.importar_a1(pfx_valido, b"errada", "X", 1, seed)


def test_importar_a1_bytes_invalidos_lanca(seed, fernet_key):
    with pytest.raises(ValueError, match="inválido ou senha incorreta"):
        svc.importar_a1(b"nao-e-pfx", b"qualquer", "X", 1, seed)


def test_importar_a1_extrai_titular(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    row = repo.buscar_ativo(1, seed)
    assert row["titular"] == "DR TESTE:CPF:00000000000"


def test_importar_a1_extrai_thumbprint(seed, fernet_key, pfx_valido):
    from cryptography.hazmat.primitives.serialization import Encoding
    from cryptography.hazmat.primitives.serialization.pkcs12 import load_pkcs12

    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    row = repo.buscar_ativo(1, seed)
    p12 = load_pkcs12(pfx_valido, b"senha123")
    der = p12.cert.certificate.public_bytes(Encoding.DER)
    assert row["thumbprint"] == hashlib.sha256(der).hexdigest()


def test_importar_a1_alias_padrao_e_titular(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    row = repo.buscar_ativo(1, seed)
    assert row["alias"] == row["titular"]


def test_importar_a1_alias_customizado(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "Cert 2026", 1, seed)
    row = repo.buscar_ativo(1, seed)
    assert row["alias"] == "Cert 2026"


def test_importar_segundo_cert_revoga_primeiro(seed, fernet_key, pfx_valido):
    pfx2 = _gerar_pfx(b"outra", "DR OUTRO:CPF:11111111111")
    svc.importar_a1(pfx_valido, b"senha123", "C1", 1, seed)
    svc.importar_a1(pfx2, b"outra", "C2", 1, seed)
    ativos = seed.execute("SELECT alias FROM certificados_icp WHERE usuario_id = 1 AND ativo = 1").fetchall()
    assert [a[0] for a in ativos] == ["C2"]


# ── buscar_ativo / tem_certificado_ativo ──────────────────────────────────────


def test_buscar_ativo_retorna_none_sem_cert(seed, fernet_key):
    assert svc.buscar_ativo(1, seed) is None


def test_buscar_ativo_retorna_dict_com_metadados(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "C", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d is not None
    assert "dias_restantes" in d
    assert "vencido" in d
    assert "alerta_vencimento" in d
    assert d["dias_restantes"] > 0
    assert d["vencido"] is False


def test_tem_certificado_ativo_verdadeiro(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    assert repo.tem_certificado_ativo(1, seed) is True


def test_tem_certificado_ativo_falso(seed, fernet_key):
    assert repo.tem_certificado_ativo(1, seed) is False


# ── revogar ───────────────────────────────────────────────────────────────────


def test_revogar_remove_cert_ativo(seed, fernet_key, pfx_valido):
    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    row = repo.buscar_ativo(1, seed)
    svc.revogar(row["id"], 1, seed)
    assert repo.buscar_ativo(1, seed) is None


def test_revogar_cert_inexistente_lanca(seed, fernet_key):
    with pytest.raises(ValueError, match="não encontrado"):
        svc.revogar(9999, 1, seed)


# ── pfx armazenado cifrado ───────────────────────────────────────────────────


def test_pfx_armazenado_cifrado(seed, fernet_key, pfx_valido):
    """Os bytes gravados no banco não devem ser idênticos ao .pfx original."""
    svc.importar_a1(pfx_valido, b"senha123", "", 1, seed)
    row = repo.buscar_ativo(1, seed)
    assert bytes(row["pfx_cifrado"]) != pfx_valido


# ── eh_auto_assinado ──────────────────────────────────────────────────────────


def test_buscar_ativo_eh_auto_assinado_verdadeiro_sem_cn_icp(seed, fernet_key):
    """CN sem CPF/CNPJ → eh_auto_assinado = True."""
    pfx = _gerar_pfx(b"x", cn="Certificado Generico")
    svc.importar_a1(pfx, b"x", "", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d["eh_auto_assinado"] is True


def test_buscar_ativo_eh_auto_assinado_falso_cn_cpf_com_prefixo(seed, fernet_key):
    """CN com ':CPF:NÚMERO' (formato com prefixo) → eh_auto_assinado = False."""
    pfx = _gerar_pfx(b"x", cn="JOAO SILVA:CPF:12345678900")
    svc.importar_a1(pfx, b"x", "", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d["eh_auto_assinado"] is False


def test_buscar_ativo_eh_auto_assinado_falso_cn_cnpj_com_prefixo(seed, fernet_key):
    """CN com ':CNPJ:NÚMERO' → eh_auto_assinado = False."""
    pfx = _gerar_pfx(b"x", cn="EMPRESA LTDA:CNPJ:12345678000100")
    svc.importar_a1(pfx, b"x", "", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d["eh_auto_assinado"] is False


def test_buscar_ativo_eh_auto_assinado_falso_cn_cpf_sem_prefixo(seed, fernet_key):
    """CN com ':NÚMERO' (11 dígitos, formato AC SyngularID) → eh_auto_assinado = False."""
    pfx = _gerar_pfx(b"x", cn="PROFISSIONAL FICTICIO:00000000191")
    svc.importar_a1(pfx, b"x", "", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d["eh_auto_assinado"] is False


def test_buscar_ativo_eh_auto_assinado_falso_cn_cnpj_sem_prefixo(seed, fernet_key):
    """CN com ':NÚMERO' (14 dígitos, CNPJ sem prefixo) → eh_auto_assinado = False."""
    pfx = _gerar_pfx(b"x", cn="EMPRESA SA:12345678000100")
    svc.importar_a1(pfx, b"x", "", 1, seed)
    d = svc.buscar_ativo(1, seed)
    assert d["eh_auto_assinado"] is False


# ── trilha de auditoria (SV-02) ───────────────────────────────────────────────


def test_importar_a1_gera_registro_de_auditoria_com_pfx_mascarado(seed, fernet_key, pfx_valido):
    """Regressão do achado SV-02 (auditoria estática 360, 2026-07-22): import/revogação
    de certificado digital não deixava nenhum rastro em log_auditoria."""
    cert_id = svc.importar_a1(pfx_valido, b"senha123", "Meu cert", 1, seed)
    log = seed.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'certificados_icp' AND entidade_id = ? AND acao = 'CREATE'",
        (cert_id,),
    ).fetchone()
    assert log is not None
    import json

    depois = json.loads(log["dados_depois"])
    assert depois["pfx_cifrado"] == "***"


def test_revogar_gera_registro_de_auditoria_soft_delete(seed, fernet_key, pfx_valido):
    """Regressão do achado SV-02."""
    cert_id = svc.importar_a1(pfx_valido, b"senha123", "Meu cert", 1, seed)
    svc.revogar(cert_id, 1, seed)
    log = seed.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'certificados_icp' AND entidade_id = ? AND acao = 'SOFT_DELETE'",
        (cert_id,),
    ).fetchone()
    assert log is not None
