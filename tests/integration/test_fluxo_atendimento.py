"""
Testes de integração: fluxo completo agendamento → prontuário → assinatura.
Usam in-memory SQLite via fixtures de conftest.
"""

import pytest

_DADOS_BASE = {"tipo": "atendimento", "paciente_id": 1}


def _seed(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'07:00','22:00',30),(1,2,'07:00','22:00',30),(1,3,'07:00','22:00',30),
               (1,4,'07:00','22:00',30),(1,5,'07:00','22:00',30),(1,6,'07:00','22:00',30),(1,7,'07:00','22:00',30)
        """
    )
    db.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta')")
    db.commit()


def test_fluxo_completo_paciente_agendamento_prontuario_assinatura(db_conn):
    from app.services import atendimento as svc_ag
    from app.services import prontuarios as svc_pr

    _seed(db_conn)

    ag_id = svc_ag.agendar(
        usuario_id=1,
        dados={**_DADOS_BASE, "data_hora_inicio": "2026-12-01T10:00", "data_hora_fim": "2026-12-01T10:30"},
        servicos=[{"servico_id": 1, "quantidade": 1, "valor": 150.0}],
        conn=db_conn,
    )
    assert isinstance(ag_id, int)

    svc_ag.transicionar_status(ag_id, "confirmado", db_conn)
    svc_ag.transicionar_status(ag_id, "em_espera", db_conn)
    svc_ag.transicionar_status(ag_id, "em_atendimento", db_conn)

    pron_id = svc_pr.criar(
        agendamento_id=ag_id,
        usuario_id=1,
        conteudo="<p>Paciente estável.</p>",
        conn=db_conn,
    )
    assert isinstance(pron_id, int)

    svc_pr.assinar(pron_id, 1, db_conn)

    svc_ag.transicionar_status(ag_id, "concluido", db_conn)

    pron = db_conn.execute("SELECT assinado, hash_assinatura FROM prontuarios WHERE id=?", (pron_id,)).fetchone()
    assert pron["assinado"] == 1
    assert pron["hash_assinatura"] is not None


def test_cancelamento_libera_slot(db_conn):
    from app.services import atendimento as svc_ag

    _seed(db_conn)

    dados = {**_DADOS_BASE, "data_hora_inicio": "2026-12-02T09:00", "data_hora_fim": "2026-12-02T09:30"}
    ag_id = svc_ag.agendar(1, dados, [], db_conn)

    with pytest.raises(ValueError, match="Conflito"):
        svc_ag.agendar(1, dados, [], db_conn)

    svc_ag.transicionar_status(ag_id, "cancelado", db_conn)

    ag2_id = svc_ag.agendar(1, dados, [], db_conn)
    assert isinstance(ag2_id, int)


def test_reassinar_prontuario_bloqueado(db_conn):
    from app.services import atendimento as svc_ag
    from app.services import prontuarios as svc_pr

    _seed(db_conn)

    ag_id = svc_ag.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-12-03T08:00", "data_hora_fim": "2026-12-03T08:30"},
        [{"servico_id": 1, "quantidade": 1, "valor": 100.0}],
        db_conn,
    )
    svc_ag.transicionar_status(ag_id, "confirmado", db_conn)
    svc_ag.transicionar_status(ag_id, "em_espera", db_conn)
    svc_ag.transicionar_status(ag_id, "em_atendimento", db_conn)
    pron_id = svc_pr.criar(ag_id, 1, "<p>ok</p>", db_conn)
    svc_pr.assinar(pron_id, 1, db_conn)

    with pytest.raises(ValueError, match="assinado"):
        svc_pr.assinar(pron_id, 1, db_conn)
