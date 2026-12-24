import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.repositories import atendimento as repo_atendimento
from app.services import mensageria as svc_mensageria
from app.utils import agora
from app.whatsapp import scheduler


def _setup(db, com_identidade=False):
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Claudia Valerio de Souza', '00000000000', 'p@p.com')"
    )
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    if com_identidade:
        db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM 12345')")
    else:
        db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Ana Paciente', '11111111111', 'q@q.com', '+5511988887777')"
    )
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-lemb', 'tpl_lembrete', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}, {"type": "BUTTONS"}]',
                'lembrete_consulta')
        """
    )
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511988887777', 1, 'manual')"
    )
    db.commit()


def _criar_agendamento_amanha(db) -> int:
    amanha = (agora().date() + timedelta(days=1)).isoformat()
    inicio = f"{amanha}T09:00:00"
    fim = f"{amanha}T09:30:00"
    cur = db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, 'atendimento', ?, ?, 'agendado')
        """,
        (inicio, fim),
    )
    db.commit()
    return cur.lastrowid


@pytest.mark.asyncio
async def test_enfileirar_lembretes_monta_4_parametros_e_grava_finalidade(db_conn):
    _setup(db_conn, com_identidade=True)
    ag_id = _criar_agendamento_amanha(db_conn)

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)
    assert n == 1

    row = db_conn.execute("SELECT template_nome, template_params, finalidade FROM mensagem_fila").fetchone()
    assert row["template_nome"] == "tpl_lembrete"
    assert row["finalidade"] == "lembrete_consulta"

    params = json.loads(row["template_params"])
    assert params["agendamento_id"] == ag_id
    body = next(c for c in params["componentes"] if c["type"] == "body")
    textos = [p["text"] for p in body["parameters"]]
    assert len(textos) == 4
    assert textos[0] == "Ana Paciente"
    assert textos[2] == "Claudia Souza — CRM 12345"


@pytest.mark.asyncio
async def test_sem_template_configurado_nao_enfileira(db_conn):
    _setup(db_conn)
    db_conn.execute("DELETE FROM wapp_templates")
    db_conn.commit()
    _criar_agendamento_amanha(db_conn)

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)
    assert n == 0


@pytest.mark.asyncio
async def test_sem_optin_nao_enfileira(db_conn):
    _setup(db_conn)
    db_conn.execute("DELETE FROM wapp_optin")
    db_conn.commit()
    _criar_agendamento_amanha(db_conn)

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)
    assert n == 0


@pytest.mark.asyncio
async def test_lembrete_usa_calculo_compartilhado_com_atendimento(db_conn, monkeypatch):
    _setup(db_conn)
    _criar_agendamento_amanha(db_conn)

    sentinela = "2099-01-01T12:01:00"
    monkeypatch.setattr(
        "app.services.atendimento._calcular_agendado_para_lembrete",
        lambda data_hora_inicio, conn: sentinela,
    )

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)
    assert n == 1

    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila").fetchone()
    assert row["agendado_para"] == sentinela


@pytest.mark.asyncio
async def test_lembrete_endereco_usa_administrador_ativo_em_uma_linha(db_conn):
    _setup(db_conn)
    db_conn.execute("UPDATE pessoas SET logradouro = 'Rua do Profissional' WHERE id = 1")
    pessoa_id = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, email, logradouro, bairro) "
        "VALUES ('Admin Clinica', 'admin@c.com', 'Rua do Administrador', 'Centro')"
    ).lastrowid
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'admin@c.com', 'h', 'administrador')",
        (pessoa_id,),
    )
    db_conn.commit()
    _criar_agendamento_amanha(db_conn)

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)
    assert n == 1

    row = db_conn.execute("SELECT template_params FROM mensagem_fila").fetchone()
    body = next(c for c in json.loads(row["template_params"])["componentes"] if c["type"] == "body")
    assert body["parameters"][3]["text"] == "Rua do Administrador | Centro"


