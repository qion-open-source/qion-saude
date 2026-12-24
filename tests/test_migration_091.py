import re
import sqlite3
from pathlib import Path

import pytest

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


def test_migration_091_cria_a_linha_unica_sem_nome(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m091.db"))
    _aplicar(conn, _migrations(ate=90))
    _aplicar(conn, _migrations(so=91))

    assert conn.execute("SELECT id, nome FROM marca_config").fetchall() == [(1, None)]


def test_migration_091_aceita_so_a_linha_1(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m091b.db"))
    _aplicar(conn, _migrations(ate=91))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO marca_config (id, nome) VALUES (2, 'Outro')")
