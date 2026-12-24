import datetime

import pytest


def _gerar_pfx(senha: bytes = b"senha123") -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DR TESTE:CPF:00000000000")])
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"test",
        key=key,
        cert=cert,
        cas=None,
        encryption_algorithm=BestAvailableEncryption(senha),
    )


@pytest.fixture(autouse=True)
def _fernet(monkeypatch):
    from cryptography.fernet import Fernet

    import app.settings as _s

    monkeypatch.setattr(_s.settings, "icp_fernet_key", Fernet.generate_key().decode())


# ── GET /identity/certificado ─────────────────────────────────────────────────


def test_get_certificado_retorna_200(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/certificado")
    assert resp.status_code == 200


def test_get_certificado_sem_cert_exibe_aviso(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/certificado")
    assert "Nenhum certificado ativo" in resp.text


def test_get_certificado_com_cert_exibe_titular(client_autenticado, db_conn_com_dados):
    pfx = _gerar_pfx()
    client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", pfx, "application/octet-stream")},
        data={"pfx_senha": "senha123", "alias": ""},
    )
    resp = client_autenticado.get("/identity/certificado")
    assert "DR TESTE:CPF:00000000000" in resp.text


def test_get_certificado_nao_exibe_importacao_a3(client_autenticado, db_conn_com_dados, monkeypatch):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "secure_cookies", False)
    resp = client_autenticado.get("/identity/certificado")
    assert 'action="/identity/certificado/importar-a3"' not in resp.text
    assert "Importar A3" not in resp.text


def test_get_certificado_vps_oculta_card_a3(client_autenticado, db_conn_com_dados, monkeypatch):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "secure_cookies", True)
    resp = client_autenticado.get("/identity/certificado")
    assert 'action="/identity/certificado/importar-a3"' not in resp.text
    assert "estão disponíveis apenas" not in resp.text


def test_get_certificado_nao_exibe_alerta_a3(client_autenticado, db_conn_com_dados, monkeypatch):
    from unittest.mock import patch

    import app.settings as _s

    monkeypatch.setattr(_s.settings, "secure_cookies", True)
    a3_cert = {
        "id": 1,
        "tipo": "a3",
        "titular": "DR TESTE",
        "alias": "Token A3",
        "thumbprint": "0" * 40,
        "validade_ate": "2027-01-01",
        "eh_auto_assinado": False,
        "vencido": False,
        "alerta_vencimento": False,
    }
    with patch("app.routers.identity.svc_cert.buscar_ativo", return_value=a3_cert):
        resp = client_autenticado.get("/identity/certificado")
    assert resp.status_code == 200
    assert "não pode ser usado para assinatura nesta instalação em servidor" not in resp.text


# ── POST /identity/certificado/importar ──────────────────────────────────────


