from unittest.mock import AsyncMock, MagicMock, Mock

from app.repositories import implantacao as repo_impl
from app.services.implantacao import gate


def test_gate_ativo_false_sem_nenhum_lote(db_conn):
    assert gate.gate_ativo(db_conn) is False


def test_gate_ativo_false_com_lote_dry_run_em_andamento(db_conn):
    repo_impl.criar_lote("dry_run", "hash-teste-gate", db_conn)
    db_conn.commit()
    assert gate.gate_ativo(db_conn) is False


def test_gate_ativo_true_com_lote_executar_em_andamento(db_conn):
    repo_impl.criar_lote("executar", "hash-teste-gate", db_conn)
    db_conn.commit()
    assert gate.gate_ativo(db_conn) is True


def test_gate_ativo_false_com_lote_executar_concluido(db_conn):
    lote_id = repo_impl.criar_lote("executar", "hash-teste-gate", db_conn)
    repo_impl.finalizar_lote(lote_id, "concluido", None, db_conn)
    db_conn.commit()
    assert gate.gate_ativo(db_conn) is False


async def test_aguardar_gate_livre_retorna_na_hora_se_gate_inativo(monkeypatch):
    monkeypatch.setattr(gate, "gate_ativo", lambda conn: False)
    monkeypatch.setattr(gate, "get_connection", lambda: MagicMock())
    sleep_mock = AsyncMock()
    monkeypatch.setattr(gate.asyncio, "sleep", sleep_mock)

    await gate.aguardar_gate_livre()

    sleep_mock.assert_not_called()


async def test_aguardar_gate_livre_espera_ate_gate_ficar_inativo(monkeypatch):
    monkeypatch.setattr(gate, "gate_ativo", Mock(side_effect=[True, True, False]))
    monkeypatch.setattr(gate, "get_connection", lambda: MagicMock())
    sleep_mock = AsyncMock()
    monkeypatch.setattr(gate.asyncio, "sleep", sleep_mock)

    await gate.aguardar_gate_livre()

    assert sleep_mock.call_count == 2
