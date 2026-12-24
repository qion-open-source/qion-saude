import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"


def _numero(arquivo):
    return int(re.match(r"^(\d+)_", arquivo.name).group(1))


def _migrations(ate=None, so=None):
    arquivos = sorted((f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)), key=_numero)
    if so is not None:
        return [f for f in arquivos if _numero(f) == so]
    return [f for f in arquivos if ate is None or _numero(f) <= ate]


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def test_migration_081_grava_data_hora_dos_agendamentos_no_formato_da_agenda(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m081.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=80))
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('P', 'p@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'h')")
    gravados = [
        ("2026-11-13 08:00:00", "2026-11-13 08:30:00"),
        ("2026-11-13T09:00:00", "2026-11-13T09:30:00"),
        ("2026-11-13T10:00", "2026-11-13T10:30"),
        ("2026-11-13 11:00:15", "2026-11-13 11:30:00"),
    ]
    for inicio, fim in gravados:
        conn.execute(
            "INSERT INTO agendamentos (usuario_id, tipo, data_hora_inicio, data_hora_fim, observacoes) "
            "VALUES (1, 'compromisso', ?, ?, 'x')",
            (inicio, fim),
        )
    conn.commit()
    _aplicar(conn, _migrations(so=81))

    linhas = [tuple(r) for r in conn.execute("SELECT data_hora_inicio, data_hora_fim FROM agendamentos ORDER BY id")]
    assert linhas == [
        ("2026-11-13T08:00", "2026-11-13T08:30"),
        ("2026-11-13T09:00", "2026-11-13T09:30"),
        ("2026-11-13T10:00", "2026-11-13T10:30"),
        ("2026-11-13 11:00:15", "2026-11-13T11:30"),
    ]
