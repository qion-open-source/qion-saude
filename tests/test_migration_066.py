import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"


def _migrations_ordenadas():
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted(arquivos, key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)))


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def _conn(tmp_path, nome):
    conn = sqlite3.connect(str(tmp_path / nome))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _criar_usuario(conn, papel="administrador", email="a@a.com"):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('U', ?, ?)", (email, email))
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', ?)",
        (cur.lastrowid, email, papel),
    )
    conn.commit()
    return cur2.lastrowid


def test_migration_066_aplica_em_banco_novo(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations_ordenadas())

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(codigos_verificacao_whatsapp)")}
    assert colunas == {
        "id",
        "usuario_id",
        "finalidade",
        "token",
        "codigo_hash",
        "tentativas",
        "expira_em",
        "usado_em",
        "criado_em",
    }
    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_codigos_verif_wapp_token" in indices
    assert "idx_codigos_verif_wapp_usuario" in indices
    conn.close()


def test_migration_066_incremental_sobre_065(tmp_path):
    conn = _conn(tmp_path, "existente.db")
    todas = _migrations_ordenadas()
    ate_065 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 65]
    migration_066 = [f for f in todas if f.name.startswith("066_")]
    assert len(migration_066) == 1

    _aplicar(conn, ate_065)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "codigos_verificacao_whatsapp" not in tabelas_antes

    _aplicar(conn, migration_066)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    uid = _criar_usuario(conn)
    conn.execute(
        "INSERT INTO codigos_verificacao_whatsapp (usuario_id, finalidade, token, codigo_hash, expira_em) "
        "VALUES (?, 'recuperar_senha', 'tok-1', 'h', '2099-01-01T00:00:00+00:00')",
        (uid,),
    )
    conn.commit()
    row = conn.execute("SELECT tentativas, usado_em, criado_em FROM codigos_verificacao_whatsapp").fetchone()
    assert row["tentativas"] == 0
    assert row["usado_em"] is None
    assert row["criado_em"] is not None
    conn.close()


def test_check_finalidade_restringe_valores(tmp_path):
    conn = _conn(tmp_path, "check_fin.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO codigos_verificacao_whatsapp (usuario_id, finalidade, token, codigo_hash, expira_em) "
            "VALUES (?, 'enviar_convite', 'tok-x', 'h', '2099-01-01T00:00:00+00:00')",
            (uid,),
        )
    conn.close()


def test_token_unico(tmp_path):
    conn = _conn(tmp_path, "uq_tok.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    conn.execute(
        "INSERT INTO codigos_verificacao_whatsapp (usuario_id, finalidade, token, codigo_hash, expira_em) "
        "VALUES (?, 'recuperar_senha', 'tok-dup', 'h1', '2099-01-01T00:00:00+00:00')",
        (uid,),
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO codigos_verificacao_whatsapp (usuario_id, finalidade, token, codigo_hash, expira_em) "
            "VALUES (?, 'enviar_nova_senha', 'tok-dup', 'h2', '2099-01-01T00:00:00+00:00')",
            (uid,),
        )
    conn.close()


def test_fk_cascade_ao_remover_usuario(tmp_path):
    conn = _conn(tmp_path, "casc.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn, papel="colaborador", email="c@c.com")
    conn.execute(
        "INSERT INTO codigos_verificacao_whatsapp (usuario_id, finalidade, token, codigo_hash, expira_em) "
        "VALUES (?, 'recuperar_senha', 'tok-c', 'h', '2099-01-01T00:00:00+00:00')",
        (uid,),
    )
    conn.commit()
    conn.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0
    conn.close()
