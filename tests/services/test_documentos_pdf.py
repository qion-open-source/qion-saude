import sqlite3
import sys
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

import app.services.documentos_pdf as svc_pdf
from app.repositories import documentos as repo_doc
from app.repositories import documentos_arquivos as repo_arq
from app.services import documentos as svc
from app.services import editor_imagens as svc_editor
from app.settings import settings
from tests.conftest import criar_documento_de_modelo
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura

_FAKE_PDF = b"%PDF-1.4 test content"


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_e_assinar(conn, conteudo: str = "<p>Texto</p>") -> int:
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "Atestado", "tipos_compativeis": "", "conteudo": conteudo},
        conn,
    )
    conn.commit()
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, conn)
    svc.finalizar(doc_id, 1, conn)
    return doc_id


@pytest.fixture()
def mock_weasyprint():
    """Substitui weasyprint em sys.modules — evita erro de GTK ausente."""
    fake = MagicMock()
    fake.HTML.return_value.write_pdf.return_value = _FAKE_PDF
    with patch.dict(sys.modules, {"weasyprint": fake}):
        yield fake


@pytest.fixture()
def pdf_dirs(tmp_path, monkeypatch):
    """Redireciona pasta_quion() para tmp_path, evitando escrita em data/ real."""
    monkeypatch.setattr(svc_pdf, "pasta_quion", lambda: tmp_path)
    return tmp_path


# ── pré-condição de status ────────────────────────────────────────────────────


def test_gerar_pdf_requer_status_assinado(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "T", "tipos_compativeis": "", "conteudo": "<p>X</p>"},
        db_conn,
    )
    db_conn.commit()
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    # documento em rascunho → deve lançar
    with pytest.raises(ValueError, match="assinados"):
        svc_pdf.gerar_pdf(doc_id, 1, db_conn)


