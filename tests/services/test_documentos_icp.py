import datetime
import hashlib
import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.services import documentos_icp as svc
from app.utils import agora
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura

# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture()
def seed(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'h')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'c@c.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.execute(
        """INSERT INTO documentos
               (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status, hash_assinatura, numero_documento)
           VALUES (1, 2, 'Declaração', 'paciente', '<p>x</p>', 'finalizado', 'abc123', 'DOC-001')"""
    )
    db_conn.commit()
    return db_conn


_FAKE_PDF_BYTES = b"%PDF-1.4 fake"


@pytest.fixture()
def mock_gerar_pdf():
    with patch(
        "app.services.documentos_icp.svc_pdf.gerar_pdf_para_assinatura_icp",
        return_value=_FAKE_PDF_BYTES,
    ) as mock:
        yield mock


@pytest.fixture()
def mock_signer():
    fake_a1_row = {
        "tipo": "a1",
        "id": 1,
        "validade_ate": (datetime.date.today() + datetime.timedelta(days=365)).isoformat(),
    }
    with (
        patch("app.repositories.certificados_icp.buscar_ativo", return_value=fake_a1_row),
        patch("app.services.documentos_icp.svc_cert.carregar_signer_a1", return_value=MagicMock()),
    ):
        yield


SIGNED_BYTES = b"%PDF-1.4 signed"


@pytest.fixture()
def mock_pades(mock_signer, mock_gerar_pdf):
    with patch(
        "app.services.documentos_icp._assinar_pades",
        return_value=(SIGNED_BYTES, "PAdES B-B"),
    ):
        yield


@pytest.fixture()
def icp_root(tmp_path, monkeypatch):
    """Redireciona pasta_quion() do módulo para tmp_path — nova convenção de caminho
    (escrita/leitura relativas a pasta_quion(), sem prefixo 'data/')."""
    monkeypatch.setattr(svc, "pasta_quion", lambda: tmp_path)
    return tmp_path


# ── assinar_icp ───────────────────────────────────────────────────────────────


async def test_assinar_icp_cria_arquivo(seed, mock_pades, icp_root):
    caminho = await svc.assinar_icp(1, 1, seed)
    assert caminho.exists()
    assert caminho.read_bytes() == SIGNED_BYTES


async def test_assinar_icp_registra_em_documentos_arquivos(seed, mock_pades, icp_root):
    await svc.assinar_icp(1, 1, seed)
    row = seed.execute("SELECT tipo FROM documentos_arquivos WHERE documento_id = 1").fetchone()
    assert row is not None
    assert row["tipo"] == "assinado_icp"


async def test_assinar_icp_grava_caminho_relativo_a_pasta_quion_sem_prefixo_data(seed, mock_pades, icp_root):
    """Nova convenção: caminho salvo é relativo a pasta_quion() — começa em
    'documentos/<pessoa_id>/', sem o antigo prefixo 'data/'."""
    caminho = await svc.assinar_icp(1, 1, seed)
    row = seed.execute("SELECT caminho FROM documentos_arquivos WHERE documento_id = 1").fetchone()
    assert row["caminho"] == "documentos/2/doc_1_DOC-001_icp.pdf"
    assert not row["caminho"].startswith("data/")
    assert caminho == icp_root / "documentos" / "2" / "doc_1_DOC-001_icp.pdf"


async def test_assinar_icp_hash_correto(seed, mock_pades, icp_root):
    await svc.assinar_icp(1, 1, seed)
    row = seed.execute("SELECT hash FROM documentos_arquivos WHERE documento_id = 1").fetchone()
    assert row["hash"] == hashlib.sha256(SIGNED_BYTES).hexdigest()


async def test_assinar_icp_idempotente_nao_duplica_registro(seed, mock_pades, icp_root):
    c1 = await svc.assinar_icp(1, 1, seed)
    c2 = await svc.assinar_icp(1, 1, seed)
    assert c1 == c2
    total = seed.execute(
        "SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = 1 AND tipo = 'assinado_icp'"
    ).fetchone()[0]
    assert total == 1


