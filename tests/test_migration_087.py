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


def test_migration_087_poe_a_versao_da_sessao_em_zero(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m087.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=86))
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Fulano', 'fulano@teste.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'fulano@teste.com', 'x')")
    conn.commit()
    _aplicar(conn, _migrations(so=87))

    linhas = conn.execute("PRAGMA table_info(usuarios)").fetchall()
    colunas = {r["name"]: (r["type"], r["notnull"], r["dflt_value"]) for r in linhas}
    assert colunas.get("sessao_versao") == ("INTEGER", 1, "0")
    assert conn.execute("SELECT sessao_versao FROM usuarios WHERE id = 1").fetchone()[0] == 0
