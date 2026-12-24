"""
Testes de integração E2E: paciente → agendamento → documento → assinatura.
Usam in-memory SQLite via fixtures de conftest.
"""

import pytest

from tests.conftest import criar_documento_de_modelo


def _seed(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'07:00','22:00',30),(1,2,'07:00','22:00',30),(1,3,'07:00','22:00',30),
               (1,4,'07:00','22:00',30),(1,5,'07:00','22:00',30),(1,6,'07:00','22:00',30),(1,7,'07:00','22:00',30)
        """
    )
    db.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta')")
    db.commit()


# ── fluxo completo paciente → documento assinado ──────────────────────────────


def test_fluxo_criar_paciente_gerar_documento_assinar(db_conn):
    from app.repositories import documentos as repo_doc
    from app.services import documentos as svc_doc
    from app.services import pessoas as svc_pessoas

    _seed(db_conn)

    # 1. Cria paciente
    paciente_id = svc_pessoas.criar_paciente_completo(
        {
            "nome_completo": "Maria Souza",
            "data_nascimento": "1990-01-15",
            "sexo": "F",
            "cpf": "52998224725",
        },
        None,
        db_conn,
    )
    assert isinstance(paciente_id, int)

    paciente = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id=?", (paciente_id,)).fetchone()

    # 2. Cria modelo e gera documento
    modelo_id = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "Paciente: {{nome}}"},
        db_conn,
    )
    db_conn.execute("UPDATE documento_modelos SET fonte_cabecalho='pf' WHERE id=?", (modelo_id,))
    db_conn.commit()

    doc_id = criar_documento_de_modelo(modelo_id, paciente["pessoa_id"], 1, {"nome": "Maria Souza"}, db_conn)
    assert isinstance(doc_id, int)

    # 3. Assina o documento
    svc_doc.finalizar(doc_id, 1, db_conn)
    doc = repo_doc.buscar_por_id(doc_id, db_conn)
    assert doc["status"] == "finalizado"
    assert doc["hash_assinatura"] is not None


# ── paciente com responsável ──────────────────────────────────────────────────


def test_fluxo_paciente_com_responsavel_principal(db_conn):
    from app.services import pessoas as svc_pessoas

    _seed(db_conn)

    # Cria responsável como pessoa standalone
    pessoa_resp_id = svc_pessoas.criar_pessoa_standalone(
        {"nome_completo": "Mãe de Maria", "cpf": "11144477735", "data_nascimento": "1980-05-20", "sexo": "F"},
        db_conn,
    )

    paciente_id = svc_pessoas.criar_paciente_completo(
        {"nome_completo": "Filho Menor", "data_nascimento": "2015-03-10", "sexo": "M"},
        None,
        db_conn,
    )

    rel_id = svc_pessoas.vincular_responsavel(paciente_id, pessoa_resp_id, "mae", db_conn)

    row = db_conn.execute("SELECT principal FROM paciente_responsaveis WHERE id=?", (rel_id,)).fetchone()
    assert row["principal"] == 1


# ── cancelamento de documento bloqueia reassinatura ───────────────────────────


def test_documento_cancelado_nao_pode_ser_assinado(db_conn):
    from app.repositories import documentos as repo_doc
    from app.services import documentos as svc_doc

    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'p@p.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='11111111111'").fetchone()["id"]

    modelo_id = repo_doc.criar_modelo(
        {"criado_por": 1, "titulo": "T", "tipos_compativeis": "", "conteudo": "X"},
        db_conn,
    )
    db_conn.execute("UPDATE documento_modelos SET fonte_cabecalho='pf' WHERE id=?", (modelo_id,))
    db_conn.commit()

    doc_id = criar_documento_de_modelo(modelo_id, pessoa_id, 1, {}, db_conn)
    svc_doc.finalizar(doc_id, 1, db_conn)
    svc_doc.cancelar(doc_id, 1, db_conn, "profissional")

    with pytest.raises(ValueError, match="cancelado"):
        svc_doc.finalizar(doc_id, 1, db_conn)


# ── cancelamento de agendamento libera slot para novo agendamento ─────────────


def test_cancelamento_agendamento_e_novo_documento(db_conn):
    from app.services import atendimento as svc_ag

    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'p@p.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()

    dados = {
        "tipo": "atendimento",
        "paciente_id": 1,
        "data_hora_inicio": "2026-12-10T09:00",
        "data_hora_fim": "2026-12-10T09:30",
    }

    ag1 = svc_ag.agendar(1, dados, [], db_conn)
    svc_ag.transicionar_status(ag1, "cancelado", db_conn)

    # após cancelamento, novo agendamento no mesmo slot deve funcionar
    ag2 = svc_ag.agendar(1, dados, [], db_conn)
    assert isinstance(ag2, int)


# ── paciente não pode ter prontuário sem agendamento (integridade FK) ─────────


def test_prontuario_requer_agendamento_valido(db_conn):
    from app.services import prontuarios as svc_pr

    _seed(db_conn)

    with pytest.raises(ValueError):
        svc_pr.criar(
            agendamento_id=99999,  # não existe
            usuario_id=1,
            conteudo="<p>teste</p>",
            conn=db_conn,
        )