async def test_assinar_icp_requer_status_finalizado(seed, mock_pades):
    seed.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (1, 2, 'R', 'paciente', '<p/>', 'rascunho')"
    )
    seed.commit()
    doc_id = seed.execute("SELECT last_insert_rowid()").fetchone()[0]
    with pytest.raises(ValueError, match="Apenas documentos finalizados"):
        await svc.assinar_icp(doc_id, 1, seed)


async def test_assinar_icp_documento_inexistente_lanca(seed, mock_pades):
    with pytest.raises(ValueError, match="não encontrado"):
        await svc.assinar_icp(9999, 1, seed)


async def test_assinar_icp_acesso_negado_por_usuario(seed, mock_pades):
    with pytest.raises(ValueError, match="Acesso negado"):
        await svc.assinar_icp(1, 99, seed)


# ── obter_caminho_icp ─────────────────────────────────────────────────────────


def test_obter_caminho_icp_retorna_none_sem_registro(seed):
    assert svc.obter_caminho_icp(1, seed) is None


def test_obter_caminho_icp_retorna_none_arquivo_ausente(seed):
    seed.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
        "VALUES (1, 'assinado_icp', 'nao_existe/x.pdf', 'abc')"
    )
    seed.commit()
    assert svc.obter_caminho_icp(1, seed) is None


def test_obter_caminho_icp_retorna_path_quando_arquivo_existe(seed, icp_root):
    arquivo = icp_root / "documentos" / "2" / "x.pdf"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_bytes(b"pdf")
    caminho_rel = str(arquivo.relative_to(icp_root)).replace("\\", "/")
    seed.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) VALUES (1, 'assinado_icp', ?, 'abc')",
        (caminho_rel,),
    )
    seed.commit()
    result = svc.obter_caminho_icp(1, seed)
    assert result == arquivo


# ── _carregar_trust_bundle ────────────────────────────────────────────────────


def test_carregar_trust_bundle_retorna_none_sem_config(monkeypatch):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "")
    import app.services.documentos_icp as _mod

    assert _mod._carregar_trust_bundle() is None


def test_carregar_trust_bundle_retorna_none_arquivo_inexistente(monkeypatch):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", "/nao/existe/bundle.pem")
    import app.services.documentos_icp as _mod

    assert _mod._carregar_trust_bundle() is None


def test_carregar_trust_bundle_carrega_pem(monkeypatch, tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    import app.settings as _s

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AC Raiz Teste")])
    now = datetime.datetime.now().replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .sign(key, hashes.SHA256())
    )
    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    monkeypatch.setattr(_s.settings, "icp_trust_bundle_path", str(bundle))

    import app.services.documentos_icp as _mod

    result = _mod._carregar_trust_bundle()
    assert result is not None
    assert len(result) == 1
    assert isinstance(result[0], bytes)


# ── ler_info_assinatura_icp ───────────────────────────────────────────────────


def _make_mock_sig(titular: str | None = "DR TESTE:CPF:12345678900") -> MagicMock:
    """Cria um EmbeddedPdfSignature mock com signer_cert do tipo real devolvido pelo
    pyHanko (asn1crypto.x509.Certificate, não cryptography.x509.Certificate) — a
    árvore é montada com cryptography (API ergonômica) e recarregada via
    asn1crypto.x509.Certificate.load() a partir do DER, para expor exatamente a
    mesma forma que pyhanko/sign/validation/pdf_embedded.py retorna em produção.
    titular=None gera um certificado sem CommonName no subject (fallback)."""
    from asn1crypto import x509 as asn1_x509
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    if titular is not None:
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, titular)])
    else:
        subject = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Empresa Sem CN")])
    now = datetime.datetime.now().replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    cert_der = cert.public_bytes(serialization.Encoding.DER)

    mock_sig = MagicMock()
    mock_sig.signer_cert = asn1_x509.Certificate.load(cert_der)
    mock_sig.self_reported_timestamp = datetime.datetime(2026, 6, 21, 14, 30, 0)
    mock_sig.field_name = "Signature"
    return mock_sig


