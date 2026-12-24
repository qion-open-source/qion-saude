"""Critério de aceite 1 do multiusuário do identity: existe exatamente
um usuário com papel='administrador' em qualquer estado do banco, garantido a
nível de SQLite (uq_usuarios_administrador_unico, migration 051) — não apenas
pela camada de aplicação."""

import sqlite3

import pytest


def _inserir_usuario(conn, email: str, papel: str) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Teste', ?)", (email,))
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', ?)",
        (pessoa_id, email, papel),
    )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_segundo_administrador_via_insert_e_rejeitado(db_conn):
    _inserir_usuario(db_conn, "admin1@t.com", "administrador")
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_usuario(db_conn, "admin2@t.com", "administrador")


def test_promover_segundo_usuario_a_administrador_via_update_e_rejeitado(db_conn):
    _inserir_usuario(db_conn, "admin1@t.com", "administrador")
    id2 = _inserir_usuario(db_conn, "prof1@t.com", "profissional")
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute("UPDATE usuarios SET papel = 'administrador' WHERE id = ?", (id2,))
        db_conn.commit()


def test_transferencia_atomica_nao_viola_constraint_mesmo_momentaneamente(db_conn):
    """A troca (rebaixar + promover na mesma transação) precisa funcionar —
    é o único caminho legítimo para mudar quem é administrador."""
    id1 = _inserir_usuario(db_conn, "admin1@t.com", "administrador")
    id2 = _inserir_usuario(db_conn, "prof1@t.com", "profissional")

    db_conn.execute("UPDATE usuarios SET papel = 'profissional' WHERE id = ?", (id1,))
    db_conn.execute("UPDATE usuarios SET papel = 'administrador' WHERE id = ?", (id2,))
    db_conn.commit()

    admins = db_conn.execute("SELECT COUNT(*) FROM usuarios WHERE papel = 'administrador'").fetchone()[0]
    assert admins == 1
    assert db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (id2,)).fetchone()["papel"] == "administrador"