def test_gerar_pdf_documento_inexistente_lanca(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc_pdf.gerar_pdf(9999, 1, db_conn)


# ── geração básica ────────────────────────────────────────────────────────────


def test_gerar_pdf_cria_arquivo_em_disco(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert caminho.exists()
    assert caminho.suffix == ".pdf"


def test_gerar_pdf_conteudo_correto(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert caminho.read_bytes() == _FAKE_PDF


def test_gerar_pdf_registra_em_documentos_arquivos(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    vigente = repo_arq.buscar_vigente_impressao(doc_id, db_conn)
    assert vigente is not None
    assert vigente["tipo"] == "impressao"
    assert vigente["documento_id"] == doc_id


def test_gerar_pdf_armazena_hash_sha256(db_conn, mock_weasyprint, pdf_dirs):
    import hashlib

    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    vigente = repo_arq.buscar_vigente_impressao(doc_id, db_conn)
    esperado = hashlib.sha256(_FAKE_PDF).hexdigest()
    assert vigente["hash"] == esperado


def test_gerar_pdf_grava_caminho_relativo_a_pasta_quion_sem_prefixo_data(
    db_conn, mock_weasyprint, pdf_dirs, monkeypatch
):
    """Nova convenção: caminho salvo é relativo a pasta_quion() — começa em
    'documentos/<pessoa_id>/', sem o antigo prefixo 'data/'."""
    # Item 19.150: relógio fixo, porque o número do documento leva o ano de agora() (caminho esperado com 2026).
    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    vigente = repo_arq.buscar_vigente_impressao(doc_id, db_conn)
    assert vigente["caminho"] == f"documentos/2/doc_{doc_id}_2026-0001.pdf"
    assert not vigente["caminho"].startswith("data/")
    assert caminho == pdf_dirs / "documentos" / "2" / f"doc_{doc_id}_2026-0001.pdf"


# ── Imagens do editor no PDF ────────────────────────────────────────────────────


def test_gerar_pdf_resolve_imagem_do_editor_para_file_uri(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    monkeypatch.setattr(svc_editor, "pasta_quion", lambda: pdf_dirs)
    nome = "d" * 32 + ".webp"
    pasta = pdf_dirs / "uploads_editor" / "documentos"
    pasta.mkdir(parents=True)
    (pasta / nome).write_bytes(b"fake-webp")

    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn, conteudo=f'<p>Texto</p><img src="/api/editor/imagens/documentos/{nome}">')
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)

    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert (pasta / nome).as_uri() in html_enviado


def test_gerar_pdf_remove_imagem_ausente_sem_quebrar(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    monkeypatch.setattr(svc_editor, "pasta_quion", lambda: pdf_dirs)
    nome = "e" * 32 + ".webp"

    _seed(db_conn)
    doc_id = _criar_e_assinar(
        db_conn, conteudo=f'<p>Antes</p><img src="/api/editor/imagens/documentos/{nome}"><p>Depois</p>'
    )
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)

    assert caminho.exists()
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "/api/editor/imagens/" not in html_enviado
    assert "Antes" in html_enviado and "Depois" in html_enviado


# ── QUION_PUBLIC_BASE_URL / URL do QR Code ──────────────────────────────────────


def test_gerar_pdf_qr_usa_bind_local_quando_public_base_url_vazio(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    """Regressão: desktop (QUION_PUBLIC_BASE_URL vazio) mantém http://{host}:{port}.
    Fix QR-em-impressão: o QR de /verificar só existe no PDF de assinatura ICP."""
    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "")
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    doc_hash = repo_doc.buscar_por_id(doc_id, db_conn)["hash_assinatura"]
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    esperado = f"http://{svc_pdf.settings.host}:{svc_pdf.settings.port}/documentos/{doc_id}/verificar?hash={doc_hash}"
    assert urls[0] == esperado


def test_gerar_pdf_qr_usa_public_base_url_quando_configurado(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    """Produção: QUION_PUBLIC_BASE_URL configurado (com barra final) vira base do QR,
    sem barra dupla no caminho."""
    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "https://app.qion.site/")
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    doc_hash = repo_doc.buscar_por_id(doc_id, db_conn)["hash_assinatura"]
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    esperado = f"https://app.qion.site/documentos/{doc_id}/verificar?hash={doc_hash}"
    assert urls[0] == esperado


def test_gerar_pdf_loga_origem_bind_interno_quando_vazio(db_conn, mock_weasyprint, pdf_dirs, monkeypatch, caplog):
    """D5: observabilidade — log confirma, sem acesso ao .env, qual base_url o processo usa.
    Só é emitido para gerar_pdf_para_assinatura_icp — impressão não monta QR/link."""
    import logging

    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "")
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    with caplog.at_level(logging.INFO, logger="app.services.documentos_pdf"):
        svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    mensagens = [r.getMessage() for r in caplog.records]
    assert any("bind interno (fallback)" in m for m in mensagens)


def test_gerar_pdf_loga_origem_public_base_url_quando_configurado(
    db_conn, mock_weasyprint, pdf_dirs, monkeypatch, caplog
):
    import logging

    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "https://app.qion.site")
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    with caplog.at_level(logging.INFO, logger="app.services.documentos_pdf"):
        svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    mensagens = [r.getMessage() for r in caplog.records]
    assert any("QUION_PUBLIC_BASE_URL" in m for m in mensagens)


# ── segundo QR/URL de validação ITI (VALIDAR) ───────────────────────────────────


def test_gerar_pdf_qr_atual_permanece_intacto_com_segundo_qr_presente(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    """Regressão: qrcode_url/qrcode_data_uri (bloco /verificar) não mudam de comportamento
    com a adição do segundo QR/URL ITI."""
    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "")
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    doc_hash = repo_doc.buscar_por_id(doc_id, db_conn)["hash_assinatura"]
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    esperado = f"http://{svc_pdf.settings.host}:{svc_pdf.settings.port}/documentos/{doc_id}/verificar?hash={doc_hash}"
    assert urls[0] == esperado


def test_gerar_pdf_documento_assinado_gera_url_e_qr_iti(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    monkeypatch.setattr(svc_pdf.settings, "public_base_url", "https://app.qion.site")
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)

    esperado_url_direto = f"https://app.qion.site/documentos/{doc_id}/baixar-icp?hash={doc['hash_assinatura']}"
    esperado_url_qr_iti = f"https://app.qion.site/documentos/{doc_id}/validar-qr/{doc['hash_assinatura']}"
    assert esperado_url_qr_iti in urls
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert esperado_url_direto in html_enviado
    assert doc["codigo_verificacao_qr"] in html_enviado


def test_gerar_pdf_qr_iti_url_sem_query_string(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    """Fix: hash como path (não query string) — URL nua gravada no QR deve estar sem '?'
    antes de qualquer parâmetro acrescentado pelo VALIDAR (_format/_secretCode)."""
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)

    qr_iti_url = next(u for u in urls if "/validar-qr/" in u)
    assert "?" not in qr_iti_url


def test_gerar_pdf_sem_codigo_verificacao_qr_nao_gera_segundo_qr(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    """Documento finalizado antes da migration 060 (codigo_verificacao_qr NULL em legado):
    URL de texto do baixar-icp continua presente, mas o segundo QR não é gerado."""
    urls = []
    monkeypatch.setattr(
        svc_pdf,
        "_gerar_qrcode_data_uri",
        lambda url: urls.append(url) or "data:image/png;base64,x",
    )
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    db_conn.execute("UPDATE documentos SET codigo_verificacao_qr = NULL WHERE id = ?", (doc_id,))
    db_conn.commit()
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)

    assert len(urls) == 1  # apenas o QR atual (/verificar)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "/baixar-icp?hash=" in html_enviado


# ── impressão nunca inclui QR/validação digital (fix: QR indevido em não assinado) ──


def test_gerar_pdf_impressao_nunca_gera_qrcode(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    mock_qr = MagicMock(return_value="data:image/png;base64,x")
    monkeypatch.setattr(svc_pdf, "_gerar_qrcode_data_uri", mock_qr)
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert mock_qr.call_count == 0


def test_gerar_pdf_impressao_sem_validacao_iti_no_html(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "validar.iti.gov.br" not in html_enviado
    assert "Ler QR Code" not in html_enviado
    assert doc["codigo_verificacao_qr"] not in html_enviado


def test_gerar_pdf_impressao_mantem_hash_integridade_e_nota(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "Código de integridade (SHA-256)" in html_enviado
    assert "Validade condicionada" in html_enviado


# ── gerar_pdf_para_assinatura_icp() — origem independente para a assinatura ICP ──


def test_gerar_pdf_para_assinatura_icp_requer_status_valido(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "T", "tipos_compativeis": "", "conteudo": "<p>X</p>"},
        db_conn,
    )
    db_conn.commit()
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="assinados"):
        svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)


def test_gerar_pdf_para_assinatura_icp_documento_inexistente_lanca(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc_pdf.gerar_pdf_para_assinatura_icp(9999, 1, db_conn)


def test_gerar_pdf_para_assinatura_icp_acesso_negado(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    with pytest.raises(ValueError, match="Acesso negado"):
        svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 99, db_conn)


# ── leitura pelo Perfil Clínico (item 1.26) ──────────────────────────────────


def _profissional_com_agendamento_no_paciente(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Outro Prof', 'o@o.com')")
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'o@o.com', 'h', 'profissional')",
        (pessoa_id,),
    )
    uid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, 1, '2026-12-10T09:00', '2026-12-10T09:30')",
        (uid,),
    )
    conn.commit()
    return uid