def _mock_pdf_reader(sigs):
    mock_instance = MagicMock()
    mock_instance.embedded_regular_signatures = sigs
    return MagicMock(return_value=mock_instance)


def test_ler_info_retorna_none_arquivo_inexistente():
    result = svc.ler_info_assinatura_icp(Path("/nao/existe.pdf"))
    assert result is None


def test_ler_info_retorna_none_sem_assinaturas(tmp_path):
    pdf = tmp_path / "vazio.pdf"
    pdf.write_bytes(b"%PDF fake")
    mock_cls = _mock_pdf_reader([])
    mock_module = MagicMock()
    mock_module.PdfFileReader = mock_cls
    with patch.dict(sys.modules, {"pyhanko.pdf_utils.reader": mock_module}):
        result = svc.ler_info_assinatura_icp(pdf)
    assert result is None


def test_ler_info_extrai_titular(tmp_path):
    pdf = tmp_path / "signed.pdf"
    pdf.write_bytes(b"%PDF fake")
    mock_cls = _mock_pdf_reader([_make_mock_sig("DR TESTE:CPF:12345678900")])
    mock_module = MagicMock()
    mock_module.PdfFileReader = mock_cls
    with patch.dict(sys.modules, {"pyhanko.pdf_utils.reader": mock_module}):
        result = svc.ler_info_assinatura_icp(pdf)
    assert result is not None
    assert result["titular"] == "DR TESTE:CPF:12345678900"


def test_ler_info_extrai_assinado_em(tmp_path):
    pdf = tmp_path / "signed.pdf"
    pdf.write_bytes(b"%PDF fake")
    mock_cls = _mock_pdf_reader([_make_mock_sig()])
    mock_module = MagicMock()
    mock_module.PdfFileReader = mock_cls
    with patch.dict(sys.modules, {"pyhanko.pdf_utils.reader": mock_module}):
        result = svc.ler_info_assinatura_icp(pdf)
    assert result["assinado_em"] is not None
    assert "2026-06-21" in result["assinado_em"]


def test_ler_info_titular_ausente_cai_em_fallback_sem_lancar(tmp_path):
    """Certificado sem CommonName no subject: titular cai no fallback (human_friendly
    ou "Desconhecido"), sem lançar exceção — regressão do bug C1."""
    pdf = tmp_path / "signed.pdf"
    pdf.write_bytes(b"%PDF fake")
    mock_cls = _mock_pdf_reader([_make_mock_sig(titular=None)])
    mock_module = MagicMock()
    mock_module.PdfFileReader = mock_cls
    with patch.dict(sys.modules, {"pyhanko.pdf_utils.reader": mock_module}):
        result = svc.ler_info_assinatura_icp(pdf)
    assert result is not None
    assert result["titular"]


def test_ler_info_retorna_none_sem_timestamp(tmp_path):
    pdf = tmp_path / "signed.pdf"
    pdf.write_bytes(b"%PDF fake")
    sig = _make_mock_sig()
    sig.self_reported_timestamp = None
    mock_cls = _mock_pdf_reader([sig])
    mock_module = MagicMock()
    mock_module.PdfFileReader = mock_cls
    with patch.dict(sys.modules, {"pyhanko.pdf_utils.reader": mock_module}):
        result = svc.ler_info_assinatura_icp(pdf)
    assert result["assinado_em"] is None


# ── _sign_base / embed_validation_info (regressão do bug reportado) ──────────


