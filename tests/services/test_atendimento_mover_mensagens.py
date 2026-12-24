"""Item 19.170: mudar só o fim do horário não reenvia a confirmação nem refaz o lembrete."""

from datetime import datetime

import pytest

from app.services import atendimento as svc


@pytest.fixture(autouse=True)
def _hoje_e_primeiro_de_novembro(monkeypatch):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 11, 1, 9, 0, 0))


def _setup(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Ana Paciente', '11111111111', 'q@q.com', '+5511988887777')"
    )
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    for dia in range(1, 8):
        db.execute(
            "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)"
            " VALUES (1, ?, '07:00', '22:00', 30)",
            (dia,),
        )
    for meta, nome, finalidade in (
        ("tpl-conf", "tpl_confirmacao", "confirmacao_agendamento"),
        ("tpl-lemb", "tpl_lembrete", "lembrete_consulta"),
    ):
        db.execute(
            "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)"
            " VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', ?, ?)",
            (meta, nome, '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}]', finalidade),
        )
    db.commit()
    return svc.agendar(
        1,
        {
            "tipo": "atendimento",
            "paciente_id": 1,
            "data_hora_inicio": "2026-11-10T09:00",
            "data_hora_fim": "2026-11-10T09:30",
        },
        [],
        db,
    )


def _fila(db) -> list[tuple]:
    return [tuple(r) for r in db.execute("SELECT id, finalidade, status FROM mensagem_fila ORDER BY id").fetchall()]


@pytest.mark.parametrize("inicio", ["2026-11-10T09:00", "2026-11-10T09:00:00"])
def test_mover_so_o_fim_mantem_as_mensagens(db_conn, inicio):
    ag_id = _setup(db_conn)
    antes = _fila(db_conn)
    assert [status for _, _, status in antes] == ["pendente", "pendente"]

    svc.mover(ag_id, inicio, "2026-11-10T10:00", db_conn)

    assert _fila(db_conn) == antes
    fim = db_conn.execute("SELECT data_hora_fim FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()[0]
    assert fim.startswith("2026-11-10T10:00")


def test_mover_o_inicio_refaz_as_mensagens(db_conn):
    ag_id = _setup(db_conn)

    svc.mover(ag_id, "2026-11-10T11:00", "2026-11-10T11:30", db_conn)

    assert [status for _, _, status in _fila(db_conn)] == ["cancelado", "cancelado", "pendente", "pendente"]
