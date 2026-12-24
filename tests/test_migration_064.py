import re
import sqlite3
from pathlib import Path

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


def test_migration_064_aplica_em_banco_novo(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    # Item 22.4: a 095 acrescenta credencial_id e evento_id; o teste confere a tabela como a 064 a deixa.
    _aplicar(conn, [f for f in _migrations_ordenadas() if int(re.match(r"^(\d+)_", f.name).group(1)) <= 64])

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(pagamento_webhook_eventos)")}
    assert colunas == {
        "id",
        "gateway_nome",
        "checkout_id",
        "payload_cifrado",
        "processado_em",
        "erro",
        "criado_em",
    }
    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_pagamento_webhook_eventos_checkout" in indices
    conn.close()


def test_migration_064_incremental_sobre_063(tmp_path):
    conn = _conn(tmp_path, "existente.db")
    todas = _migrations_ordenadas()
    ate_063 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 63]
    migration_064 = [f for f in todas if f.name.startswith("064_")]
    assert len(migration_064) == 1

    _aplicar(conn, ate_063)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "pagamento_webhook_eventos" not in tabelas_antes

    _aplicar(conn, migration_064)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.execute(
        "INSERT INTO pagamento_webhook_eventos (gateway_nome, checkout_id, payload_cifrado) VALUES ('sumup', 'c1', 'x')"
    )
    conn.commit()
    row = conn.execute("SELECT * FROM pagamento_webhook_eventos").fetchone()
    assert row["processado_em"] is None
    assert row["criado_em"] is not None
    conn.close()


def test_permite_multiplas_linhas_mesmo_checkout_id(tmp_path):
    # log, não trava de dedup: a mesma notificação repetida grava várias linhas
    conn = _conn(tmp_path, "dedup.db")
    _aplicar(conn, _migrations_ordenadas())
    for _ in range(3):
        conn.execute(
            "INSERT INTO pagamento_webhook_eventos (gateway_nome, checkout_id, payload_cifrado) "
            "VALUES ('sumup', 'chk_dup', 'blob')"
        )
    conn.commit()
    n = conn.execute("SELECT COUNT(*) AS n FROM pagamento_webhook_eventos WHERE checkout_id = 'chk_dup'").fetchone()[
        "n"
    ]
    assert n == 3
    conn.close()
