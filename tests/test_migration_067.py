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


def test_migration_067_aplica_em_banco_novo(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations_ordenadas())

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(usuario_email_config)")}
    assert colunas == {
        "id",
        "usuario_id",
        "provedor",
        "api_key_cifrada",
        "remetente_email",
        "remetente_nome",
        "ativo",
        "criado_em",
        "atualizado_em",
    }
    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_usuario_email_config_usuario" in indices
    conn.close()


def test_migration_067_incremental_sobre_066(tmp_path):
    conn = _conn(tmp_path, "existente.db")
    todas = _migrations_ordenadas()
    ate_066 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 66]
    migration_067 = [f for f in todas if f.name.startswith("067_")]
    assert len(migration_067) == 1

    _aplicar(conn, ate_066)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "usuario_email_config" not in tabelas_antes

    _aplicar(conn, migration_067)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    uid = _criar_usuario(conn)
    conn.execute(
        "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
        "VALUES (?, 'brevo', 'cif', 'no-reply@qion.example')",
        (uid,),
    )
    conn.commit()
    row = conn.execute("SELECT ativo, criado_em, atualizado_em FROM usuario_email_config").fetchone()
    assert row["ativo"] == 1
    assert row["criado_em"] is not None
    assert row["atualizado_em"] is not None
    conn.close()


def test_check_provedor_restringe_valores(tmp_path):
    conn = _conn(tmp_path, "check_prov.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
            "VALUES (?, 'sendgrid', 'cif', 'no-reply@qion.example')",
            (uid,),
        )
    conn.close()


def test_unique_usuario_provedor(tmp_path):
    conn = _conn(tmp_path, "uq_usuario_prov.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    conn.execute(
        "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
        "VALUES (?, 'brevo', 'cif1', 'no-reply@qion.example')",
        (uid,),
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
            "VALUES (?, 'brevo', 'cif2', 'outro@qion.example')",
            (uid,),
        )
    conn.close()


def test_fk_cascade_ao_remover_usuario(tmp_path):
    conn = _conn(tmp_path, "casc.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn, papel="colaborador", email="c@c.com")
    conn.execute(
        "INSERT INTO usuario_email_config (usuario_id, provedor, api_key_cifrada, remetente_email) "
        "VALUES (?, 'brevo', 'cif', 'no-reply@qion.example')",
        (uid,),
    )
    conn.commit()
    conn.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) AS n FROM usuario_email_config").fetchone()["n"] == 0
    conn.close()