@pytest.mark.asyncio
async def test_amanha_vem_da_hora_do_app_e_nao_do_utc(db_conn, monkeypatch):
    _setup(db_conn)
    db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, 'atendimento', '2026-10-30T09:00:00', '2026-10-30T09:30:00', 'agendado')
        """
    )
    db_conn.commit()
    monkeypatch.setattr(scheduler, "agora", lambda: datetime(2026, 10, 29, 22, 30))

    n = await scheduler.enfileirar_lembretes_dia_seguinte(db_conn)

    assert n == 1


# ── item 1.36: lembrete inserido em transação explícita, com o agendamento relido ─


async def test_enfileirar_lembretes_grava_so_em_transacao_explicita(db_conn):
    _setup(db_conn)
    _criar_agendamento_amanha(db_conn)
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 1

    db_conn.set_trace_callback(None)
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


async def test_agendamento_cancelado_durante_a_montagem_nao_recebe_lembrete(db_conn, monkeypatch):
    _setup(db_conn)
    ag_id = _criar_agendamento_amanha(db_conn)
    original = scheduler.svc_documentos.resolver_clinica_mensagem

    def _cancelar_e_resolver(usuario_id, conn):
        db_conn.execute("UPDATE agendamentos SET status = 'cancelado' WHERE id = ?", (ag_id,))
        db_conn.commit()
        return original(usuario_id, conn)

    monkeypatch.setattr(scheduler.svc_documentos, "resolver_clinica_mensagem", _cancelar_e_resolver)

    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 0
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


# Item 12.2: a rodada dos lembretes é às 8h do mesmo dia ou, se já passou, do dia seguinte.
@pytest.mark.parametrize(
    ("instante", "esperado"),
    [
        (datetime(2026, 11, 30, 7, 59, 59), datetime(2026, 11, 30, 8, 0)),
        (datetime(2026, 11, 30, 8, 0), datetime(2026, 12, 1, 8, 0)),
        (datetime(2026, 11, 30, 8, 0, 0, 1), datetime(2026, 12, 1, 8, 0)),
        (datetime(2026, 12, 31, 23, 30), datetime(2027, 1, 1, 8, 0)),
    ],
)
def test_proximo_horario_lembretes(instante, esperado):
    assert scheduler.proximo_horario_lembretes(instante) == esperado


async def test_iniciar_scheduler_espera_ate_o_proximo_horario(monkeypatch):
    monkeypatch.setattr(scheduler, "agora", lambda: datetime(2026, 11, 30, 7, 30))
    dormir = AsyncMock(side_effect=asyncio.CancelledError())
    monkeypatch.setattr(scheduler.asyncio, "sleep", dormir)
    with pytest.raises(asyncio.CancelledError):
        await scheduler.iniciar_scheduler()
    dormir.assert_awaited_once_with(1800.0)


# ── Item 25.2: lembrete cancelado à mão não volta ─────────────────────────────


async def test_lembrete_cancelado_na_fila_nao_volta_as_8h(db_conn):
    _setup(db_conn)
    _criar_agendamento_amanha(db_conn)
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 1
    svc_mensageria.cancelar(1, db_conn, 1)
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 0


async def test_lembrete_cancelado_pela_situacao_do_atendimento_volta(db_conn):
    _setup(db_conn)
    ag_id = _criar_agendamento_amanha(db_conn)
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 1
    repo_atendimento.cancelar_mensagens_agendamento(ag_id, db_conn)
    db_conn.commit()
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 1


async def test_modelo_com_outro_nome_nao_repete_o_lembrete(db_conn):
    _setup(db_conn)
    _criar_agendamento_amanha(db_conn)
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 1
    db_conn.execute("UPDATE wapp_templates SET nome = 'tpl_lembrete_v2'")
    db_conn.commit()
    assert await scheduler.enfileirar_lembretes_dia_seguinte(db_conn) == 0
