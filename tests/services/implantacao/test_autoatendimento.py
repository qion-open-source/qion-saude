import json

import pytest

from tests.conftest import criar_usuario_com_papel


def _gravado(conn):
    return conn.execute("SELECT autoatendimento_habilitado FROM implantacao_config WHERE id = 1").fetchone()[0]


def _auditoria(conn):
    linhas = conn.execute(
        "SELECT acao, usuario_id, dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade = 'implantacao_config' ORDER BY id"
    ).fetchall()
    return [(r[0], r[1], json.loads(r[2]), json.loads(r[3])) for r in linhas]


def _admin(conn):
    return criar_usuario_com_papel(conn, "administrador", "adm24044@teste.com")


def test_comeca_desligada(db_conn):
    from app.services.implantacao import autoatendimento

    assert autoatendimento.habilitado(db_conn) is False


def test_ligar_e_desligar_gravam_e_registram_na_auditoria(db_conn):
    from app.services.implantacao import autoatendimento

    uid = _admin(db_conn)
    autoatendimento.alterar(True, uid, db_conn)
    assert autoatendimento.habilitado(db_conn) is True
    autoatendimento.alterar(False, uid, db_conn)

    assert _gravado(db_conn) == 0
    assert _auditoria(db_conn) == [
        ("UPDATE", uid, {"autoatendimento_habilitado": 0}, {"autoatendimento_habilitado": 1}),
        ("UPDATE", uid, {"autoatendimento_habilitado": 1}, {"autoatendimento_habilitado": 0}),
    ]


def test_pedir_o_estado_atual_nao_registra_nada(db_conn):
    from app.services.implantacao import autoatendimento

    autoatendimento.alterar(False, _admin(db_conn), db_conn)

    assert _gravado(db_conn) == 0
    assert _auditoria(db_conn) == []


def test_nao_desliga_com_importacao_em_execucao(db_conn):
    from app.services.implantacao import autoatendimento
    from app.services.recusas import AcaoNaoPermitidaError

    uid = _admin(db_conn)
    autoatendimento.alterar(True, uid, db_conn)
    db_conn.execute(
        "INSERT INTO implantacao_lotes (modo, status, pacote_hash) VALUES ('executar', 'em_andamento', 'h')"
    )
    db_conn.commit()

    with pytest.raises(AcaoNaoPermitidaError, match="importação em execução"):
        autoatendimento.alterar(False, uid, db_conn)

    assert _gravado(db_conn) == 1
    assert len(_auditoria(db_conn)) == 1
