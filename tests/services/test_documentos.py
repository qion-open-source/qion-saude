import re
from datetime import datetime

import pytest

from app.repositories import documentos as repo_doc
from app.repositories import pessoas_juridicas as repo_pj
from app.services import documentos as svc
from app.services.documentos import _converter_data_assinatura, _resolver_cabecalho, resolver_variaveis_pdf
from tests.conftest import criar_documento_de_modelo
from tests.services.concorrencia import outro_pedido_na_leitura


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_administrador(conn, email: str) -> int:
    cur_pessoa = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Admin Teste', ?)", (email,))
    cur = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'h', 'administrador')",
        (cur_pessoa.lastrowid, email),
    )
    conn.commit()
    return cur.lastrowid


def _criar_modelo(conn, conteudo="Olá {{nome_paciente}}", fonte="pf"):
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "Modelo Teste", "tipos_compativeis": "", "conteudo": conteudo},
        conn,
    )
    conn.execute("UPDATE documento_modelos SET fonte_cabecalho=? WHERE id=?", (fonte, mid))
    conn.commit()
    return mid


# ── criar documento a partir de modelo ───────────────────────────────────────


def test_interpolar_modelo_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Modelo não encontrado"):
        svc.interpolar_modelo(9999, 1, db_conn)


def test_criar_documento_de_modelo_status_inicial_rascunho(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "rascunho"


# ── assinar ──────────────────────────────────────────────────────────────────


def test_assinar_documento_rascunho_muda_status(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "finalizado"
    assert doc["hash_assinatura"] is not None


def test_assinar_preenche_quatro_campos(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["assinado"] == 1
    assert doc["assinado_em"] is not None
    assert doc["assinado_por"] == 1
    assert doc["hash_assinatura"] is not None
    assert doc["status"] == "finalizado"


def test_assinar_payload_usa_usuario_id(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, conteudo="conteudo fixo")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert re.fullmatch(r"[0-9a-f]{64}", doc["hash_assinatura"])


def test_finalizar_gera_codigo_verificacao_qr(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert re.fullmatch(r"[A-Z0-9]{8}", doc["codigo_verificacao_qr"])
    assert doc["codigo_verificacao_qr"] != doc["hash_assinatura"]


def test_assinar_documento_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.finalizar(9999, 1, db_conn)


def test_assinar_documento_ja_finalizado_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="finalizado"):
        svc.finalizar(doc_id, 1, db_conn)


def test_assinar_documento_cancelado_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.cancelar(doc_id, 1, db_conn, "profissional")
    with pytest.raises(ValueError, match="cancelado"):
        svc.finalizar(doc_id, 1, db_conn)


def test_assinar_outro_usuario_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.finalizar(doc_id, 99, db_conn)


def test_finalizar_administrador_nao_dono_rejeitado(db_conn):
    """finalizar não ganha exceção de papel — exclusivo do dono, mesmo para administrador."""
    _seed(db_conn)
    admin_id = _criar_administrador(db_conn, "adm2@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.finalizar(doc_id, admin_id, db_conn)


# ── cancelar ─────────────────────────────────────────────────────────────────


def test_cancelar_documento_assinado_muda_para_cancelado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.cancelar(doc_id, 1, db_conn, "profissional")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "cancelado"
    assert doc["assinado"] == 0
    assert doc["assinado_por"] is None
    assert doc["assinado_em"] is None
    assert doc["hash_assinatura"] is None
    assert doc["codigo_verificacao_qr"] is None


def test_cancelar_rascunho_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError):
        svc.cancelar(doc_id, 1, db_conn, "profissional")


def test_cancelar_documento_ja_cancelado_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.cancelar(doc_id, 1, db_conn, "profissional")
    with pytest.raises(ValueError, match="já está cancelado"):
        svc.cancelar(doc_id, 1, db_conn, "profissional")


def test_cancelar_documento_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.cancelar(9999, 1, db_conn, "profissional")


def test_cancelar_outro_usuario_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.cancelar(doc_id, 99, db_conn, "profissional")


def test_cancelar_colaborador_nao_dono_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.cancelar(doc_id, 99, db_conn, "colaborador")


def test_cancelar_administrador_nao_dono_funciona(db_conn):
    _seed(db_conn)
    admin_id = _criar_administrador(db_conn, "adm3@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.cancelar(doc_id, admin_id, db_conn, "administrador")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "cancelado"


# ── reabrir ──────────────────────────────────────────────────────────────────


def test_reabrir_documento_assinado_volta_rascunho(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.reabrir(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "rascunho"
    assert doc["assinado"] == 0
    assert doc["assinado_por"] is None
    assert doc["assinado_em"] is None
    assert doc["hash_assinatura"] is None
    assert doc["codigo_verificacao_qr"] is None


def test_reabrir_documento_rascunho_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError):
        svc.reabrir(doc_id, 1, db_conn)


def test_reabrir_documento_outro_usuario_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.reabrir(doc_id, 99, db_conn)


def test_reabrir_documento_administrador_nao_dono_permitido(db_conn):
    # Planilha de permissões (12/11/2026): administrador reabre documento de qualquer profissional.
    _seed(db_conn)
    admin_id = _criar_administrador(db_conn, "adm@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    svc.reabrir(doc_id, admin_id, db_conn, papel="administrador")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "rascunho"
    assert doc["usuario_id"] == 1


def test_reabrir_documento_colaborador_nao_dono_rejeitado(db_conn):
    from tests.conftest import criar_usuario_com_papel

    _seed(db_conn)
    colab_id = criar_usuario_com_papel(db_conn, "colaborador", "colab-reabrir@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.reabrir(doc_id, colab_id, db_conn, papel="colaborador")


def test_atualizar_documento_colaborador_edita_de_outro_profissional(db_conn):
    from tests.conftest import criar_usuario_com_papel

    _seed(db_conn)
    colab_id = criar_usuario_com_papel(db_conn, "colaborador", "colab-editar@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.atualizar(doc_id, "Editado", "<p>Texto do colaborador</p>", 2, "", colab_id, db_conn, papel="colaborador")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["titulo"] == "Editado"
    assert doc["status"] == "rascunho"
    assert doc["usuario_id"] == 1
    log = db_conn.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'documentos' AND entidade_id = ? AND acao = 'UPDATE'",
        (doc_id,),
    ).fetchone()
    assert log["usuario_id"] == colab_id


def test_atualizar_documento_administrador_edita_de_outro_profissional(db_conn):
    _seed(db_conn)
    admin_id = _criar_administrador(db_conn, "adm-editar@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.atualizar(doc_id, "Editado", "<p>Texto do admin</p>", 2, "", admin_id, db_conn, papel="administrador")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["titulo"] == "Editado"
    assert doc["usuario_id"] == 1


def test_atualizar_documento_profissional_nao_edita_de_outro(db_conn):
    from tests.conftest import criar_usuario_com_papel

    _seed(db_conn)
    outro_id = criar_usuario_com_papel(db_conn, "profissional", "outro-editar@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="Acesso negado"):
        svc.atualizar(doc_id, "Editado", "<p>x</p>", 2, "", outro_id, db_conn, papel="profissional")


def test_reabrir_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.reabrir(9999, 1, db_conn)


# ── remover ──────────────────────────────────────────────────────────────────


def test_remover_rascunho_funciona(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.remover(doc_id, 1, db_conn, "profissional")
    assert repo_doc.buscar_por_id(doc_id, db_conn) is None


def test_remover_documento_assinado_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    with pytest.raises(ValueError, match="Só documento em rascunho pode ser removido"):
        svc.remover(doc_id, 1, db_conn, "profissional")


# Item 25.7: documento assinado e depois cancelado não pode ser removido; o PDF assinado fica no disco.
def test_remover_documento_cancelado_e_recusado_e_o_pdf_assinado_fica(db_conn):
    from app.repositories import documentos_arquivos as repo_arq
    from app.sync.paths_frozen import pasta_quion

    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    repo_doc.marcar_assinado_icp(doc_id, db_conn)
    caminho = f"documentos/2/doc_{doc_id}_icp.pdf"
    pdf = pasta_quion() / caminho
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4 assinado")
    repo_arq.criar({"documento_id": doc_id, "tipo": "assinado_icp", "caminho": caminho}, db_conn)
    db_conn.commit()
    svc.cancelar(doc_id, 1, db_conn, "profissional")

    with pytest.raises(ValueError, match="Só documento em rascunho pode ser removido"):
        svc.remover(doc_id, 1, db_conn, "profissional")

    assert repo_doc.buscar_por_id(doc_id, db_conn)["status"] == "cancelado"
    assert pdf.read_bytes() == b"%PDF-1.4 assinado"


def test_remover_outro_usuario_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.remover(doc_id, 99, db_conn, "profissional")


def test_remover_colaborador_nao_dono_rejeitado(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.remover(doc_id, 99, db_conn, "colaborador")


def test_remover_administrador_nao_dono_funciona(db_conn):
    _seed(db_conn)
    admin_id = _criar_administrador(db_conn, "adm4@teste.com")
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.remover(doc_id, admin_id, db_conn, "administrador")
    assert repo_doc.buscar_por_id(doc_id, db_conn) is None


def test_remover_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.remover(9999, 1, db_conn, "profissional")


# ── numero_documento ─────────────────────────────────────────────────────────


def test_assinar_atribui_numero_documento(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["numero_documento"] is not None
    import re

    assert re.fullmatch(r"\d{4}/\d{4}", doc["numero_documento"])


def test_assinar_numero_documento_sequencial(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc1 = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc2 = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc1, 1, db_conn)
    svc.finalizar(doc2, 1, db_conn)
    n1 = repo_doc.buscar_por_id(doc1, db_conn)["numero_documento"]
    n2 = repo_doc.buscar_por_id(doc2, db_conn)["numero_documento"]
    ano, seq1 = n1.split("/")
    _, seq2 = n2.split("/")
    assert int(seq2) == int(seq1) + 1


def test_assinar_numeros_unicos_no_mesmo_ano(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    ids = [criar_documento_de_modelo(mid, 2, 1, {}, db_conn) for _ in range(5)]
    for doc_id in ids:
        svc.finalizar(doc_id, 1, db_conn)
    numeros = [repo_doc.buscar_por_id(d, db_conn)["numero_documento"] for d in ids]
    assert len(set(numeros)) == 5


# Item 19.80: às 22h30 de 31/12 em Brasília já é 1º/1 em UTC; o número segue o ano da hora local.
def test_finalizar_numera_pelo_ano_da_hora_local(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    monkeypatch.setattr(svc, "agora", lambda: datetime(2025, 12, 31, 22, 30))
    svc.finalizar(doc_id, 1, db_conn)
    assert repo_doc.buscar_por_id(doc_id, db_conn)["numero_documento"] == "2025/0001"


# ── hash SHA-256 ──────────────────────────────────────────────────────────────


def test_hash_sha256_gerado_corretamente(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, conteudo="conteudo fixo")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert len(doc["hash_assinatura"]) == 64
    assert re.fullmatch(r"[0-9a-f]{64}", doc["hash_assinatura"])


# ── integridade de conexão ────────────────────────────────────────────────────


def test_atualizar_documento_inexistente_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.atualizar(9999, "Título", "Conteúdo", 2, "", 1, db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


def test_criar_modelo_fonte_cabecalho_invalida_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Valor inválido no campo fonte cabecalho"):
        svc.criar_modelo("Título", "Desc", "laudo", "Conteúdo", 1, db_conn, fonte_cabecalho="invalido")
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── validação de campos obrigatórios: criar_documento ────────────────────────


def test_criar_documento_conteudo_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_documento("Título", "", 2, "", 1, db_conn)


def test_criar_documento_conteudo_quill_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_documento("Título", "<p><br></p>", 2, "", 1, db_conn)


def test_atualizar_documento_conteudo_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.atualizar(doc_id, "Título", "", 2, "", 1, db_conn)


def test_atualizar_documento_conteudo_quill_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.atualizar(doc_id, "Título", "<p><br></p>", 2, "", 1, db_conn)


# ── validação de campos obrigatórios: criar_modelo / atualizar_modelo ────────


def test_criar_modelo_descricao_vazia_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Dd]escrição"):
        svc.criar_modelo("Título", "", "laudo", "<p>Conteúdo</p>", 1, db_conn)


def test_criar_modelo_tipos_vazios_lancam_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Tt]ipos"):
        svc.criar_modelo("Título", "Desc", "", "<p>Conteúdo</p>", 1, db_conn)


def test_criar_modelo_conteudo_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_modelo("Título", "Desc", "laudo", "", 1, db_conn)


def test_criar_modelo_conteudo_quill_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_modelo("Título", "Desc", "laudo", "<p><br></p>", 1, db_conn)


def test_atualizar_modelo_descricao_vazia_lanca_erro(db_conn):
    _seed(db_conn)
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "M", "descricao": "D", "tipos_compativeis": "laudo", "conteudo": "<p>X</p>"},
        db_conn,
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="[Dd]escrição"):
        svc.atualizar_modelo(mid, "M", "", "laudo", "<p>X</p>", db_conn)


def test_atualizar_modelo_tipos_vazios_lancam_erro(db_conn):
    _seed(db_conn)
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "M", "descricao": "D", "tipos_compativeis": "laudo", "conteudo": "<p>X</p>"},
        db_conn,
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="[Tt]ipos"):
        svc.atualizar_modelo(mid, "M", "D", "", "<p>X</p>", db_conn)


def test_atualizar_modelo_conteudo_vazio_lanca_erro(db_conn):
    _seed(db_conn)
    mid = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "M", "descricao": "D", "tipos_compativeis": "laudo", "conteudo": "<p>X</p>"},
        db_conn,
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.atualizar_modelo(mid, "M", "D", "laudo", "", db_conn)


def test_definir_ativo_modelo_inexistente_lanca_erro_e_conexao_continua(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.definir_ativo_modelo(9999, False, db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── _converter_data_assinatura ────────────────────────────────────────────────


def test_converter_data_none_retorna_vazios():
    d = _converter_data_assinatura(None)
    assert d == {"dia": "", "mes": "", "ano": ""}


def test_converter_data_string_vazia_retorna_vazios():
    d = _converter_data_assinatura("")
    assert d == {"dia": "", "mes": "", "ano": ""}


def test_converter_data_utc_para_brasil():
    # 2026-06-21T02:00:00+00:00 → UTC-3 = 2026-06-20T23:00:00
    d = _converter_data_assinatura("2026-06-21T02:00:00+00:00")
    assert d["dia"] == "20"
    assert d["mes"] == "junho"
    assert d["ano"] == "2026"


def test_converter_data_mes_por_extenso_janeiro():
    d = _converter_data_assinatura("2026-01-15T12:00:00+00:00")
    assert d["mes"] == "janeiro"


def test_converter_data_mes_por_extenso_dezembro():
    d = _converter_data_assinatura("2026-12-25T12:00:00+00:00")
    assert d["mes"] == "dezembro"


def test_converter_data_sem_timezone_assume_utc():
    d = _converter_data_assinatura("2026-03-10T15:30:00")
    assert d["ano"] == "2026"
    assert d["mes"] == "março"


# ── resolver_variaveis_pdf ────────────────────────────────────────────────────


def _seed_com_profissional(conn):
    _seed(conn)
    conn.execute(
        "INSERT INTO profissional (usuario_id, ocupacao, especialidade, identidade) "
        "VALUES (1, 'Médico', 'Clínica Geral', 'CRM/SP 99')"
    )
    conn.execute("UPDATE pessoas SET cidade='São Paulo' WHERE id=1")
    conn.commit()


def _doc_assinado(doc_id, conn):
    svc.finalizar(doc_id, 1, conn)
    return dict(repo_doc.buscar_por_id(doc_id, conn))


def test_resolver_variaveis_pdf_contem_cabecalho(db_conn):
    _seed_com_profissional(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert "cabecalho_nome" in vars
    assert "cabecalho_endereco" in vars


def test_resolver_variaveis_pdf_nome_usuario_titlecase(db_conn):
    _seed_com_profissional(db_conn)
    db_conn.execute("UPDATE pessoas SET nome_completo='JOSE DE SOUZA' WHERE id=1")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_usuario"] == "Jose de Souza"


def test_resolver_variaveis_pdf_dados_profissional(db_conn):
    _seed_com_profissional(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["ocupacao_profissional"] == "Médico"
    assert vars["especialidade_profissional"] == "Clínica Geral"
    assert vars["identidade_profissional"] == "CRM/SP 99"


def test_resolver_variaveis_pdf_fallback_sem_profissional(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["ocupacao_profissional"] == ""
    assert vars["especialidade_profissional"] == ""
    assert vars["identidade_profissional"] == ""
    assert vars["assinatura_imagem"] == ""


def test_resolver_variaveis_pdf_assinatura_usa_rota_autenticada(db_conn):
    _seed_com_profissional(db_conn)
    db_conn.execute("UPDATE profissional SET assinatura_imagem = '1_rubrica_1.png' WHERE usuario_id = 1")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert 'src="/profissional/assinatura/1_rubrica_1.png"' in vars["assinatura_imagem"]


def test_resolver_variaveis_pdf_logomarca_pf_usa_rota_autenticada(db_conn):
    _seed_com_profissional(db_conn)
    db_conn.execute("UPDATE pessoas SET logomarca_foto = '1_pf_1.png' WHERE id = 1")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert 'src="/identity/configuracoes/perfil/logomarca/1_pf_1.png"' in vars["cabecalho_logomarca"]


def test_resolver_variaveis_pdf_nome_cidade(db_conn):
    _seed_com_profissional(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_cidade"] == "São Paulo"


def test_resolver_variaveis_pdf_datas_assinatura(db_conn):
    _seed_com_profissional(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["dia_assinatura"] != ""
    assert vars["mes_assinatura"] in (
        "janeiro",
        "fevereiro",
        "março",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    )
    assert len(vars["ano_assinatura"]) == 4


def test_resolver_variaveis_pdf_hash_e_numero(db_conn):
    _seed_com_profissional(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert re.fullmatch(r"[0-9a-f]{64}", vars["hash_assinatura"])
    assert re.fullmatch(r"\d{4}/\d{4}", vars["numero_documento"])


def test_resolver_variaveis_pdf_doc_sem_assinatura_datas_vazias(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = dict(repo_doc.buscar_por_id(doc_id, db_conn))  # rascunho — sem assinado_em
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["dia_assinatura"] == ""
    assert vars["mes_assinatura"] == ""
    assert vars["ano_assinatura"] == ""


# ── fonte_cabecalho persistida e propagada (migration 039) ──────────────────


def test_interpolar_modelo_devolve_fonte_pf_do_modelo(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pf")
    assert svc.interpolar_modelo(mid, 1, db_conn)["fonte_cabecalho"] == "pf"


def test_interpolar_modelo_devolve_fonte_pj_do_modelo(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pj")
    assert svc.interpolar_modelo(mid, 1, db_conn)["fonte_cabecalho"] == "pj"


def test_criar_documento_direto_default_auto(db_conn):
    _seed(db_conn)
    doc_id = svc.criar_documento("Título", "Conteúdo", 2, "", 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["fonte_cabecalho"] == "auto"


def test_criar_documento_fonte_invalida_lanca_erro(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="fonte_cabecalho"):
        svc.criar_documento("Título", "Conteúdo", 2, "", 1, db_conn, fonte_cabecalho="invalida")


def test_editar_documento_nao_altera_fonte(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pf")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.atualizar(doc_id, "Novo Título", "Novo conteúdo", 2, "", 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["fonte_cabecalho"] == "pf"


def test_atualizar_documento_altera_fonte_cabecalho(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pf")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.atualizar(doc_id, "Novo Título", "Novo conteúdo", 2, "", 1, db_conn, fonte_cabecalho="pj")
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["fonte_cabecalho"] == "pj"


def test_atualizar_documento_fonte_cabecalho_invalida_lanca_erro(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pf")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    with pytest.raises(ValueError, match="fonte_cabecalho"):
        svc.atualizar(doc_id, "Novo Título", "Novo conteúdo", 2, "", 1, db_conn, fonte_cabecalho="invalida")


# ── variáveis nome_pessoa / cpf_pessoa (Lote B) ──────────────────────────────


def test_resolver_variaveis_pdf_nome_pessoa_presente(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_pessoa"] == "Paciente"


def test_resolver_variaveis_pdf_cpf_pessoa_presente(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["cpf_pessoa"] != ""


def test_resolver_variaveis_pdf_cpf_pessoa_ausente_quando_vazio(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET cpf=NULL WHERE id=2")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["cpf_pessoa"] == ""


# ── endereço multi-linha _fmt_endereco_pdf (Lote B) ──────────────────────────

from app.services.documentos import _fmt_endereco_pdf  # noqa: E402 -- import localizado por Lote, ver comentário acima


def test_fmt_endereco_pdf_completo():
    dados = {
        "logradouro": "Rua das Flores",
        "numero": "10",
        "complemento": "Apto 2",
        "bairro": "Centro",
        "cidade": "São Paulo",
        "estado": "SP",
        "cep": "01310-100",
    }
    resultado = _fmt_endereco_pdf(dados)
    linhas = resultado.split("\n")
    assert len(linhas) == 2
    assert "Rua das Flores, 10 - Apto 2" in linhas[0]
    assert "Centro" in linhas[1]
    assert "São Paulo - SP" in linhas[1]
    assert "CEP: 01310-100" in linhas[1]


def test_fmt_endereco_pdf_sem_complemento():
    dados = {
        "logradouro": "Av. Brasil",
        "numero": "200",
        "cidade": "Rio de Janeiro",
        "estado": "RJ",
        "cep": "20040-020",
    }
    resultado = _fmt_endereco_pdf(dados)
    assert " - " not in resultado.split("\n")[0]  # sem " - " órfão
    assert "Av. Brasil, 200" in resultado


def test_fmt_endereco_pdf_vazio_retorna_string_vazia():
    assert _fmt_endereco_pdf({}) == ""


def test_resolver_variaveis_pdf_endereco_multilinhas(db_conn):
    _seed(db_conn)
    db_conn.execute(
        "UPDATE pessoas SET logradouro='Rua X', numero='1', cidade='Curitiba', estado='PR', cep='80010-000' WHERE id=1"
    )
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert "\n" in vars["cabecalho_endereco"]


# ── fonte_efetiva (Lote B) ────────────────────────────────────────────────────


def test_resolver_variaveis_pdf_fonte_efetiva_pf(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, fonte="pf")
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["fonte_efetiva"] == "pf"


# ── codigo_pessoa_juridica ────────────────────────────────────────────────────


def _vincular_pj(conn, usuario_id=1, codigo=None):
    pj_id = repo_pj.criar(
        {"usuario_id": usuario_id, "cnpj": "11222333000181", "nome_fantasia": "Clínica", "codigo": codigo},
        conn,
    )
    conn.commit()
    repo_pj.vincular(pj_id, usuario_id, conn)
    conn.commit()
    return pj_id


def test_resolver_cabecalho_codigo_pessoa_juridica_com_pj(db_conn):
    _seed(db_conn)
    _vincular_pj(db_conn, codigo="PJ001")
    dados = _resolver_cabecalho(1, "pj", db_conn)
    assert dados["codigo_pessoa_juridica"] == "PJ001"


def test_resolver_cabecalho_codigo_pessoa_juridica_pj_sem_codigo(db_conn):
    _seed(db_conn)
    _vincular_pj(db_conn, codigo=None)
    dados = _resolver_cabecalho(1, "pj", db_conn)
    assert dados["codigo_pessoa_juridica"] == ""


def test_resolver_cabecalho_logomarca_pj_usa_rota_autenticada(db_conn):
    _seed(db_conn)
    pj_id = _vincular_pj(db_conn, codigo="PJ001")
    repo_pj.atualizar_logomarca(pj_id, "pj_1.png", db_conn)
    db_conn.commit()
    dados = _resolver_cabecalho(1, "pj", db_conn)
    assert f'src="/pessoas-juridicas/{pj_id}/logomarca/pj_1.png"' in dados["cabecalho_logomarca"]


def test_resolver_cabecalho_codigo_pessoa_juridica_fonte_pf(db_conn):
    _seed(db_conn)
    _vincular_pj(db_conn, codigo="PJ001")
    dados = _resolver_cabecalho(1, "pf", db_conn)
    assert dados["codigo_pessoa_juridica"] == ""


def test_interpolar_modelo_substitui_codigo_pessoa_juridica(db_conn):
    _seed(db_conn)
    _vincular_pj(db_conn, codigo="PJ001")
    mid = _criar_modelo(db_conn, conteudo="Código: {{codigo_pessoa_juridica}}", fonte="pj")
    dados = svc.interpolar_modelo(mid, 1, db_conn)
    assert "Código: PJ001" in dados["html"]


def test_interpolar_modelo_codigo_pessoa_juridica_vazio_fonte_pf(db_conn):
    _seed(db_conn)
    _vincular_pj(db_conn, codigo="PJ001")
    mid = _criar_modelo(db_conn, conteudo="Código: {{codigo_pessoa_juridica}}", fonte="pf")
    dados = svc.interpolar_modelo(mid, 1, db_conn)
    assert "Código: " in dados["html"]
    assert "{{codigo_pessoa_juridica}}" not in dados["html"]


# ── usuario_id_profissional (D1: separar fonte institucional de fonte pessoal) ──


def _criar_usuario_profissional(conn, email, nome, ocupacao, especialidade, identidade):
    pessoa_id = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES (?, ?)", (nome, email)).lastrowid
    usuario_id = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, ?, 'h')", (pessoa_id, email)
    ).lastrowid
    conn.execute(
        "INSERT INTO profissional (usuario_id, ocupacao, especialidade, identidade) VALUES (?, ?, ?, ?)",
        (usuario_id, ocupacao, especialidade, identidade),
    )
    conn.commit()
    return usuario_id


def test_resolver_cabecalho_usuario_id_profissional_omitido_mantem_comportamento_atual(db_conn):
    _seed_com_profissional(db_conn)
    sem_param = _resolver_cabecalho(1, "pf", db_conn)
    com_none = _resolver_cabecalho(1, "pf", db_conn, usuario_id_profissional=None)
    assert sem_param == com_none


def test_resolver_cabecalho_usuario_id_profissional_separa_institucional_de_pessoal(db_conn):
    _seed_com_profissional(db_conn)
    prof_id = _criar_usuario_profissional(
        db_conn, "outro@p.com", "Outro Profissional", "Enfermeiro", "Obstetrícia", "COREN/SP 1"
    )
    dados = _resolver_cabecalho(1, "pf", db_conn, usuario_id_profissional=prof_id)
    assert dados["cabecalho_nome"] == "Clinico"
    assert dados["nome_usuario"] == "Outro Profissional"
    assert dados["ocupacao_profissional"] == "Enfermeiro"
    assert dados["especialidade_profissional"] == "Obstetrícia"
    assert dados["identidade_profissional"] == "COREN/SP 1"


def test_resolver_cabecalho_usuario_id_profissional_fonte_pf_sem_pj_usa_institucional(db_conn):
    _seed_com_profissional(db_conn)
    prof_id = _criar_usuario_profissional(
        db_conn, "outro2@p.com", "Fulano Beltrano", "Enfermeiro", "Obstetrícia", "COREN/SP 2"
    )
    dados = _resolver_cabecalho(1, "pf", db_conn, usuario_id_profissional=prof_id)
    assert dados["fonte_efetiva"] == "pf"
    assert dados["cabecalho_nome"] == "Clinico"


def test_resolver_cabecalho_impressao_usuario_id_profissional(db_conn):
    _seed_com_profissional(db_conn)
    prof_id = _criar_usuario_profissional(
        db_conn, "outro3@p.com", "Ciclana Souza", "Fisioterapeuta", "Ortopedia", "CREFITO 3"
    )
    dados = svc.resolver_cabecalho_impressao(1, "pf", db_conn, usuario_id_profissional=prof_id)
    assert dados["cabecalho_nome"] == "Clinico"
    assert dados["nome_usuario"] == "Ciclana Souza"
    assert dados["identidade_profissional"] == "CREFITO 3"


def test_resolver_variaveis_pdf_usuario_id_profissional(db_conn):
    _seed_com_profissional(db_conn)
    prof_id = _criar_usuario_profissional(
        db_conn, "outro4@p.com", "Beltrana Lima", "Psicóloga", "Clínica", "CRP 06/123"
    )
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn, usuario_id_profissional=prof_id)
    assert vars["cabecalho_nome"] == "Clinico"
    assert vars["nome_usuario"] == "Beltrana Lima"
    assert vars["ocupacao_profissional"] == "Psicóloga"
    assert vars["identidade_profissional"] == "CRP 06/123"


# ── interpolar_modelo — cabecalho institucional sempre do administrador (D2) ──


def test_interpolar_modelo_cabecalho_institucional_usa_administrador(db_conn):
    _seed(db_conn)
    _criar_administrador(db_conn, "admin2@c.com")  # pessoa "Admin Teste"
    mid = _criar_modelo(db_conn, conteudo="Nome: {{cabecalho_nome}}", fonte="pf")
    dados = svc.interpolar_modelo(mid, 1, db_conn)
    assert "Nome: Admin Teste" in dados["html"]


def test_interpolar_modelo_parte_profissional_continua_do_chamador(db_conn):
    _seed(db_conn)
    _criar_administrador(db_conn, "admin3@c.com")
    mid = _criar_modelo(db_conn, conteudo="Assinado por {{nome_usuario}}", fonte="pf")
    dados = svc.interpolar_modelo(mid, 1, db_conn)
    assert "Assinado por Clinico" in dados["html"]


def test_interpolar_modelo_sem_administrador_usa_chamador_como_fallback(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, conteudo="Nome: {{cabecalho_nome}}", fonte="pf")
    dados = svc.interpolar_modelo(mid, 1, db_conn)
    assert "Nome: Clinico" in dados["html"]


# ── _fmt_endereco_pessoa ──────────────────────────────────────────────────────

from app.services.documentos import _fmt_endereco_pessoa  # noqa: E402 -- import por Lote, ver comentário acima


def test_fmt_endereco_pessoa_completo():
    dados = {
        "logradouro": "Rua das Flores",
        "numero": "10",
        "complemento": "Apto 2",
        "bairro": "Centro",
        "cidade": "São Paulo",
        "estado": "SP",
        "cep": "01310-100",
    }
    resultado = _fmt_endereco_pessoa(dados)
    linhas = resultado.split("\n")
    assert linhas[0] == "Rua das Flores, 10 - Apto 2"
    assert linhas[1] == "Centro, São Paulo - SP, CEP: 01310-100"


def test_fmt_endereco_pessoa_parcial_sem_separadores_orfaos():
    dados = {"logradouro": "Av. Brasil", "cidade": "Rio de Janeiro"}
    resultado = _fmt_endereco_pessoa(dados)
    assert resultado == "Av. Brasil\nRio de Janeiro"
    assert ", " not in resultado.split("\n")[0]
    assert not resultado.split("\n")[1].startswith(",")


def test_fmt_endereco_pessoa_vazio_retorna_string_vazia():
    assert _fmt_endereco_pessoa({}) == ""


def test_fmt_endereco_pessoa_caixa_alta_normaliza_title_case():
    dados = {
        "logradouro": "RUA DAS FLORES",
        "numero": "10",
        "complemento": "APTO 2",
        "bairro": "CENTRO",
        "cidade": "SÃO PAULO",
        "estado": "SP",
        "cep": "01310-100",
    }
    resultado = _fmt_endereco_pessoa(dados)
    linhas = resultado.split("\n")
    assert linhas[0] == "Rua das Flores, 10 - Apto 2"
    assert linhas[1] == "Centro, São Paulo - SP, CEP: 01310-100"


def test_fmt_endereco_pessoa_minusculas_aplica_preposicoes():
    dados = {"logradouro": "av. brasil", "bairro": "centro", "cidade": "rio de janeiro", "estado": "RJ"}
    resultado = _fmt_endereco_pessoa(dados)
    linhas = resultado.split("\n")
    assert linhas[0] == "Av. Brasil"
    assert linhas[1] == "Centro, Rio de Janeiro - RJ"


# ── variáveis de pessoa em resolver_variaveis_pdf (item 1 do escopo) ─────────


def test_resolver_variaveis_pdf_endereco_pessoa_completo(db_conn):
    _seed(db_conn)
    db_conn.execute(
        "UPDATE pessoas SET logradouro='Rua X', numero='1', bairro='Bairro Y', "
        "cidade='Curitiba', estado='PR', cep='80010-000' WHERE id=2"
    )
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["endereco_pessoa"] == "Rua X, 1\nBairro Y, Curitiba - PR, CEP: 80010-000"


def test_resolver_variaveis_pdf_endereco_pessoa_caixa_alta(db_conn):
    _seed(db_conn)
    db_conn.execute(
        "UPDATE pessoas SET logradouro='RUA X', numero='1', bairro='BAIRRO Y', "
        "cidade='CURITIBA', estado='PR', cep='80010-000' WHERE id=2"
    )
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["endereco_pessoa"] == "Rua X, 1\nBairro Y, Curitiba - PR, CEP: 80010-000"


def test_resolver_variaveis_pdf_endereco_pessoa_ausente(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["endereco_pessoa"] == ""


@pytest.mark.parametrize("sexo,label", [("M", "Masculino"), ("F", "Feminino"), ("X", "Outro"), (None, "")])
def test_resolver_variaveis_pdf_sexo_pessoa(db_conn, sexo, label):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET sexo=? WHERE id=2", (sexo,))
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["sexo_pessoa"] == label


def test_resolver_variaveis_pdf_data_nascimento_e_idade_com_data(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET data_nascimento='1990-05-10' WHERE id=2")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["data_nascimento_pessoa"] == "10/05/1990"
    assert vars["idade_pessoa_calculada"].isdigit()


def test_resolver_variaveis_pdf_data_nascimento_e_idade_nulas(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["data_nascimento_pessoa"] == ""
    assert vars["idade_pessoa_calculada"] == ""


def test_resolver_variaveis_pdf_telefone_e_email_pessoa_preenchidos(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET telefone='11999998888' WHERE id=2")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["telefone_pessoa"] == "(11) 99999-8888"
    assert vars["email_pessoa"] == "p@p.com"


def test_resolver_variaveis_pdf_telefone_e_email_pessoa_vazios(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET telefone=NULL, email=NULL WHERE id=2")
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["telefone_pessoa"] == ""
    assert vars["email_pessoa"] == ""


# ── variáveis de responsável do paciente (item 2 do escopo) ──────────────────


def test_resolver_variaveis_pdf_responsavel_paciente_com_principal_ativo(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Resp Principal', '55555555555')")
    db_conn.commit()
    resp_pid = db_conn.execute("SELECT id FROM pessoas WHERE cpf='55555555555'").fetchone()[0]
    db_conn.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade, principal) "
        "VALUES (1, ?, 'mae', 1)",
        (resp_pid,),
    )
    db_conn.commit()
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_responsavel_paciente"] == "Resp Principal"
    assert vars["cpf_responsavel_paciente"] == "555.555.555-55"


def test_resolver_variaveis_pdf_responsavel_paciente_sem_responsavel(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_responsavel_paciente"] == ""
    assert vars["cpf_responsavel_paciente"] == ""


def test_resolver_variaveis_pdf_responsavel_pessoa_nao_e_paciente(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 1, 1, {}, db_conn)  # pessoa_id=1 ("Clinico"), não é paciente
    doc = _doc_assinado(doc_id, db_conn)
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_responsavel_paciente"] == ""
    assert vars["cpf_responsavel_paciente"] == ""


def test_resolver_variaveis_pdf_responsavel_documento_sem_pessoa_id(db_conn):
    # documentos.pessoa_id é NOT NULL no schema; cobre o curto-circuito defensivo
    # de resolver_variaveis_pdf para o caso de o dict `documento` não trazer pessoa_id.
    _seed(db_conn)
    doc = {
        "assinado_em": None,
        "hash_assinatura": "",
        "numero_documento": "",
        "titulo": "T",
        "conteudo": "c",
        "pessoa_id": None,
        "pessoa_nome": None,
        "pessoa_cpf": None,
    }
    vars = resolver_variaveis_pdf(1, "pf", doc, db_conn)
    assert vars["nome_responsavel_paciente"] == ""
    assert vars["cpf_responsavel_paciente"] == ""


def test_resolver_clinica_mensagem_usa_administrador_ativo_em_uma_linha(db_conn):
    _seed(db_conn)
    _criar_administrador(db_conn, "admin-wapp@c.com")
    db_conn.execute(
        "UPDATE pessoas SET logradouro = 'Rua A', numero = '10', bairro = 'Centro', "
        "cidade = 'Ribeirão Preto', estado = 'SP' WHERE nome_completo = 'Admin Teste'"
    )
    db_conn.commit()
    clinica = svc.resolver_clinica_mensagem(1, db_conn)
    assert clinica == {"nome": "Admin Teste", "endereco": "Rua A, 10 | Centro | Ribeirão Preto - SP"}


def test_resolver_clinica_mensagem_sem_administrador_usa_reserva(db_conn):
    _seed(db_conn)
    clinica = svc.resolver_clinica_mensagem(1, db_conn)
    assert clinica["nome"] == "Clinico"


# ── limpeza de HTML ao gravar ─────────────────────────────────────────────────

_HTML_PERIGOSO = '<p>Texto</p><img src="x" onerror="alert(1)">'


def _conteudo_gravado(conn, tabela, registro_id):
    conteudo = conn.execute(f"SELECT conteudo FROM {tabela} WHERE id=?", (registro_id,)).fetchone()["conteudo"]
    assert "onerror" not in conteudo
    assert "<p>Texto</p>" in conteudo


def test_criar_documento_limpa_html_perigoso(db_conn):
    _seed(db_conn)
    doc_id = svc.criar_documento("Título", _HTML_PERIGOSO, 2, "", 1, db_conn)
    _conteudo_gravado(db_conn, "documentos", doc_id)


def test_atualizar_documento_limpa_html_perigoso(db_conn):
    _seed(db_conn)
    doc_id = svc.criar_documento("Título", "<p>Original</p>", 2, "", 1, db_conn)
    svc.atualizar(doc_id, "Título", _HTML_PERIGOSO, 2, "", 1, db_conn)
    _conteudo_gravado(db_conn, "documentos", doc_id)


def test_criar_documento_de_modelo_limpa_html_perigoso(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, conteudo=_HTML_PERIGOSO)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    _conteudo_gravado(db_conn, "documentos", doc_id)


def test_criar_modelo_documento_limpa_html_perigoso(db_conn):
    _seed(db_conn)
    svc.criar_modelo("Modelo Sujo", "Desc", "laudo", _HTML_PERIGOSO, 1, db_conn)
    modelo_id = db_conn.execute("SELECT id FROM documento_modelos WHERE titulo='Modelo Sujo'").fetchone()["id"]
    _conteudo_gravado(db_conn, "documento_modelos", modelo_id)


def test_atualizar_modelo_documento_limpa_html_perigoso(db_conn):
    _seed(db_conn)
    mid = _criar_modelo(db_conn, conteudo="<p>Original</p>")
    svc.atualizar_modelo(mid, "Modelo Teste", "Desc", "laudo", _HTML_PERIGOSO, db_conn)
    _conteudo_gravado(db_conn, "documento_modelos", mid)


# ── documento importado (item 24.4, IMP-10) ──────────────────────────────────


def _criar_importado(conn) -> int:
    _seed(conn)
    doc_id = criar_documento_de_modelo(_criar_modelo(conn), 2, 1, {}, conn)
    conn.execute("UPDATE documentos SET importado = 1 WHERE id = ?", (doc_id,))
    conn.commit()
    return doc_id


def test_finalizar_documento_importado_rejeitado(db_conn):
    doc_id = _criar_importado(db_conn)
    with pytest.raises(ValueError, match="somente leitura"):
        svc.finalizar(doc_id, 1, db_conn)
    assert repo_doc.buscar_por_id(doc_id, db_conn)["status"] == "rascunho"


def test_atualizar_documento_importado_rejeitado(db_conn):
    doc_id = _criar_importado(db_conn)
    with pytest.raises(ValueError, match="somente leitura"):
        svc.atualizar(doc_id, "Novo", "<p>Novo</p>", 2, "atestado", 1, db_conn)


def test_remover_documento_importado_rejeitado(db_conn):
    doc_id = _criar_importado(db_conn)
    with pytest.raises(ValueError, match="somente leitura"):
        svc.remover(doc_id, 1, db_conn, "administrador")
    assert repo_doc.buscar_por_id(doc_id, db_conn) is not None


def test_criar_modelo_devolve_id(db_conn):
    _seed(db_conn)

    mid = svc.criar_modelo("Atestado X", "Desc", "atestado", "<p>Texto</p>", 1, db_conn)

    assert isinstance(mid, int)
    assert repo_doc.buscar_modelo_por_id(mid, db_conn)["titulo"] == "Atestado X"


def _auditorias(db_conn, doc_id, acao):
    return db_conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'documentos' AND entidade_id = ? AND acao = ?",
        (doc_id, acao),
    ).fetchone()[0]


def test_atualizar_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_por_id",
        db_conn,
        "UPDATE documentos SET status = 'finalizado' WHERE id = ?",
        (doc_id,),
    )
    with pytest.raises(ValueError, match="Apenas documentos em rascunho podem ser editados"):
        svc.atualizar(doc_id, "Editado", "<p>Texto novo</p>", 2, "", 1, db_conn)
    assert repo_doc.buscar_por_id(doc_id, db_conn)["titulo"] != "Editado"


def test_cancelar_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    updates = _auditorias(db_conn, doc_id, "UPDATE")
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_por_id",
        db_conn,
        "UPDATE documentos SET status = 'cancelado' WHERE id = ?",
        (doc_id,),
    )
    with pytest.raises(ValueError, match="Documento já está cancelado"):
        svc.cancelar(doc_id, 1, db_conn, "profissional")
    assert _auditorias(db_conn, doc_id, "UPDATE") == updates


def test_reabrir_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    svc.finalizar(doc_id, 1, db_conn)
    updates = _auditorias(db_conn, doc_id, "UPDATE")
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_por_id",
        db_conn,
        "UPDATE documentos SET status = 'cancelado' WHERE id = ?",
        (doc_id,),
    )
    with pytest.raises(ValueError, match="Reabrir só é permitido para documentos finalizados"):
        svc.reabrir(doc_id, 1, db_conn)
    assert repo_doc.buscar_por_id(doc_id, db_conn)["status"] == "cancelado"
    assert _auditorias(db_conn, doc_id, "UPDATE") == updates


def test_remover_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_por_id",
        db_conn,
        "UPDATE documentos SET status = 'finalizado' WHERE id = ?",
        (doc_id,),
    )
    with pytest.raises(ValueError, match="Só documento em rascunho pode ser removido"):
        svc.remover(doc_id, 1, db_conn, "profissional")
    assert repo_doc.buscar_por_id(doc_id, db_conn) is not None
    assert _auditorias(db_conn, doc_id, "DELETE") == 0


def test_remover_confere_de_novo_dentro_da_transacao_o_cancelado(db_conn, monkeypatch):
    _seed(db_conn)
    mid = _criar_modelo(db_conn)
    doc_id = criar_documento_de_modelo(mid, 2, 1, {}, db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_por_id",
        db_conn,
        "UPDATE documentos SET status = 'cancelado' WHERE id = ?",
        (doc_id,),
    )
    with pytest.raises(ValueError, match="Só documento em rascunho pode ser removido"):
        svc.remover(doc_id, 1, db_conn, "profissional")
    assert repo_doc.buscar_por_id(doc_id, db_conn) is not None
    assert _auditorias(db_conn, doc_id, "DELETE") == 0


def _pessoa_fica(conn) -> int:
    fica = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    conn.commit()
    return fica


def test_criar_documento_recusa_pessoa_mesclada(db_conn):
    _seed(db_conn)
    fica = _pessoa_fica(db_conn)
    db_conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db_conn.commit()
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.criar_documento("Título", "Conteúdo", 2, "", 1, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM documentos").fetchone()[0] == 0


def test_atualizar_documento_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    doc_id = svc.criar_documento("Título", "Conteúdo", 2, "", 1, db_conn)
    fica = _pessoa_fica(db_conn)
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_por_id", db_conn, sql, (fica,))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.atualizar(doc_id, "Editado", "Conteúdo", 2, "", 1, db_conn)
    assert repo_doc.buscar_por_id(doc_id, db_conn)["titulo"] == "Título"
