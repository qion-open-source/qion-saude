"""TC-041: criar_envio_documento — validações e caminho feliz."""

import json
from datetime import datetime

import pytest

from app.repositories import documentos as repo_doc
from app.repositories import documentos_arquivos as repo_arq
from app.services import mensageria as svc
from tests.services.concorrencia import outro_pedido_na_leitura

# ── helpers ───────────────────────────────────────────────────────────────────


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr. Teste', '00000000000', 'dr@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'h')")
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone)"
        " VALUES ('Paciente Teste', '11111111111', 'p@t.com', '+5511999990001')"
    )
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_doc_finalizado(conn) -> int:
    doc_id = repo_doc.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "x"},
        conn,
    )
    conn.execute(
        "UPDATE documentos SET status='finalizado', numero_documento='2026/0001',"
        " assinado=1, assinado_em=CURRENT_TIMESTAMP, assinado_por=1, hash_assinatura='abc'"
        " WHERE id=?",
        (doc_id,),
    )
    conn.commit()
    return doc_id


def _criar_doc_assinado(conn) -> int:
    doc_id = repo_doc.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo ICP", "tipos_compativeis": "", "conteudo": "y"},
        conn,
    )
    conn.execute(
        "UPDATE documentos SET status='assinado', numero_documento='2026/0002',"
        " assinado=1, assinado_em=CURRENT_TIMESTAMP, assinado_por=1, hash_assinatura='def'"
        " WHERE id=?",
        (doc_id,),
    )
    conn.commit()
    return doc_id


def _criar_doc_rascunho(conn) -> int:
    doc_id = repo_doc.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Rascunho", "tipos_compativeis": "", "conteudo": "z"},
        conn,
    )
    conn.commit()
    return doc_id


def _criar_arquivo(conn, doc_id: int, tipo: str) -> int:
    arq_id = repo_arq.criar(
        {"documento_id": doc_id, "tipo": tipo, "caminho": f"data/documentos/2/doc_{doc_id}_{tipo}.pdf"},
        conn,
    )
    conn.commit()
    return arq_id


def _criar_administrador(conn, email: str, nome: str) -> int:
    pessoa_id = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES (?, ?)", (nome, email)).lastrowid
    usuario_id = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'h', 'administrador')",
        (pessoa_id, email),
    ).lastrowid
    conn.commit()
    return usuario_id


def _criar_template_approved(conn) -> None:
    conn.execute(
        """
        INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('meta-001', 'envio_documento', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "HEADER"}, {"type": "BODY"}]', 'envio_documento')
        """
    )
    conn.commit()


# ── sucesso ───────────────────────────────────────────────────────────────────


