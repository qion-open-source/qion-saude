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


def test_migration_079_marca_documentos_antigos_como_nao_importados(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m079.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=78))
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('P', 'p@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'h')")
    conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo) "
        "VALUES (1, 1, 'Doc', 'atestado', '<p>x</p>')"
    )
    conn.commit()
    _aplicar(conn, _migrations(so=79))
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(documentos)")}
    assert "importado" in colunas
    assert conn.execute("SELECT importado FROM documentos").fetchone()["importado"] == 0
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE documentos SET importado = 2")
