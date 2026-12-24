import sqlite3

import pytest

from app.repositories import certificados_icp as repo


def _criar_usuario(conn, n: int) -> int:
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)",
        (f"Usuario {n}", f"{n:011d}", f"user{n}@t.com"),
    )
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    cur = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, ?, 'x')",
        (pessoa_id, f"user{n}@t.com"),
    )
    conn.commit()
    return cur.lastrowid


def _dados(usuario_id: int, **overrides) -> dict:
    base = {
        "usuario_id": usuario_id,
        "tipo": "a1",
        "titular": "Fulano de Tal",
        "thumbprint": "AA:BB:CC",
        "validade_ate": "2030-01-01",
    }
    base.update(overrides)
    return base


def test_criar_insere_e_retorna_lastrowid(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    cert_id = repo.criar(_dados(usuario_id), db_conn)
    db_conn.commit()
    assert cert_id == 1
    row = db_conn.execute("SELECT * FROM certificados_icp WHERE id = ?", (cert_id,)).fetchone()
    assert row["titular"] == "Fulano de Tal"
    assert row["ativo"] == 1


def test_criar_tipo_invalido_levanta_integrity_error(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    with pytest.raises(sqlite3.IntegrityError):
        repo.criar(_dados(usuario_id, tipo="rsa"), db_conn)


def test_buscar_ativo_retorna_o_mais_recente(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    repo.criar(_dados(usuario_id, thumbprint="antigo"), db_conn)
    repo.criar(_dados(usuario_id, thumbprint="recente"), db_conn)
    db_conn.commit()
    assert repo.buscar_ativo(usuario_id, db_conn)["thumbprint"] == "recente"


def test_buscar_ativo_retorna_none_sem_certificado(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    assert repo.buscar_ativo(usuario_id, db_conn) is None


def test_buscar_ativo_retorna_none_quando_so_ha_revogado(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    cert_id = repo.criar(_dados(usuario_id), db_conn)
    db_conn.commit()
    repo.revogar_por_id(cert_id, usuario_id, db_conn)
    db_conn.commit()
    assert repo.buscar_ativo(usuario_id, db_conn) is None


def test_buscar_por_id_encontra_do_dono(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    cert_id = repo.criar(_dados(usuario_id), db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(cert_id, usuario_id, db_conn)["id"] == cert_id


def test_buscar_por_id_de_outro_usuario_retorna_none(db_conn):
    u1 = _criar_usuario(db_conn, 1)
    u2 = _criar_usuario(db_conn, 2)
    cert_id = repo.criar(_dados(u1), db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(cert_id, u2, db_conn) is None


def test_revogar_todos_zera_ativo_so_do_usuario(db_conn):
    u1 = _criar_usuario(db_conn, 1)
    u2 = _criar_usuario(db_conn, 2)
    repo.criar(_dados(u1, thumbprint="c1"), db_conn)
    repo.criar(_dados(u1, thumbprint="c2"), db_conn)
    cert_outro = repo.criar(_dados(u2, thumbprint="outro"), db_conn)
    db_conn.commit()

    repo.revogar_todos(u1, db_conn)
    db_conn.commit()

    assert repo.buscar_ativo(u1, db_conn) is None
    assert repo.buscar_por_id(cert_outro, u2, db_conn)["ativo"] == 1


def test_revogar_por_id_do_dono_retorna_true_e_zera_ativo(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    cert_id = repo.criar(_dados(usuario_id), db_conn)
    db_conn.commit()

    assert repo.revogar_por_id(cert_id, usuario_id, db_conn) is True
    db_conn.commit()
    assert repo.buscar_por_id(cert_id, usuario_id, db_conn)["ativo"] == 0


def test_revogar_por_id_inexistente_retorna_false(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    assert repo.revogar_por_id(999, usuario_id, db_conn) is False


def test_revogar_por_id_de_outro_usuario_retorna_false_e_nao_altera(db_conn):
    u1 = _criar_usuario(db_conn, 1)
    u2 = _criar_usuario(db_conn, 2)
    cert_id = repo.criar(_dados(u1), db_conn)
    db_conn.commit()

    assert repo.revogar_por_id(cert_id, u2, db_conn) is False
    db_conn.commit()
    assert repo.buscar_por_id(cert_id, u1, db_conn)["ativo"] == 1


def test_tem_certificado_ativo_true_e_false(db_conn):
    usuario_id = _criar_usuario(db_conn, 1)
    assert repo.tem_certificado_ativo(usuario_id, db_conn) is False
    repo.criar(_dados(usuario_id), db_conn)
    db_conn.commit()
    assert repo.tem_certificado_ativo(usuario_id, db_conn) is True