async def test_sign_base_embed_validation_info_sempre_false(monkeypatch):
    """Reproduz o cenário do bug: TSA configurada, sem bundle de confiança.

    embed_validation_info deve ser sempre False (independente de with_tsa),
    já que a incorporação de validação/revogação (LTV) é feita separadamente
    por _adicionar_ltv. Sem isso, PdfSignatureMetadata exige validation_context
    e o pyHanko levanta SigningError (subclasse de ValueError) — capturado
    pelo router e devolvido como 422, mesmo em uso normal com TSA padrão.
    """
    captured_meta = []

    class _FakeTimestamper:
        def __init__(self, url):
            self.url = url

    class _FakePdfSigner:
        def __init__(self, signature_meta, signer, timestamper):
            captured_meta.append(signature_meta)

        async def async_sign_pdf(self, writer):
            import io

            return io.BytesIO(SIGNED_BYTES)

    fake_signers_module = MagicMock()
    fake_signers_module.PdfSigner = _FakePdfSigner
    fake_signers_module.PdfSignatureMetadata = __import__(
        "pyhanko.sign.signers", fromlist=["PdfSignatureMetadata"]
    ).PdfSignatureMetadata

    fake_timestamps_module = MagicMock()
    fake_timestamps_module.HTTPTimeStamper = _FakeTimestamper
    from pyhanko.sign.timestamps import TimestampRequestError

    fake_timestamps_module.TimestampRequestError = TimestampRequestError

    fake_writer_module = MagicMock()
    fake_writer_module.IncrementalPdfFileWriter = lambda *a, **kw: MagicMock()

    with (
        patch.dict(
            sys.modules,
            {
                "pyhanko.sign.signers": fake_signers_module,
                "pyhanko.sign.timestamps": fake_timestamps_module,
                "pyhanko.pdf_utils.incremental_writer": fake_writer_module,
            },
        ),
        patch("app.services.documentos_icp._carregar_trust_bundle", return_value=None),
    ):
        signed, nivel = await svc._assinar_pades(
            b"%PDF-1.4 fake", signer=MagicMock(), tsa_url="http://timestamp.iti.gov.br/"
        )

    assert signed == SIGNED_BYTES
    assert nivel == "PAdES B-T"
    assert len(captured_meta) == 1
    assert captured_meta[0].embed_validation_info is False


# ── assinar_icp com certificado A3 legado ─────────────────────────────────────


@pytest.fixture()
def seed_a3(db_conn):
    """Seed com certificado tipo A3 ativo."""
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'h')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'c@c.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.execute(
        """INSERT INTO documentos
               (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status, hash_assinatura, numero_documento)
           VALUES (1, 2, 'Declaração', 'paciente', '<p>x</p>', 'finalizado', 'abc123', 'DOC-A3')"""
    )
    db_conn.execute(
        """INSERT INTO certificados_icp
               (usuario_id, tipo, alias, pkcs11_lib, slot_index, pkcs11_cert_label, titular, thumbprint, validade_ate)
           VALUES (1, 'a3', 'Token', '/fake/lib.dll', 0, 'certlabel', 'TITULAR:CPF:00000000000',
                   'aabbcc', date('now', '+365 days'))"""
    )
    db_conn.commit()
    return db_conn


async def test_assinar_icp_cert_a3_legado_rejeitado(seed_a3):
    with patch(
        "app.services.documentos_icp.svc_pdf.gerar_pdf_para_assinatura_icp",
        return_value=_FAKE_PDF_BYTES,
    ):
        with pytest.raises(ValueError, match="não é do tipo A1"):
            await svc.assinar_icp(1, 1, seed_a3)


# ── independência entre impressão e assinatura ICP ────────────────────────────


async def test_assinar_icp_usa_gerar_pdf_para_assinatura_icp_no_svc_pdf(seed, mock_pades, icp_root):
    with patch("app.services.documentos_icp.svc_pdf.gerar_pdf") as mock_gerar_pdf_impressao:
        await svc.assinar_icp(1, 1, seed)
    mock_gerar_pdf_impressao.assert_not_called()


