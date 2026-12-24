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


def test_migration_083_acrescenta_pessoa_id_nula_nos_convites_existentes(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m083.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=82))
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('P', 'p@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'h')")
    conn.execute(
        "INSERT INTO convites_usuario (token, email, papel, criado_por, expira_em) "
        "VALUES ('t', 'c@t.com', 'profissional', 1, '2099-01-01T00:00:00+00:00')"
    )
    conn.commit()
    _aplicar(conn, _migrations(so=83))

    convite = conn.execute("SELECT email, pessoa_id FROM convites_usuario").fetchone()
    assert (convite["email"], convite["pessoa_id"]) == ("c@t.com", None)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()