def test_gerar_pdf_profissional_com_agendamento_no_paciente_gera_pdf(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    uid = _profissional_com_agendamento_no_paciente(db_conn)
    try:
        caminho = svc_pdf.gerar_pdf(doc_id, uid, db_conn, "profissional")
    except ValueError as exc:
        raise AssertionError(f"profissional com acesso ao paciente recusado: {exc}") from exc
    assert caminho.exists()


def test_gerar_pdf_profissional_sem_agendamento_no_paciente_recusa(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    with pytest.raises(ValueError, match="Acesso negado"):
        svc_pdf.gerar_pdf(doc_id, 99, db_conn, "profissional")


def test_gerar_pdf_para_assinatura_icp_retorna_bytes(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    resultado = svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    assert resultado == _FAKE_PDF


def test_gerar_pdf_para_assinatura_icp_nao_altera_documentos_arquivos(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None
    total = db_conn.execute("SELECT COUNT(*) FROM documentos_arquivos WHERE documento_id = ?", (doc_id,)).fetchone()[0]
    assert total == 0


def test_gerar_pdf_para_assinatura_icp_nao_grava_arquivo_em_disco(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    assert not any(pdf_dirs.rglob("*.pdf"))


def test_gerar_pdf_impressao_e_assinatura_icp_sao_independentes(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    antes = repo_arq.buscar_vigente_impressao(doc_id, db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    depois = repo_arq.buscar_vigente_impressao(doc_id, db_conn)
    assert depois["id"] == antes["id"]
    assert depois["hash"] == antes["hash"]
    assert depois["caminho"] == antes["caminho"]


# ── Environment Jinja2 reutilizado (Fase 2 — D2d) ──────────────────────────────


def test_renderizar_html_reutiliza_environment_module_level(monkeypatch):
    def _falha_se_instanciado(*args, **kwargs):
        raise AssertionError("Environment não deve ser recriado a cada renderização de PDF")

    monkeypatch.setattr(svc_pdf, "Environment", _falha_se_instanciado)
    html1 = svc_pdf._renderizar_html({})
    html2 = svc_pdf._renderizar_html({})
    assert isinstance(html1, str)
    assert isinstance(html2, str)


# ── idempotência ──────────────────────────────────────────────────────────────


def test_gerar_pdf_retorna_mesmo_arquivo_se_valido(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    c1 = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    c2 = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert c1 == c2
    # WeasyPrint chamado apenas uma vez
    assert mock_weasyprint.HTML.call_count == 1


def test_gerar_pdf_regenera_se_arquivo_ausente(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    # Apaga o arquivo manualmente (simula perda)
    caminho.unlink()
    c2 = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert c2.exists()
    assert mock_weasyprint.HTML.call_count == 2


# ── fallback sem profissional ─────────────────────────────────────────────────


def test_gerar_pdf_sem_perfil_profissional_funciona(db_conn, mock_weasyprint, pdf_dirs):
    """Deve gerar PDF normalmente quando não há registro em profissional."""
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    # Nenhum INSERT em profissional — deve funcionar sem erro
    caminho = svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    assert caminho.exists()


# ── cabecalho sempre do administrador / assinatura sempre do dono (D2) ────────


def _criar_usuario(conn, papel: str, email: str, nome: str) -> int:
    pessoa_id = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES (?, ?)", (nome, email)).lastrowid
    usuario_id = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'h', ?)",
        (pessoa_id, email, papel),
    ).lastrowid
    conn.commit()
    return usuario_id


def test_gerar_pdf_cabecalho_usa_administrador_ativo(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    _criar_usuario(db_conn, "administrador", "admin@c.com", "Clinica Central")
    doc_id = _criar_e_assinar(db_conn)  # dono = usuario 1 ("Clinico"), sem PJ/CNPJ próprios
    svc_pdf.gerar_pdf(doc_id, 1, db_conn)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "Clinica Central" in html_enviado


@pytest.mark.parametrize("papel_b", ["colaborador", "administrador"])
def test_gerar_pdf_assinatura_usa_dono_quando_outro_usuario_gera_primeiro(db_conn, mock_weasyprint, pdf_dirs, papel_b):
    """Caso central D2: documento de A impresso pela primeira vez por B (colaborador ou
    administrador, nunca dono) deve gravar a assinatura de A, nunca a de B."""
    _seed(db_conn)
    db_conn.execute(
        "INSERT INTO profissional (usuario_id, ocupacao, especialidade, identidade) "
        "VALUES (1, 'Médico', 'Clínica Geral', 'CRM/SP 1')"
    )
    db_conn.commit()
    usuario_b = _criar_usuario(db_conn, papel_b, "b@c.com", "Fulano B")
    doc_id = _criar_e_assinar(db_conn)  # dono = usuario 1
    svc_pdf.gerar_pdf(doc_id, usuario_b, db_conn, papel=papel_b)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "CRM/SP 1" in html_enviado
    assert 'ass-nome">Doutor(a) Clinico' in html_enviado
    assert 'ass-nome">Doutor(a) Fulano B' not in html_enviado


def test_gerar_pdf_para_assinatura_icp_assinatura_usa_dono(db_conn, mock_weasyprint, pdf_dirs):
    """Não-regressão: fluxo ICP já sempre usava o dono (quem chama = doc['usuario_id'],
    garantido pelo 403 do router) — continua batendo após a correção de D2."""
    _seed(db_conn)
    db_conn.execute(
        "INSERT INTO profissional (usuario_id, ocupacao, especialidade, identidade) "
        "VALUES (1, 'Médico', 'Clínica Geral', 'CRM/SP 9')"
    )
    db_conn.commit()
    doc_id = _criar_e_assinar(db_conn)
    svc_pdf.gerar_pdf_para_assinatura_icp(doc_id, 1, db_conn)
    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "CRM/SP 9" in html_enviado


# ── invalidação via reabrir/cancelar ─────────────────────────────────────────


def test_reabrir_remove_registro_pdf(db_conn, tmp_path, monkeypatch):
    """reabrir deve eliminar o registro de impressão do banco."""
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    # Insere registro de impressão fictício
    repo_arq.criar(
        {"documento_id": doc_id, "tipo": "impressao", "caminho": "documentos/2/doc_1_2026-0001.pdf"},
        db_conn,
    )
    db_conn.commit()
    # Redireciona pasta_quion() para evitar FileNotFoundError no unlink
    import app.services.documentos as svc_doc

    monkeypatch.setattr(svc_doc, "pasta_quion", lambda: tmp_path)

    svc.reabrir(doc_id, 1, db_conn)

    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None


def test_cancelar_remove_registro_pdf(db_conn, tmp_path, monkeypatch):
    """cancelar deve eliminar o registro de impressão do banco."""
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    repo_arq.criar(
        {"documento_id": doc_id, "tipo": "impressao", "caminho": "documentos/2/doc_1_2026-0001.pdf"},
        db_conn,
    )
    db_conn.commit()
    import app.services.documentos as svc_doc

    monkeypatch.setattr(svc_doc, "pasta_quion", lambda: tmp_path)

    svc.cancelar(doc_id, 1, db_conn, "profissional")

    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None


def test_reabrir_sem_pdf_nao_falha(db_conn, tmp_path, monkeypatch):
    """reabrir sem registro de PDF prévio não deve lançar exceção."""
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    import app.services.documentos as svc_doc

    monkeypatch.setattr(svc_doc, "pasta_quion", lambda: tmp_path)
    svc.reabrir(doc_id, 1, db_conn)  # não deve lançar


def test_cancelar_sem_pdf_nao_falha(db_conn, tmp_path, monkeypatch):
    """cancelar sem registro de PDF prévio não deve lançar exceção."""
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    import app.services.documentos as svc_doc

    monkeypatch.setattr(svc_doc, "pasta_quion", lambda: tmp_path)
    svc.cancelar(doc_id, 1, db_conn, "profissional")  # não deve lançar


# ── renderização de pdf.html — bloco doc-destinatario ────────────────────────

_VARS_BASE = {
    "titulo_documento": "Laudo",
    "conteudo_documento": "<p>x</p>",
    "cabecalho_nome": "Clínica",
    "fonte_efetiva": "pf",
}


def test_render_nota_de_validade_usa_nome_da_marca(monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    html = svc_pdf._renderizar_html({**_VARS_BASE, "hash_assinatura": "abc123"})
    assert "pelo Sistema Clínica Exemplo." in html
    assert "QiON" not in html


def test_render_destinatario_completo():
    html = svc_pdf._renderizar_html(
        {
            **_VARS_BASE,
            "nome_pessoa": "Ana Silva",
            "cpf_pessoa": "123.456.789-00",
            "endereco_pessoa": "Rua X, 1\nBairro, Cidade - UF, CEP: 00000-000",
            "sexo_pessoa": "Feminino",
            "data_nascimento_pessoa": "10/05/1990",
            "idade_pessoa_calculada": "36",
            "telefone_pessoa": "(11) 99999-8888",
            "email_pessoa": "ana@a.com",
            "nome_responsavel_paciente": "João Silva",
            "cpf_responsavel_paciente": "111.111.111-11",
        }
    )
    assert "Ana Silva - CPF: 123.456.789-00" in html
    assert "Rua X, 1<br>Bairro, Cidade - UF, CEP: 00000-000" in html
    assert "Sexo: Feminino, Nascimento: 10/05/1990 - Idade: 36" in html
    assert "Contato: (11) 99999-8888 - ana@a.com" in html
    assert "Responsável:" in html
    assert "João Silva - CPF: 111.111.111-11" in html


def test_render_destinatario_apenas_nome_sem_demais_linhas():
    html = svc_pdf._renderizar_html({**_VARS_BASE, "nome_pessoa": "Ana Silva"})
    assert "Ana Silva" in html
    assert "doc-pessoa-endereco" not in html
    assert "doc-pessoa-detalhes" not in html
    assert "Responsável:" not in html
    assert " - CPF:" not in html


def test_render_destinatario_sem_endereco():
    html = svc_pdf._renderizar_html({**_VARS_BASE, "nome_pessoa": "Ana Silva", "cpf_pessoa": "111"})
    assert "doc-pessoa-endereco" not in html


def test_render_destinatario_sem_responsavel():
    html = svc_pdf._renderizar_html({**_VARS_BASE, "nome_pessoa": "Ana Silva"})
    assert "Responsável:" not in html


def test_render_destinatario_com_responsavel():
    html = svc_pdf._renderizar_html(
        {
            **_VARS_BASE,
            "nome_pessoa": "Ana Silva",
            "nome_responsavel_paciente": "João Silva",
            "cpf_responsavel_paciente": "",
        }
    )
    assert "Responsável:" in html
    assert "João Silva" in html


def test_render_destinatario_sexo_nascimento_idade_parcial_sem_separador_orfao():
    html = svc_pdf._renderizar_html(
        {
            **_VARS_BASE,
            "nome_pessoa": "Ana Silva",
            "sexo_pessoa": "Feminino",
        }
    )
    assert "Sexo: Feminino" in html
    assert "Sexo: Feminino," not in html
    assert "Nascimento:" not in html


# ── renderização de pdf.html — cabecalho (codigo PJ + prefixo Doutor(a)) ─────


def test_render_cabecalho_codigo_pj_presente_em_fonte_pj():
    html = svc_pdf._renderizar_html(
        {
            **_VARS_BASE,
            "fonte_efetiva": "pj",
            "codigo_pessoa_juridica": "PJ001",
        }
    )
    assert "Código: PJ001" in html


def test_render_cabecalho_codigo_pj_ausente_quando_vazio():
    html = svc_pdf._renderizar_html({**_VARS_BASE, "fonte_efetiva": "pj", "codigo_pessoa_juridica": ""})
    assert "Código:" not in html


def test_render_cabecalho_prefixo_doutor_apenas_em_pf():
    html_pf = svc_pdf._renderizar_html({**_VARS_BASE, "fonte_efetiva": "pf"})
    html_pj = svc_pdf._renderizar_html({**_VARS_BASE, "fonte_efetiva": "pj"})
    assert "Doutor(a) Clínica" in html_pf
    assert "Doutor(a) Clínica" not in html_pj


# ── renderização de pdf.html — bloco de validação ITI (2º QR) ────────────────


def test_render_bloco_iti_ausente_sem_url_baixar_direto():
    html = svc_pdf._renderizar_html({**_VARS_BASE})
    assert 'método "Colar URL"' not in html
    assert "Ler QR Code" not in html


def test_render_bloco_iti_presente_com_variaveis():
    html = svc_pdf._renderizar_html(
        {
            **_VARS_BASE,
            "url_baixar_direto": "https://app.qion.site/documentos/1/baixar-icp?hash=abc",
            "codigo_verificacao_qr": "ABCD1234",
            "qrcode_iti_data_uri": "data:image/png;base64,x",
        }
    )
    assert "https://app.qion.site/documentos/1/baixar-icp?hash=abc" in html
    assert "ABCD1234" in html
    assert "data:image/png;base64,x" in html


# ── item 1.29: PDF de impressão conferido dentro da transação e invalidação numa transação só ──


def test_gerar_pdf_recusa_documento_reaberto_durante_a_geracao(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc_pdf.repo_arq,
        "buscar_vigente_impressao",
        db_conn,
        "UPDATE documentos SET status = 'rascunho' WHERE id = ?",
        (doc_id,),
    )

    with pytest.raises(ValueError, match="O documento mudou enquanto o PDF era gerado."):
        svc_pdf.gerar_pdf(doc_id, 1, db_conn)

    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None
    assert [c for c in pdf_dirs.rglob("*") if c.is_file()] == []


@pytest.mark.parametrize("acao", ["cancelar", "reabrir"])
def test_invalidar_pdf_desfaz_a_acao_se_a_impressao_nao_sai_do_banco(db_conn, tmp_path, monkeypatch, acao):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    arquivo = tmp_path / "documentos" / "2" / "doc_impressao.pdf"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_bytes(_FAKE_PDF)
    repo_arq.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "documentos/2/doc_impressao.pdf"}, db_conn)
    db_conn.commit()
    import app.services.documentos as svc_doc

    monkeypatch.setattr(svc_doc, "pasta_quion", lambda: tmp_path)

    def remover_falha(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(svc_doc.repo_arq, "remover_impressao", remover_falha)

    with pytest.raises(sqlite3.OperationalError):
        if acao == "cancelar":
            svc.cancelar(doc_id, 1, db_conn, "profissional")
        else:
            svc.reabrir(doc_id, 1, db_conn)

    assert repo_doc.buscar_por_id(doc_id, db_conn)["status"] == "finalizado"
    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is not None
    assert arquivo.exists()


# ── item 1.35: número e código do documento conferidos dentro da transação ──


def test_gerar_pdf_recusa_documento_refinalizado_no_mesmo_segundo(db_conn, mock_weasyprint, pdf_dirs, monkeypatch):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc_pdf.repo_arq,
        "buscar_vigente_impressao",
        db_conn,
        "UPDATE documentos SET numero_documento = 'DOC-999', codigo_verificacao_qr = 'ZZZZ9999' WHERE id = ?",
        (doc_id,),
    )

    with pytest.raises(ValueError, match="O documento mudou enquanto o PDF era gerado."):
        svc_pdf.gerar_pdf(doc_id, 1, db_conn)

    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None
    assert [c for c in pdf_dirs.rglob("*") if c.is_file()] == []


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


def test_gerar_pdf_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        svc_pdf.gerar_pdf(doc_id, 1, banco_ocupado_na_gravacao(db_conn))

    assert repo_arq.buscar_vigente_impressao(doc_id, db_conn) is None
    assert [c for c in pdf_dirs.rglob("*") if c.is_file()] == []


# Item 24.12: documentos/pdf.html usa | safe; só a limpeza de _montar_html_pdf segura o HTML gravado.
def test_gerar_pdf_limpa_o_conteudo_antes_do_safe(db_conn, mock_weasyprint, pdf_dirs):
    _seed(db_conn)
    doc_id = _criar_e_assinar(db_conn)
    conteudo = '<p>Texto seguro</p><img src="x" onerror="alert(1)"><script>alert(2)</script>'
    db_conn.execute("UPDATE documentos SET conteudo = ? WHERE id = ?", (conteudo, doc_id))
    db_conn.commit()

    svc_pdf.gerar_pdf(doc_id, 1, db_conn)

    html_enviado = mock_weasyprint.HTML.call_args.kwargs["string"]
    assert "Texto seguro" in html_enviado
    assert "onerror" not in html_enviado
    assert "<script" not in html_enviado