async def test_assinar_icp_nao_altera_registro_de_impressao_preexistente(seed, mock_pades, icp_root):
    seed.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
        "VALUES (1, 'impressao', 'documentos/2/doc_1.pdf', 'hashimpressao')"
    )
    seed.commit()
    antes = dict(
        seed.execute(
            "SELECT id, caminho, hash FROM documentos_arquivos WHERE documento_id = 1 AND tipo = 'impressao'"
        ).fetchone()
    )

    await svc.assinar_icp(1, 1, seed)

    depois = dict(
        seed.execute(
            "SELECT id, caminho, hash FROM documentos_arquivos WHERE documento_id = 1 AND tipo = 'impressao'"
        ).fetchone()
    )
    assert depois == antes


async def test_assinar_icp_confere_de_novo_dentro_da_transacao(seed, mock_pades, icp_root, monkeypatch):
    sql = "UPDATE documentos SET status = 'rascunho' WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo_doc, "buscar_por_id", seed, sql, ())
    with pytest.raises(ValueError, match="Apenas documentos finalizados podem receber assinatura digital ICP-Brasil"):
        await svc.assinar_icp(1, 1, seed)
    assert seed.execute("SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = 1").fetchone()[0] == 0
    assert seed.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"] == "rascunho"


# ── item 1.29: o arquivo assinado só vai para o caminho final depois da conferência ──


async def test_assinar_icp_recusado_nao_deixa_arquivo_no_disco(seed, mock_pades, icp_root, monkeypatch):
    sql = "UPDATE documentos SET status = 'rascunho' WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo_arq, "buscar_vigente_icp", seed, sql, ())

    with pytest.raises(ValueError, match="Apenas documentos finalizados podem receber assinatura digital ICP-Brasil"):
        await svc.assinar_icp(1, 1, seed)

    assert list((icp_root / "documentos").rglob("*")) == [icp_root / "documentos" / "2"]


async def test_assinar_icp_recusado_nao_sobrescreve_assinatura_de_outro_pedido(seed, mock_pades, icp_root, monkeypatch):
    outro_pdf = b"%PDF-1.4 assinado pelo outro pedido"
    pasta = icp_root / "documentos" / "2"
    pasta.mkdir(parents=True)
    (pasta / "doc_1_DOC-001_icp.pdf").write_bytes(outro_pdf)
    original = svc.repo_arq.buscar_vigente_icp

    def outro_pedido_assina(*args, **kwargs):
        resultado = original(*args, **kwargs)
        if seed.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"] == "finalizado":
            seed.execute(
                "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
                "VALUES (1, 'assinado_icp', 'documentos/2/doc_1_DOC-001_icp.pdf', ?)",
                (hashlib.sha256(outro_pdf).hexdigest(),),
            )
            seed.execute("UPDATE documentos SET status = 'assinado' WHERE id = 1")
            seed.commit()
        return resultado

    monkeypatch.setattr(svc.repo_arq, "buscar_vigente_icp", outro_pedido_assina)

    with pytest.raises(ValueError, match="Apenas documentos finalizados podem receber assinatura digital ICP-Brasil"):
        await svc.assinar_icp(1, 1, seed)

    assert (pasta / "doc_1_DOC-001_icp.pdf").read_bytes() == outro_pdf
    assert [c.name for c in pasta.iterdir()] == ["doc_1_DOC-001_icp.pdf"]


# ── item 1.31: conteúdo e certificado lidos antes da assinatura, conferidos dentro da transação ──


@pytest.fixture()
def seed_com_certificado(seed):
    seed.execute(
        """INSERT INTO certificados_icp (usuario_id, tipo, pfx_cifrado, titular, thumbprint, validade_ate)
           VALUES (1, 'a1', x'00', 'TITULAR:CPF:00000000000', 'cert1', date('now', '+365 days'))"""
    )
    seed.commit()
    return seed