def test_criar_envio_documento_finalizado_impressao(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    assert isinstance(msg_id, int) and msg_id > 0
    row = db_conn.execute("SELECT * FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["status"] == "pendente"
    assert row["tipo"] == "template"
    assert row["template_nome"] == "envio_documento"
    assert row["doc_arquivo_id"] == arq_id
    assert row["numero_destino"] == "+5511999990001"


def test_criar_envio_documento_registra_auditoria(db_conn):
    # BR5: criação de registro de envio é mutação de negócio — deve auditar.
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    log = db_conn.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'mensagem_fila' AND entidade_id = ?", (msg_id,)
    ).fetchone()
    assert log is not None and log["acao"] == "CREATE" and log["usuario_id"] == 1


def test_criar_envio_documento_assinado_icp(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_assinado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "assinado_icp")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    assert isinstance(msg_id, int) and msg_id > 0
    row = db_conn.execute("SELECT doc_arquivo_id FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["doc_arquivo_id"] == arq_id


# ── erros ─────────────────────────────────────────────────────────────────────


def test_criar_envio_documento_colaborador_de_outro_profissional_permitido(db_conn):
    from tests.conftest import criar_usuario_com_papel

    _seed(db_conn)
    colab_id = criar_usuario_com_papel(db_conn, "colaborador", "colab-envio@teste.com")
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, colab_id, db_conn, papel="colaborador")

    assert msg_id > 0


def test_criar_envio_documento_profissional_de_outro_rejeita(db_conn):
    from tests.conftest import criar_usuario_com_papel

    _seed(db_conn)
    outro_id = criar_usuario_com_papel(db_conn, "profissional", "outro-envio@teste.com")
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    with pytest.raises(ValueError, match="Acesso negado"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, outro_id, db_conn, papel="profissional")


def test_criar_envio_documento_rascunho_rejeita(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_rascunho(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    with pytest.raises(ValueError, match="deve estar finalizado ou assinado"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)


def test_criar_envio_documento_arquivo_outro_doc_rejeita(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    outro_doc_id = repo_doc.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Outro Laudo", "tipos_compativeis": "", "conteudo": "w"},
        db_conn,
    )
    db_conn.execute(
        "UPDATE documentos SET status='finalizado', numero_documento='2026/0002',"
        " assinado=1, assinado_em=CURRENT_TIMESTAMP, assinado_por=1, hash_assinatura='xyz'"
        " WHERE id=?",
        (outro_doc_id,),
    )
    db_conn.commit()
    arq_id_outro = _criar_arquivo(db_conn, outro_doc_id, "impressao")
    _criar_template_approved(db_conn)

    with pytest.raises(ValueError, match="não pertence ao documento"):
        svc.criar_envio_documento(doc_id, arq_id_outro, "envio_documento", None, 1, db_conn)


def test_criar_envio_documento_sem_telefone_rejeita(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pessoas SET telefone = NULL WHERE id = 2")
    db_conn.commit()
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    with pytest.raises(ValueError):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)


def test_criar_envio_documento_template_nao_approved_rejeita(db_conn):
    _seed(db_conn)
    db_conn.execute(
        """
        INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes)
        VALUES ('meta-002', 'envio_documento', 'pt_BR', 'UTILITY', 'PENDING', '[]')
        """
    )
    db_conn.commit()
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")

    with pytest.raises(ValueError, match="Nenhum modelo aprovado vinculado"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)


def test_criar_envio_documento_finalidade_invalida_rejeita(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    with pytest.raises(ValueError, match="Finalidade inválida"):
        svc.criar_envio_documento(doc_id, arq_id, "mensagem_livre", None, 1, db_conn)


# ── idempotência (T-06) ────────────────────────────────────────────────────────


def test_criar_envio_documento_reenvio_duplicado_rejeita(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    with pytest.raises(ValueError, match="já foi enviado ou está com envio em andamento"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    total = db_conn.execute("SELECT COUNT(*) FROM mensagem_fila WHERE doc_arquivo_id=?", (arq_id,)).fetchone()[0]
    assert total == 1


def test_criar_envio_documento_monta_4_parametros_e_grava_finalidade(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    row = db_conn.execute("SELECT template_params, finalidade FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["finalidade"] == "envio_documento"
    params = json.loads(row["template_params"])
    componentes = params["componentes"]
    header = next(c for c in componentes if c["type"] == "header")
    assert header["parameters"][0]["document"]["filename"] == "doc_2026-0001.pdf"
    body = next(c for c in componentes if c["type"] == "body")
    textos = [p["text"] for p in body["parameters"]]
    assert len(textos) == 4
    assert textos[0] == "Paciente Teste"
    assert textos[1] == "Laudo"
    assert textos[2] == "Dr. Teste"


def test_criar_envio_documento_cabecalho_usa_administrador(db_conn):
    _seed(db_conn)
    _criar_administrador(db_conn, "admin@c.com", "Clinica Central")
    doc_id = _criar_doc_finalizado(db_conn)  # dono = usuario 1 ("Dr. Teste")
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)

    row = db_conn.execute("SELECT template_params FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    params = json.loads(row["template_params"])
    body = next(c for c in params["componentes"] if c["type"] == "body")
    textos = [p["text"] for p in body["parameters"]]
    assert textos[3] == "Clinica Central"


def test_criar_envio_documento_reenvio_apos_cancelado_permitido(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)

    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    db_conn.execute("UPDATE mensagem_fila SET status='cancelado' WHERE id=?", (msg_id,))
    db_conn.commit()

    novo_msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    assert novo_msg_id != msg_id


def _pronto_para_envio(conn) -> tuple[int, int]:
    _seed(conn)
    _criar_template_approved(conn)
    doc_id = _criar_doc_finalizado(conn)
    return doc_id, _criar_arquivo(conn, doc_id, "impressao")


def _total_fila(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0]


def test_envio_confere_o_status_do_documento_dentro_da_transacao(db_conn, monkeypatch):
    doc_id, arq_id = _pronto_para_envio(db_conn)
    sql = "UPDATE documentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo_doc, "buscar_por_id", db_conn, sql, (doc_id,))
    with pytest.raises(ValueError, match="finalizado ou assinado"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    assert _total_fila(db_conn) == 0


def test_envio_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    doc_id, arq_id = _pronto_para_envio(db_conn)
    fica = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn.commit()
    sql = "UPDATE documentos SET pessoa_id = ? WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo_doc, "buscar_por_id", db_conn, sql, (fica, doc_id))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    assert _total_fila(db_conn) == 0


def test_envio_confere_o_arquivo_dentro_da_transacao(db_conn, monkeypatch):
    doc_id, arq_id = _pronto_para_envio(db_conn)
    sql = "DELETE FROM documentos_arquivos WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo_arq, "buscar_por_id", db_conn, sql, (arq_id,))
    with pytest.raises(ValueError, match="Arquivo não pertence"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    assert _total_fila(db_conn) == 0


def test_envio_confere_o_modelo_dentro_da_transacao(db_conn, monkeypatch):
    doc_id, arq_id = _pronto_para_envio(db_conn)
    sql = "UPDATE wapp_templates SET finalidade = NULL WHERE nome = 'envio_documento'"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_template_por_finalidade", db_conn, sql, ())
    with pytest.raises(ValueError, match="modelo da mensagem foi alterado"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", None, 1, db_conn)
    assert _total_fila(db_conn) == 0


# Item 1.122 do painel Achados de Uso: a data de envio do documento é conferida antes de gravar.


def test_criar_envio_documento_recusa_data_de_envio_invalida(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)
    with pytest.raises(ValueError, match="Data e hora inválidas no campo envio"):
        svc.criar_envio_documento(doc_id, arq_id, "envio_documento", "2030-02-30T10:00", 1, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


# Item 24.124: hora vazia, igual ou anterior à da submissão vira a hora da submissão; só a futura fica programada.


@pytest.mark.parametrize("enviada", [None, "2026-12-04T10:00", "2026-12-04T10:30"])
def test_criar_envio_documento_sem_hora_futura_sai_na_hora_da_submissao(db_conn, monkeypatch, enviada):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)
    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", enviada, 1, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:30:15"


def test_criar_envio_documento_com_hora_futura_fica_programado(db_conn, monkeypatch):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    _seed(db_conn)
    doc_id = _criar_doc_finalizado(db_conn)
    arq_id = _criar_arquivo(db_conn, doc_id, "impressao")
    _criar_template_approved(db_conn)
    msg_id = svc.criar_envio_documento(doc_id, arq_id, "envio_documento", "2026-12-04T10:31", 1, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:31"
