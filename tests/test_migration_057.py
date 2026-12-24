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


def test_migration_057_aplica_em_banco_novo(tmp_path):
    db_path = tmp_path / "novo.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []

    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_agendamentos_status_tipo_data" in indices
    conn.close()


def test_migration_057_aplica_incrementalmente_sobre_banco_ja_na_056(tmp_path):
    db_path = tmp_path / "existente.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    todas = _migrations_ordenadas()
    ate_056 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 56]
    migration_057 = [f for f in todas if f.name.startswith("057_")]
    assert len(migration_057) == 1

    _aplicar(conn, ate_056)
    indices_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_agendamentos_status_tipo_data" not in indices_antes

    _aplicar(conn, migration_057)

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []
    indices_depois = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_agendamentos_status_tipo_data" in indices_depois
    conn.close()


def test_migration_057_query_plan_usa_indice_no_relatorio_de_atendimentos(tmp_path):
    db_path = tmp_path / "plano.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    plano = conn.execute(
        """
        EXPLAIN QUERY PLAN
        SELECT ag.id FROM agendamentos ag
        WHERE ag.status = 'concluido' AND ag.tipo = 'atendimento'
          AND date(ag.data_hora_inicio) >= '2024-01-01' AND date(ag.data_hora_inicio) <= '2024-12-31'
        ORDER BY ag.data_hora_inicio DESC
        """
    ).fetchall()
    detalhes = " | ".join(row["detail"] for row in plano)
    assert "idx_agendamentos_status_tipo_data" in detalhes
    assert "SCAN" not in detalhes
    conn.close()