def _outro_pedido_durante_a_assinatura(monkeypatch, conn, comandos):
    async def assinar(pdf_bytes, signer, tsa_url):
        for sql in comandos:
            conn.execute(sql)
        conn.commit()
        return SIGNED_BYTES, "PAdES B-B"

    monkeypatch.setattr(svc, "_assinar_pades", assinar)


@pytest.mark.parametrize(
    "comandos",
    [
        ["UPDATE certificados_icp SET ativo = 0 WHERE id = 1"],
        [
            "UPDATE certificados_icp SET ativo = 0 WHERE id = 1",
            "INSERT INTO certificados_icp (usuario_id, tipo, pfx_cifrado, titular, thumbprint, validade_ate) "
            "VALUES (1, 'a1', x'00', 'TITULAR:CPF:00000000000', 'cert2', date('now', '+365 days'))",
        ],
        ["UPDATE documentos SET conteudo = '<p>outro texto</p>', atualizado_em = '2099-01-01 00:00:00' WHERE id = 1"],
        ["UPDATE documentos SET titulo = 'Outro título' WHERE id = 1"],
    ],
    ids=["certificado_revogado", "certificado_trocado", "conteudo_mudou", "titulo_mudou"],
)
async def test_assinar_icp_confere_conteudo_e_certificado_dentro_da_transacao(
    seed_com_certificado, mock_gerar_pdf, icp_root, monkeypatch, comandos
):
    monkeypatch.setattr(svc.svc_cert, "carregar_signer_a1", lambda usuario_id, conn: MagicMock())
    _outro_pedido_durante_a_assinatura(monkeypatch, seed_com_certificado, comandos)

    with pytest.raises(ValueError, match="O documento ou o certificado mudou enquanto a assinatura era feita."):
        await svc.assinar_icp(1, 1, seed_com_certificado)

    conn = seed_com_certificado
    assert conn.execute("SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = 1").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"] == "finalizado"
    assert list((icp_root / "documentos").rglob("*")) == [icp_root / "documentos" / "2"]


async def test_assinar_icp_com_certificado_real_sem_mudanca_assina(
    seed_com_certificado, mock_gerar_pdf, icp_root, monkeypatch
):
    monkeypatch.setattr(svc.svc_cert, "carregar_signer_a1", lambda usuario_id, conn: MagicMock())
    _outro_pedido_durante_a_assinatura(monkeypatch, seed_com_certificado, [])

    caminho = await svc.assinar_icp(1, 1, seed_com_certificado)

    assert caminho.read_bytes() == SIGNED_BYTES
    status = seed_com_certificado.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"]
    assert status == "assinado"


# ── item 25.7: certificado vencido não assina ──


def _certificado_com_validade(conn, dias: int) -> None:
    validade = (agora().date() + datetime.timedelta(days=dias)).isoformat()
    conn.execute(
        "INSERT INTO certificados_icp (usuario_id, tipo, pfx_cifrado, titular, thumbprint, validade_ate) "
        "VALUES (1, 'a1', x'00', 'TITULAR:CPF:00000000000', 'cert-validade', ?)",
        (validade,),
    )
    conn.commit()


@pytest.mark.parametrize("dias", [-1, 0], ids=["venceu_ontem", "vence_hoje"])
async def test_assinar_icp_com_certificado_vencido_e_recusado_antes_do_pdf(
    seed, mock_gerar_pdf, icp_root, monkeypatch, dias
):
    _certificado_com_validade(seed, dias)
    monkeypatch.setattr(svc.svc_cert, "carregar_signer_a1", lambda usuario_id, conn: MagicMock())
    _outro_pedido_durante_a_assinatura(monkeypatch, seed, [])

    with pytest.raises(ValueError, match="Certificado digital vencido"):
        await svc.assinar_icp(1, 1, seed)

    mock_gerar_pdf.assert_not_called()
    assert seed.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"] == "finalizado"
    assert seed.execute("SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = 1").fetchone()[0] == 0


