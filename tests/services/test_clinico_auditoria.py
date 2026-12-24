from app.services import atendimento as svc_at
from app.services import calendario as svc_cal
from app.services import prontuarios as svc_pr

_DADOS_BASE = {"tipo": "atendimento", "paciente_id": 1}


def _setup(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'07:00','22:00',30),(1,2,'07:00','22:00',30),(1,3,'07:00','22:00',30),
               (1,4,'07:00','22:00',30),(1,5,'07:00','22:00',30),(1,6,'07:00','22:00',30),(1,7,'07:00','22:00',30)
        """
    )
    db.commit()


def _logs(conn, entidade, entidade_id=None):
    if entidade_id is not None:
        return conn.execute(
            "SELECT * FROM log_auditoria WHERE entidade = ? AND entidade_id = ? ORDER BY id",
            (entidade, entidade_id),
        ).fetchall()
    return conn.execute("SELECT * FROM log_auditoria WHERE entidade = ? ORDER BY id", (entidade,)).fetchall()


# ── agendamentos ──────────────────────────────────────────────────────────────


def test_agendar_gera_create_com_ator(db_conn):
    _setup(db_conn)
    ag_id = svc_at.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-10T09:00", "data_hora_fim": "2026-11-10T09:30"},
        [],
        db_conn,
        ator_usuario_id=1,
    )
    logs = _logs(db_conn, "agendamentos", ag_id)
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE" and logs[0]["usuario_id"] == 1


def test_transicionar_status_gera_update(db_conn):
    _setup(db_conn)
    ag_id = svc_at.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-12T09:00", "data_hora_fim": "2026-11-12T09:30"},
        [],
        db_conn,
    )
    svc_at.transicionar_status(ag_id, "confirmado", db_conn, ator_usuario_id=1)
    logs = [log for log in _logs(db_conn, "agendamentos", ag_id) if log["acao"] == "UPDATE"]
    assert len(logs) == 1


# ── prontuarios ───────────────────────────────────────────────────────────────


def _criar_agendamento_em_atendimento(db):
    ag_id = svc_at.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-14T09:00", "data_hora_fim": "2026-11-14T09:30"},
        [{"servico_id": _criar_servico(db), "quantidade": 1, "valor": 10.0}],
        db,
    )
    svc_at.transicionar_status(ag_id, "confirmado", db)
    svc_at.transicionar_status(ag_id, "em_espera", db)
    svc_at.transicionar_status(ag_id, "em_atendimento", db)
    return ag_id


def _criar_servico(db):
    cur = db.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('S1', 'Serviço 1', 1)")
    db.commit()
    return cur.lastrowid


def test_criar_prontuario_gera_create(db_conn):
    _setup(db_conn)
    ag_id = _criar_agendamento_em_atendimento(db_conn)
    pr_id = svc_pr.criar(ag_id, 1, "<p>Evolução do paciente</p>", db_conn)
    logs = _logs(db_conn, "prontuarios", pr_id)
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE"


def test_remover_prontuario_gera_delete_fisico_com_snapshot(db_conn):
    # Regressão do DELETE físico de remover_prontuario (repositories/prontuarios.py) — precisa manter
    # snapshot completo em dados_antes já que o registro deixa de existir na tabela.
    _setup(db_conn)
    ag_id = _criar_agendamento_em_atendimento(db_conn)
    pr_id = svc_pr.criar(ag_id, 1, "<p>Evolução do paciente</p>", db_conn)
    svc_pr.remover(pr_id, 1, db_conn)
    logs = _logs(db_conn, "prontuarios", pr_id)
    delete_logs = [log for log in logs if log["acao"] == "DELETE"]
    assert len(delete_logs) == 1
    assert delete_logs[0]["dados_depois"] is None
    assert delete_logs[0]["dados_antes"] is not None


# ── calendario ────────────────────────────────────────────────────────────────


def test_criar_evento_calendario_gera_create(db_conn):
    _setup(db_conn)
    evento_id = svc_cal.criar_evento(1, "Feriado Teste", "PONTUAL", None, "2026-12-25", db_conn)
    logs = _logs(db_conn, "calendario", evento_id)
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE"


def test_definir_ativo_calendario_gera_update(db_conn):
    _setup(db_conn)
    evento_id = svc_cal.criar_evento(1, "Feriado Teste 2", "PONTUAL", None, "2026-12-26", db_conn)
    svc_cal.definir_ativo(evento_id, False, db_conn, usuario_id=1)
    logs = [log for log in _logs(db_conn, "calendario", evento_id) if log["acao"] == "UPDATE"]
    assert len(logs) == 1
