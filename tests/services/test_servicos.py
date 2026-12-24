import json

import pytest

from app.repositories import servicos as repo
from app.services import servicos as svc


def test_criar_persiste_valor_unitario(db_conn):
    sid = svc.criar("S001", "Consulta", db_conn, valor_unitario=150.5)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 150.5


def test_criar_sem_valor_grava_zero(db_conn):
    sid = svc.criar("S002", "Consulta", db_conn)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 0


def test_criar_valor_negativo_rejeitado(db_conn):
    with pytest.raises(ValueError, match="maior ou igual a zero"):
        svc.criar("S003", "Consulta", db_conn, valor_unitario=-10)
    assert repo.buscar_servico_por_codigo("S003", db_conn) is None


def test_criar_arredonda_valor_para_duas_casas(db_conn):
    sid = svc.criar("S004", "Consulta", db_conn, valor_unitario=10.999)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 11.0


def test_atualizar_persiste_valor_e_registra_diff_na_auditoria(db_conn):
    sid = svc.criar("S005", "Consulta", db_conn, valor_unitario=50.0)
    svc.atualizar(sid, "S005", "Consulta", db_conn, valor_unitario=80.0)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 80.0

    log = db_conn.execute(
        "SELECT dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade='servicos' AND entidade_id=? AND acao='UPDATE' ORDER BY id DESC LIMIT 1",
        (sid,),
    ).fetchone()
    assert log is not None
    antes = json.loads(log["dados_antes"])
    depois = json.loads(log["dados_depois"])
    assert antes["valor_unitario"] == 50.0
    assert depois["valor_unitario"] == 80.0


def test_atualizar_valor_negativo_rejeitado(db_conn):
    sid = svc.criar("S006", "Consulta", db_conn, valor_unitario=10.0)
    with pytest.raises(ValueError, match="maior ou igual a zero"):
        svc.atualizar(sid, "S006", "Consulta", db_conn, valor_unitario=-1)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 10.0  # inalterado