async def test_assinar_icp_com_certificado_que_vence_amanha_assina(seed, mock_gerar_pdf, icp_root, monkeypatch):
    _certificado_com_validade(seed, 1)
    monkeypatch.setattr(svc.svc_cert, "carregar_signer_a1", lambda usuario_id, conn: MagicMock())
    _outro_pedido_durante_a_assinatura(monkeypatch, seed, [])

    await svc.assinar_icp(1, 1, seed)

    assert seed.execute("SELECT status FROM documentos WHERE id = 1").fetchone()["status"] == "assinado"


# ── item 1.35: número e código do documento conferidos dentro da transação ──


async def test_assinar_icp_recusa_documento_refinalizado_no_mesmo_segundo(
    seed_com_certificado, mock_gerar_pdf, icp_root, monkeypatch
):
    monkeypatch.setattr(svc.svc_cert, "carregar_signer_a1", lambda usuario_id, conn: MagicMock())
    comandos = ["UPDATE documentos SET numero_documento = 'DOC-999', codigo_verificacao_qr = 'ZZZZ9999' WHERE id = 1"]
    _outro_pedido_durante_a_assinatura(monkeypatch, seed_com_certificado, comandos)

    with pytest.raises(ValueError, match="O documento ou o certificado mudou enquanto a assinatura era feita."):
        await svc.assinar_icp(1, 1, seed_com_certificado)

    conn = seed_com_certificado
    assert conn.execute("SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = 1").fetchone()[0] == 0
    assert list((icp_root / "documentos").rglob("*")) == [icp_root / "documentos" / "2"]


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


async def test_assinar_icp_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(seed, mock_pades, icp_root):
    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        await svc.assinar_icp(1, 1, banco_ocupado_na_gravacao(seed))

    assert list((icp_root / "documentos").rglob("*")) == [icp_root / "documentos" / "2"]


# ── Item 25.5: a busca do LTV só para cadeia que termina nas raízes ICP-Brasil ──


