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


def _conn(tmp_path, nome):
    conn = sqlite3.connect(str(tmp_path / nome))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _inserir(conn, meta_id, nome, idioma, sincronizado_em, finalidade=None):
    conn.execute(
        "INSERT INTO wapp_templates "
        "(template_id_meta, nome, idioma, categoria, status, componentes, finalidade, sincronizado_em) "
        "VALUES (?, ?, ?, 'UTILITY', 'APPROVED', '[]', ?, ?)",
        (meta_id, nome, idioma, finalidade, sincronizado_em),
    )


def test_migration_070_deixa_um_template_por_nome_e_idioma(tmp_path):
    conn = _conn(tmp_path, "incr.db")
    _aplicar(conn, _migrations(ate=69))
    _inserir(conn, "m1", "tpl_conf", "pt_BR", "2026-10-01 10:00:00", "confirmacao_agendamento")
    _inserir(conn, "m2", "tpl_conf", "pt_BR", "2026-10-20 10:00:00")
    _inserir(conn, "m3", "tpl_livre", "pt_BR", "2026-10-01 10:00:00")
    _inserir(conn, "m4", "tpl_livre", "pt_BR", "2026-10-20 10:00:00")
    _inserir(conn, "m5", "tpl_livre", "en_US", "2026-10-01 10:00:00")
    conn.commit()

    _aplicar(conn, _migrations(so=70))

    linhas = conn.execute(
        "SELECT template_id_meta, nome, idioma, finalidade FROM wapp_templates ORDER BY nome, idioma"
    ).fetchall()
    assert [tuple(r) for r in linhas] == [
        ("m1", "tpl_conf", "pt_BR", "confirmacao_agendamento"),
        ("m5", "tpl_livre", "en_US", None),
        ("m4", "tpl_livre", "pt_BR", None),
    ]
    with pytest.raises(sqlite3.IntegrityError):
        _inserir(conn, "m6", "tpl_conf", "pt_BR", "2026-10-21 10:00:00")
    conn.close()


def test_migration_070_em_banco_novo_cria_o_indice_unico(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations())
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "uq_wapp_tpl_nome_idioma" in indices
    assert "uq_wapp_tpl_finalidade" in indices
    conn.close()
