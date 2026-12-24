import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"


def _numero(arquivo):
    return int(re.match(r"^(\d+)_", arquivo.name).group(1))


def _migrations_ordenadas():
    # Item 22.7: a 096 remove usuario_pagamento_config; estes testes conferem a tabela como a 063 a deixa, até a 095.
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted((f for f in arquivos if _numero(f) <= 95), key=_numero)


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


def test_migration_063_aplica_em_banco_novo(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations_ordenadas())

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.execute("SELECT 1 FROM usuario_pagamento_config")  # não deve levantar OperationalError

    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_usuario_pagamento_config_usuario" in indices
    conn.close()


def test_migration_063_aplica_incrementalmente_sobre_banco_ja_na_062(tmp_path):
    conn = _conn(tmp_path, "existente.db")
    todas = _migrations_ordenadas()
    ate_062 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 62]
    migration_063 = [f for f in todas if f.name.startswith("063_")]
    assert len(migration_063) == 1

    _aplicar(conn, ate_062)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "usuario_pagamento_config" not in tabelas_antes

    _aplicar(conn, migration_063)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    tabelas_depois = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "usuario_pagamento_config" in tabelas_depois
    conn.close()


def test_check_gateway_nome_restringe_a_sumup(tmp_path):
    conn = _conn(tmp_path, "check_gw.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada) "
            "VALUES (?, 'stripe', 'k')",
            (uid,),
        )
    conn.close()


def test_check_ambiente_restringe_valores(tmp_path):
    conn = _conn(tmp_path, "check_amb.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada, ambiente) "
            "VALUES (?, 'sumup', 'k', 'homolog')",
            (uid,),
        )
    conn.close()


def test_unique_usuario_gateway(tmp_path):
    conn = _conn(tmp_path, "uq.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn)
    conn.execute(
        "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada) VALUES (?, 'sumup', 'k1')",
        (uid,),
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada) "
            "VALUES (?, 'sumup', 'k2')",
            (uid,),
        )
    conn.close()


def test_fk_cascade_ao_remover_usuario(tmp_path):
    conn = _conn(tmp_path, "casc.db")
    _aplicar(conn, _migrations_ordenadas())
    uid = _criar_usuario(conn, papel="colaborador", email="c@c.com")
    conn.execute(
        "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada) VALUES (?, 'sumup', 'k')",
        (uid,),
    )
    conn.commit()
    conn.execute("DELETE FROM usuarios WHERE id = ?", (uid,))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) AS n FROM usuario_pagamento_config").fetchone()["n"] == 0
    conn.close()
