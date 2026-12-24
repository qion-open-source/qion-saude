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


def test_migration_080_cria_tabelas_do_descarte(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m080.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=79))
    _aplicar(conn, _migrations(so=80))

    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(implantacao_descartes)")}
    assert {"lote_id", "pacote_hash_antes", "pacote_hash_depois", "autorizado_por", "usuario_id"} <= colunas
    assert {"linhas_erro", "linhas_cascata", "criado_em"} <= colunas
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(implantacao_descarte_linhas)")}
    assert {"descarte_id", "arquivo", "linha", "motivo", "tipo", "cabecalho", "registro"} <= colunas

    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('P', 'p@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'h')")
    conn.execute("INSERT INTO implantacao_lotes (modo, pacote_hash) VALUES ('dry_run', 'h1')")
    conn.execute(
        "INSERT INTO implantacao_descartes (lote_id, pacote_hash_antes, pacote_hash_depois, autorizado_por, "
        "usuario_id, linhas_erro, linhas_cascata) VALUES (1, 'h1', 'h2', 'Fulana', 1, 1, 0)"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO implantacao_descarte_linhas (descarte_id, arquivo, linha, motivo, tipo, cabecalho, registro) "
            "VALUES (1, '02_pacientes.csv', 2, 'outro', 't', 'c', 'r')"
        )
