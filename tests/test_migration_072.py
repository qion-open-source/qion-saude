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


def test_migration_072_cria_entregue_em_e_lido_em(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m072.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=71))
    _aplicar(conn, _migrations(so=72))
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(mensagem_fila)")}
    assert {"entregue_em", "lido_em"} <= colunas
