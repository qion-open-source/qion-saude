import sqlite3

import pytest

from app.repositories import documentos as repo_doc
from app.repositories import documentos_arquivos as repo


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_doc(conn):
    return repo_doc.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "texto"},
        conn,
    )


# ── criar ────────────────────────────────────────────────────────────────────


def test_criar_retorna_id_valido(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    arq_id = repo.criar(
        {"documento_id": doc_id, "tipo": "impressao", "caminho": "data/documentos/2/doc_1.pdf"}, db_conn
    )
    assert isinstance(arq_id, int) and arq_id > 0


def test_criar_persiste_campos(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.criar(
        {"documento_id": doc_id, "tipo": "impressao", "caminho": "data/documentos/2/doc_1.pdf", "hash": "abc123"},
        db_conn,
    )
    row = repo.buscar_vigente_impressao(doc_id, db_conn)
    assert row["documento_id"] == doc_id
    assert row["tipo"] == "impressao"
    assert row["caminho"] == "data/documentos/2/doc_1.pdf"
    assert row["hash"] == "abc123"


def test_criar_tipo_invalido_levanta_erro(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    with pytest.raises(sqlite3.IntegrityError):
        repo.criar({"documento_id": doc_id, "tipo": "invalido", "caminho": "x"}, db_conn)
        db_conn.commit()


# ── buscar_vigente_impressao ──────────────────────────────────────────────────


def test_buscar_vigente_impressao_retorna_none_se_ausente(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    assert repo.buscar_vigente_impressao(doc_id, db_conn) is None


def test_buscar_vigente_impressao_retorna_mais_recente(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "antigo.pdf"}, db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "novo.pdf"}, db_conn)
    row = repo.buscar_vigente_impressao(doc_id, db_conn)
    assert row["caminho"] == "novo.pdf"


# ── remover_impressao ─────────────────────────────────────────────────────────


def test_remover_impressao_apaga_registros(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "doc.pdf"}, db_conn)
    repo.remover_impressao(doc_id, db_conn)
    assert repo.buscar_vigente_impressao(doc_id, db_conn) is None


def test_remover_impressao_nao_afeta_assinado_icp(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "doc.pdf"}, db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "assinado_icp", "caminho": "doc_icp.pdf"}, db_conn)
    repo.remover_impressao(doc_id, db_conn)
    icp = db_conn.execute(
        "SELECT id FROM documentos_arquivos WHERE documento_id=? AND tipo='assinado_icp'",
        (doc_id,),
    ).fetchone()
    assert icp is not None


def test_remover_impressao_sem_registro_e_noop(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.remover_impressao(doc_id, db_conn)  # não deve lançar exceção
    assert repo.buscar_vigente_impressao(doc_id, db_conn) is None


# ── buscar_vigente_icp / buscar_por_id ───────────────────────────────────────


def test_buscar_vigente_icp_retorna_none_se_ausente(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    assert repo.buscar_vigente_icp(doc_id, db_conn) is None


def test_buscar_vigente_icp_retorna_mais_recente(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "assinado_icp", "caminho": "antigo_icp.pdf"}, db_conn)
    repo.criar({"documento_id": doc_id, "tipo": "assinado_icp", "caminho": "novo_icp.pdf"}, db_conn)
    row = repo.buscar_vigente_icp(doc_id, db_conn)
    assert row["caminho"] == "novo_icp.pdf"


def test_buscar_por_id_encontrado(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    arq_id = repo.criar({"documento_id": doc_id, "tipo": "impressao", "caminho": "doc.pdf"}, db_conn)
    row = repo.buscar_por_id(arq_id, db_conn)
    assert row is not None
    assert row["caminho"] == "doc.pdf"


def test_buscar_por_id_nao_encontrado(db_conn):
    assert repo.buscar_por_id(99999, db_conn) is None