def test_importar_redireciona_apos_sucesso(client_autenticado, db_conn_com_dados):
    pfx = _gerar_pfx()
    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", pfx, "application/octet-stream")},
        data={"pfx_senha": "senha123", "alias": "Meu cert"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/certificado?ok=1"


def test_importar_senha_errada_retorna_422(client_autenticado, db_conn_com_dados):
    pfx = _gerar_pfx()
    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", pfx, "application/octet-stream")},
        data={"pfx_senha": "errada", "alias": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "inválido ou senha incorreta" in resp.text


def test_importar_arquivo_invalido_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", b"nao-e-pfx", "application/octet-stream")},
        data={"pfx_senha": "qualquer", "alias": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


# ── POST /identity/certificado/revogar ───────────────────────────────────────


def test_revogar_redireciona_apos_sucesso(client_autenticado, db_conn_com_dados):
    pfx = _gerar_pfx()
    client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", pfx, "application/octet-stream")},
        data={"pfx_senha": "senha123", "alias": ""},
    )
    row = db_conn_com_dados.execute("SELECT id FROM certificados_icp WHERE ativo = 1 LIMIT 1").fetchone()
    resp = client_autenticado.post(
        "/identity/certificado/revogar",
        data={"cert_id": str(row["id"])},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/certificado?revogado=1"


def test_revogar_cert_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/certificado/revogar",
        data={"cert_id": "9999"},
        follow_redirects=False,
    )
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Certificado não encontrado"}


def test_configuracoes_exibe_link_certificado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/configuracoes")
    assert "/identity/certificado" in resp.text


def test_configuracoes_exibe_url_publica_quando_configurada(client_autenticado, db_conn_com_dados, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "public_base_url", "https://app.qion.site")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "https://app.qion.site" in resp.text


def test_configuracoes_exibe_aviso_bind_interno_quando_vazia(client_autenticado, db_conn_com_dados, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "public_base_url", "")
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "endereço interno" in resp.text


def test_configuracoes_nao_anuncia_a3(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/configuracoes")
    assert "A1 e A3" not in resp.text
    assert "Certificado A1 (.pfx)" in resp.text


# ── POST /identity/certificado/importar-a3 ───────────────────────────────────


def _assert_importar_a3_bloqueado(client_autenticado, monkeypatch, secure_cookies):
    import app.settings as _s

    monkeypatch.setattr(_s.settings, "secure_cookies", secure_cookies)
    resp = client_autenticado.post(
        "/identity/certificado/importar-a3",
        data={},
        follow_redirects=False,
    )
    assert resp.status_code == 403
    assert "foi descontinuada" in resp.text


def test_importar_a3_bloqueado_em_vps(client_autenticado, db_conn_com_dados, monkeypatch):
    _assert_importar_a3_bloqueado(client_autenticado, monkeypatch, secure_cookies=True)


def test_importar_a3_bloqueado_em_desenvolvimento(client_autenticado, db_conn_com_dados, monkeypatch):
    _assert_importar_a3_bloqueado(client_autenticado, monkeypatch, secure_cookies=False)


# ── GET visualizar — modal de assinatura ICP sem PIN ─────────────────────────


def test_visualizar_modal_assinar_icp_sem_campo_pin(client_autenticado, db_conn_com_dados):
    from unittest.mock import patch

    doc = db_conn_com_dados.execute("SELECT id FROM documentos WHERE status = 'finalizado' LIMIT 1").fetchone()
    if not doc:
        # Cria um documento finalizado para o teste
        db_conn_com_dados.execute(
            """INSERT INTO documentos
                   (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status,
                    hash_assinatura, numero_documento)
               VALUES (1, 2, 'Doc A3', 'paciente', '<p/>', 'finalizado', 'xhash', 'DOC-A3T')"""
        )
        db_conn_com_dados.commit()
        doc = db_conn_com_dados.execute("SELECT id FROM documentos WHERE numero_documento = 'DOC-A3T'").fetchone()

    a3_cert = {
        "tipo": "a3",
        "id": 99,
        "validade_ate": (datetime.date.today() + datetime.timedelta(days=365)).isoformat(),
    }
    with (
        patch("app.routers.documentos.repo_cert.tem_certificado_ativo", return_value=True),
        patch("app.routers.documentos.repo_cert.buscar_ativo", return_value=a3_cert),
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None),
    ):
        resp = client_autenticado.get(f"/documentos/{doc['id']}")
    assert resp.status_code == 200
    assert 'id="modal-assinar-icp"' in resp.text
    assert 'name="pin_a3"' not in resp.text


# Item 1.3 do painel Aprendizado Coevolutivo: o nome amigável volta; a senha do certificado não.
def test_importar_com_erro_devolve_o_nome_amigavel(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("c.pfx", b"nao-e-pfx", "application/octet-stream")},
        data={"pfx_senha": "segredo-x", "alias": "Meu certificado"},
    )

    assert resp.status_code == 422
    assert 'value="Meu certificado"' in resp.text
    assert "segredo-x" not in resp.text


# Item 24.128: com certificado ativo, a recusa da troca aparece no card de substituir, não no topo.
def test_importar_com_erro_mostra_a_recusa_no_card_de_substituir(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", _gerar_pfx(), "application/octet-stream")},
        data={"pfx_senha": "senha123", "alias": ""},
    )

    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", _gerar_pfx(), "application/octet-stream")},
        data={"pfx_senha": "errada", "alias": ""},
    )

    assert resp.status_code == 422
    titulo = '<div class="section-title">Substituir certificado A1</div>'
    assert titulo in resp.text
    cartao = resp.text.split(titulo, 1)[1]
    assert "inválido ou senha incorreta" in cartao
    assert resp.text.count("alert alert-error") == 1
