import json

import pytest

from app import marca
from app.settings import settings
from tests.conftest import criar_usuario_com_papel


@pytest.fixture(autouse=True)
def _nome_isolado(monkeypatch):
    monkeypatch.setattr(marca, "_TELA", {"nome": None}, raising=False)
    monkeypatch.setattr(settings, "marca_nome", "Clínica Aurora")


def _gravado(conn):
    return conn.execute("SELECT nome FROM marca_config WHERE id = 1").fetchone()[0]


def _auditoria(conn):
    linhas = conn.execute(
        "SELECT acao, usuario_id, dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade = 'marca_config' ORDER BY id"
    ).fetchall()
    return [(r[0], r[1], json.loads(r[2]), json.loads(r[3])) for r in linhas]


def _admin(conn):
    return criar_usuario_com_papel(conn, "administrador", "adm1816@teste.com")


def test_sem_nome_gravado_vale_o_da_instalacao(db_conn):
    from app.services import identidade_sistema

    identidade_sistema.carregar(db_conn)

    assert identidade_sistema.nome_gravado(db_conn) is None
    assert marca.nome_sistema() == "Clínica Aurora"


def test_salvar_grava_o_nome_limpo_registra_e_vale_na_hora(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.alterar_nome("  Clínica   Sol ", uid, db_conn)

    assert _gravado(db_conn) == "Clínica Sol"
    assert marca.nome_sistema() == "Clínica Sol"
    assert _auditoria(db_conn) == [("UPDATE", uid, {"nome": None}, {"nome": "Clínica Sol"})]


def test_restaurar_volta_para_o_nome_da_instalacao(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.alterar_nome("Clínica Sol", uid, db_conn)
    identidade_sistema.alterar_nome(None, uid, db_conn)

    assert _gravado(db_conn) is None
    assert marca.nome_sistema() == "Clínica Aurora"
    assert _auditoria(db_conn)[-1] == ("UPDATE", uid, {"nome": "Clínica Sol"}, {"nome": None})


def test_nome_invalido_recusa_sem_gravar(db_conn):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="de 2 a 20 caracteres"):
        identidade_sistema.alterar_nome("X", _admin(db_conn), db_conn)

    assert _gravado(db_conn) is None
    assert _auditoria(db_conn) == []
    assert marca.nome_sistema() == "Clínica Aurora"


def test_salvar_o_mesmo_nome_nao_registra_de_novo(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.alterar_nome("Clínica Sol", uid, db_conn)
    identidade_sistema.alterar_nome("Clínica  Sol", uid, db_conn)

    assert len(_auditoria(db_conn)) == 1


def test_carregar_le_o_nome_gravado(db_conn):
    from app.services import identidade_sistema

    db_conn.execute("UPDATE marca_config SET nome = 'Clínica Lua' WHERE id = 1")
    db_conn.commit()
    identidade_sistema.carregar(db_conn)

    assert marca.nome_sistema() == "Clínica Lua"
