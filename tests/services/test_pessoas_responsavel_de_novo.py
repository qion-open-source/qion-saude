"""Item 19.168: responsável desvinculado volta ao paciente (a regra única do par não tem condição)."""

import json

import pytest

from app.services import pessoas as svc


def _paciente_com_dois_candidatos(db) -> int:
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Responsavel', '33344455566', 'r@r.com')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outra', '44455566677', 'o@o.com')")
    db.commit()
    return svc.criar_paciente_completo(
        {"nome_completo": "Ana Beatriz", "data_nascimento": "2015-05-10", "sexo": "F", "cpf": "52998224725"},
        None,
        db,
    )


def _vinculo(db, rel_id: int):
    return db.execute(
        "SELECT ativo, grau_proximidade, principal FROM paciente_responsaveis WHERE id = ?", (rel_id,)
    ).fetchone()


def test_vincular_de_novo_reativa_o_vinculo_com_o_grau_novo(db_conn):
    pid = _paciente_com_dois_candidatos(db_conn)
    rel_id = svc.vincular_responsavel(pid, 2, "pai", db_conn)
    svc.remover_responsavel(pid, rel_id, db_conn)

    de_novo = svc.vincular_responsavel(pid, 2, "mae", db_conn)

    assert de_novo == rel_id
    assert tuple(_vinculo(db_conn, rel_id)) == (1, "mae", 1)
    total = db_conn.execute("SELECT COUNT(*) FROM paciente_responsaveis WHERE paciente_id = ?", (pid,)).fetchone()[0]
    assert total == 1


def test_vincular_de_novo_com_outro_principal_volta_sem_ser_principal(db_conn):
    pid = _paciente_com_dois_candidatos(db_conn)
    rel_id = svc.vincular_responsavel(pid, 2, "pai", db_conn)
    outro_id = svc.vincular_responsavel(pid, 3, "mae", db_conn)
    svc.remover_responsavel(pid, rel_id, db_conn)

    svc.vincular_responsavel(pid, 2, "avo", db_conn)

    assert tuple(_vinculo(db_conn, rel_id)) == (1, "avo", 0)
    assert tuple(_vinculo(db_conn, outro_id)) == (1, "mae", 1)


def test_vincular_de_novo_fica_na_auditoria_como_alteracao(db_conn):
    pid = _paciente_com_dois_candidatos(db_conn)
    rel_id = svc.vincular_responsavel(pid, 2, "pai", db_conn, usuario_id=1)
    svc.remover_responsavel(pid, rel_id, db_conn, usuario_id=1)

    svc.vincular_responsavel(pid, 2, "mae", db_conn, usuario_id=1)

    ultima = db_conn.execute(
        "SELECT acao, entidade, entidade_id, dados_depois FROM log_auditoria ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert (ultima["acao"], ultima["entidade"], ultima["entidade_id"]) == ("UPDATE", "paciente_responsaveis", rel_id)
    depois = json.loads(ultima["dados_depois"])
    assert depois["ativo"] == 1
    assert depois["grau_proximidade"] == "mae"


def test_vinculo_ativo_segue_recusado(db_conn):
    pid = _paciente_com_dois_candidatos(db_conn)
    svc.vincular_responsavel(pid, 2, "pai", db_conn)

    with pytest.raises(ValueError, match="já está vinculado"):
        svc.vincular_responsavel(pid, 2, "mae", db_conn)