def _certificado(nome, chave, emissor_nome, chave_emissor, ca):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID

    agora = datetime.datetime.now(datetime.UTC)
    construtor = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nome)]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, emissor_nome)]))
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1))
        .not_valid_after(agora + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    return construtor.sign(chave_emissor, hashes.SHA256())


def _cadeia():
    from cryptography.hazmat.primitives.asymmetric import ec

    chaves = {n: ec.generate_private_key(ec.SECP256R1()) for n in ("raiz", "ac", "folha", "outra", "folha2")}
    raiz = _certificado("Raiz", chaves["raiz"], "Raiz", chaves["raiz"], True)
    ac = _certificado("AC", chaves["ac"], "Raiz", chaves["raiz"], True)
    folha = _certificado("Titular", chaves["folha"], "AC", chaves["ac"], False)
    outra = _certificado("Raiz", chaves["outra"], "Raiz", chaves["outra"], True)
    folha_outra = _certificado("Titular", chaves["folha2"], "Raiz", chaves["outra"], False)
    return chaves, raiz, ac, folha, outra, folha_outra


def _signer(cert, chave, outros):
    from asn1crypto import keys
    from asn1crypto import x509 as asn1_x509
    from cryptography.hazmat.primitives import serialization
    from pyhanko.sign.signers import SimpleSigner
    from pyhanko_certvalidator.registry import SimpleCertificateStore

    def _asn1(c):
        return asn1_x509.Certificate.load(c.public_bytes(serialization.Encoding.DER))

    der_chave = chave.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return SimpleSigner(
        signing_cert=_asn1(cert),
        signing_key=keys.PrivateKeyInfo.load(der_chave),
        cert_registry=SimpleCertificateStore.from_certs([_asn1(c) for c in [cert, *outros]]),
    )


def _der(cert):
    from cryptography.hazmat.primitives import serialization

    return cert.public_bytes(serialization.Encoding.DER)


def test_cadeia_que_termina_nas_raizes_encadeia():
    chaves, raiz, ac, folha, _outra, _folha_outra = _cadeia()
    assert svc._encadeia_nas_raizes(_signer(folha, chaves["folha"], [ac]), [_der(raiz)]) is True


def test_emissor_fora_das_raizes_nao_encadeia_mesmo_com_o_mesmo_nome():
    chaves, raiz, _ac, _folha, outra, folha_outra = _cadeia()
    assert svc._encadeia_nas_raizes(_signer(folha_outra, chaves["folha2"], [outra]), [_der(raiz)]) is False


def test_autoassinado_nao_encadeia():
    chaves, raiz, _ac, _folha, outra, _folha_outra = _cadeia()
    assert svc._encadeia_nas_raizes(_signer(outra, chaves["outra"], []), [_der(raiz)]) is False


def test_sem_a_ac_intermediaria_nao_encadeia():
    chaves, raiz, _ac, folha, _outra, _folha_outra = _cadeia()
    assert svc._encadeia_nas_raizes(_signer(folha, chaves["folha"], []), [_der(raiz)]) is False


async def _assinar_com_bundle(monkeypatch, signer, raizes, tsa_url="http://tsa.exemplo/"):
    chamadas_ltv = []

    class _FakePdfSigner:
        def __init__(self, signature_meta, signer, timestamper):
            pass

        async def async_sign_pdf(self, writer):
            import io

            return io.BytesIO(SIGNED_BYTES)

    async def _ltv(pdf_bytes, trust_roots):
        chamadas_ltv.append(len(trust_roots))
        return pdf_bytes

    fake_signers_module = MagicMock()
    fake_signers_module.PdfSigner = _FakePdfSigner
    fake_writer_module = MagicMock()
    fake_writer_module.IncrementalPdfFileWriter = lambda *a, **kw: MagicMock()
    monkeypatch.setattr(svc, "_adicionar_ltv", _ltv)
    monkeypatch.setattr(svc, "_carregar_trust_bundle", lambda: raizes)
    with patch.dict(
        sys.modules,
        {"pyhanko.sign.signers": fake_signers_module, "pyhanko.pdf_utils.incremental_writer": fake_writer_module},
    ):
        _signed, nivel = await svc._assinar_pades(b"%PDF-1.4 fake", signer=signer, tsa_url=tsa_url)
    return nivel, chamadas_ltv


async def test_assinar_pades_nao_busca_ltv_para_certificado_fora_das_raizes(monkeypatch):
    chaves, raiz, _ac, _folha, outra, folha_outra = _cadeia()
    signer = _signer(folha_outra, chaves["folha2"], [outra])
    nivel, chamadas_ltv = await _assinar_com_bundle(monkeypatch, signer, [_der(raiz)])
    assert chamadas_ltv == []
    assert nivel == "PAdES B-T"


async def test_assinar_pades_busca_ltv_para_certificado_da_cadeia(monkeypatch):
    chaves, raiz, ac, folha, _outra, _folha_outra = _cadeia()
    signer = _signer(folha, chaves["folha"], [ac])
    nivel, chamadas_ltv = await _assinar_com_bundle(monkeypatch, signer, [_der(raiz)])
    assert chamadas_ltv == [1]
    assert nivel == "PAdES B-LT"


# Item 19.189: sem o endereço do carimbo de tempo não há carimbo, e o log dizia B-T (ou B-LT, com o bundle).
async def test_assinar_pades_sem_carimbo_de_tempo_devolve_b_b(monkeypatch):
    chaves, raiz, ac, folha, _outra, _folha_outra = _cadeia()
    signer = _signer(folha, chaves["folha"], [ac])
    nivel, chamadas_ltv = await _assinar_com_bundle(monkeypatch, signer, [_der(raiz)], tsa_url="")
    assert chamadas_ltv == []
    assert nivel == "PAdES B-B"
