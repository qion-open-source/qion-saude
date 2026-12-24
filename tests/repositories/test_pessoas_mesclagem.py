import pytest

from app.repositories import pessoas as repo
from app.services import pessoas_mesclagem as svc


def _pessoa(conn, nome) -> int:
    cur = conn.execute("INSERT INTO pessoas (nome_completo) VALUES (?)", (nome,))
    conn.commit()
    return cur.lastrowid


def _paciente(conn, pessoa_id) -> int:
    cur = conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    conn.commit()
    return cur.lastrowid


@pytest.fixture
def mesclados(db_conn_com_dados):
    conn = db_conn_com_dados
    fica, sai = _pessoa(conn, "ANA MESCLAGEM"), _pessoa(conn, "ANA MESCLAGEM SAI")
    paciente_fica, paciente_sai = _paciente(conn, fica), _paciente(conn, sai)
    svc.mesclar_pessoas(fica, sai, {}, 1, conn)
    return conn, fica, sai, paciente_fica, paciente_sai


@pytest.mark.parametrize("busca", [None, "mesclagem"])
def test_listas_de_pessoas_sem_o_cadastro_mesclado(mesclados, busca):
    conn, fica, sai, *_ = mesclados

    ids = [r["id"] for r in repo.listar_pessoas(busca, conn, limit=100)]

    assert fica in ids
    assert sai not in ids
    assert repo.contar_pessoas(busca, conn) == len(ids)


@pytest.mark.parametrize("busca", [None, "mesclagem"])
def test_listas_de_pacientes_sem_o_paciente_mesclado(mesclados, busca):
    conn, _, _, paciente_fica, paciente_sai = mesclados

    ids = [r["id"] for r in repo.listar_pacientes(busca, conn, limit=100)]

    assert paciente_fica in ids
    assert paciente_sai not in ids
    assert repo.contar_pacientes(busca, conn) == len(ids)
