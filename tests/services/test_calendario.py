import pytest

from app.services import atendimento as svc_atend
from app.services import calendario as svc


def _setup_usuario(db) -> None:
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'07:00','22:00',30),(1,2,'07:00','22:00',30),(1,3,'07:00','22:00',30),
               (1,4,'07:00','22:00',30),(1,5,'07:00','22:00',30),(1,6,'07:00','22:00',30),(1,7,'07:00','22:00',30)
        """
    )
    db.commit()


# ── criar_evento ──────────────────────────────────────────────────────────────


def test_criar_evento_pontual_valido(db_conn):
    _setup_usuario(db_conn)
    eid = svc.criar_evento(1, "Feriado", "PONTUAL", None, "2026-09-07", db_conn)
    assert isinstance(eid, int)


def test_criar_evento_fixo_valido(db_conn):
    _setup_usuario(db_conn)
    eid = svc.criar_evento(1, "Natal", "FIXO", "12-25", None, db_conn)
    assert isinstance(eid, int)


def test_criar_evento_movel_valido(db_conn):
    _setup_usuario(db_conn)
    eid = svc.criar_evento(1, "Corpus Christi", "MOVEL", "PASCOA+60", None, db_conn)
    assert isinstance(eid, int)


def test_criar_evento_titulo_vazio_rejeita(db_conn):
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="Título"):
        svc.criar_evento(1, "  ", "PONTUAL", None, "2026-09-07", db_conn)


def test_criar_evento_tipo_invalido_rejeita(db_conn):
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="Valor inválido no campo tipo"):
        svc.criar_evento(1, "X", "ANIVERSARIO", None, None, db_conn)


def test_criar_evento_pontual_sem_data(db_conn):
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="PONTUAL requer data_programada"):
        svc.criar_evento(1, "Feriado", "PONTUAL", None, None, db_conn)


def test_criar_evento_fixo_padrao_invalido(db_conn):
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="FIXO requer padrao"):
        svc.criar_evento(1, "Feriado", "FIXO", "13-01", None, db_conn)


def test_criar_evento_fixo_com_dia_que_nao_existe(db_conn):
    # Item 24.15: a tela também recusava só o desenho MM-DD; 04-31 nunca aparecia no calendário.
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="FIXO requer padrao"):
        svc.criar_evento(1, "Feriado", "FIXO", "04-31", None, db_conn)


def test_criar_evento_movel_formula_invalida(db_conn):
    _setup_usuario(db_conn)
    with pytest.raises(ValueError, match="MOVEL requer padrao"):
        svc.criar_evento(1, "Carnaval", "MOVEL", "CARNAVAL", None, db_conn)


# ── atualizar ─────────────────────────────────────────────────────────────────


def test_atualizar_evento_valido(db_conn):
    _setup_usuario(db_conn)
    eid = svc.criar_evento(1, "Original", "PONTUAL", None, "2026-08-01", db_conn)
    svc.atualizar(eid, "Atualizado", "PONTUAL", None, "2026-08-02", db_conn)
    from app.repositories import calendario as repo

    row = repo.buscar_por_id(eid, db_conn)
    assert row["titulo"] == "Atualizado"
    assert row["data_programada"] == "2026-08-02"


# ── integração: data bloqueada impede agendamento ────────────────────────────


def test_data_bloqueada_impede_agendamento(db_conn):
    """Evento pontual criado bloqueia agendamento na mesma data."""
    _setup_usuario(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()

    from app.repositories import calendario as repo

    svc.criar_evento(1, "Recesso", "PONTUAL", None, "2026-11-20", db_conn)
    repo._invalidar_cache()

    with pytest.raises(ValueError, match="bloqueada"):
        svc_atend.agendar(
            1,
            {
                "tipo": "atendimento",
                "paciente_id": 1,
                "data_hora_inicio": "2026-11-20T09:00",
                "data_hora_fim": "2026-11-20T09:30",
            },
            [],
            db_conn,
        )


# Item 1.122 do painel Achados de Uso: a data do evento pontual é conferida, não só o desenho AAAA-MM-DD.


def test_criar_evento_pontual_recusa_data_inexistente(db_conn):
    _setup_usuario(db_conn)
    antes = db_conn.execute("SELECT COUNT(*) FROM calendario").fetchone()[0]
    with pytest.raises(ValueError, match="Data inválida no campo data do evento"):
        svc.criar_evento(1, "Feriado", "PONTUAL", None, "2026-13-45", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM calendario").fetchone()[0] == antes


def test_atualizar_evento_pontual_recusa_data_inexistente(db_conn):
    _setup_usuario(db_conn)
    eid = svc.criar_evento(1, "Feriado", "PONTUAL", None, "2026-09-07", db_conn)
    with pytest.raises(ValueError, match="Data inválida no campo data do evento"):
        svc.atualizar(eid, "Feriado", "PONTUAL", None, "2026-02-30", db_conn)
    row = db_conn.execute("SELECT data_programada FROM calendario WHERE id = ?", (eid,)).fetchone()
    assert row["data_programada"] == "2026-09-07"
