import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"

COLUNAS_NOVAS = (
    "gateway_nome",
    "gateway_cobranca_id",
    "gateway_link_pagamento",
    "gateway_link_token",
    "gateway_status_bruto",
)


def _migrations_ordenadas():
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted(arquivos, key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)))


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def _conn(tmp_path, nome):
    db_path = tmp_path / nome
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _inserir_transacao(conn, **overrides):
    dados = {
        "tipo": "receita",
        "categoria_id": 1,
        "descricao": "Consulta",
        "valor": 100.0,
        "data_vencimento": "2026-09-30",
    }
    dados.update(overrides)
    cols = ", ".join(dados)
    ph = ", ".join("?" for _ in dados)
    cur = conn.execute(f"INSERT INTO transacoes_financeiras ({cols}) VALUES ({ph})", tuple(dados.values()))
    conn.commit()
    return cur.lastrowid


def test_migration_062_aplica_em_banco_novo(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations_ordenadas())

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(transacoes_financeiras)")}
    for c in COLUNAS_NOVAS:
        assert c in colunas

    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "uq_transacoes_gateway_cobranca" in indices
    assert "uq_transacoes_gateway_link_token" in indices
    conn.close()


def test_migration_062_aplica_incrementalmente_sobre_banco_ja_na_061(tmp_path):
    conn = _conn(tmp_path, "existente.db")

    todas = _migrations_ordenadas()
    ate_061 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 61]
    migration_062 = [f for f in todas if f.name.startswith("062_")]
    assert len(migration_062) == 1

    _aplicar(conn, ate_061)
    colunas_antes = {r["name"] for r in conn.execute("PRAGMA table_info(transacoes_financeiras)")}
    for c in COLUNAS_NOVAS:
        assert c not in colunas_antes

    # Dado pre-existente sobrevive ao ADD COLUMN
    transacao_id = _inserir_transacao(conn, descricao="Antes da 062")

    _aplicar(conn, migration_062)

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    colunas_depois = {r["name"] for r in conn.execute("PRAGMA table_info(transacoes_financeiras)")}
    for c in COLUNAS_NOVAS:
        assert c in colunas_depois

    row = conn.execute(
        "SELECT descricao, gateway_nome FROM transacoes_financeiras WHERE id = ?", (transacao_id,)
    ).fetchone()
    assert row["descricao"] == "Antes da 062"
    assert row["gateway_nome"] is None
    conn.close()


def test_indice_unico_gateway_cobranca_bloqueia_par_repetido(tmp_path):
    conn = _conn(tmp_path, "uq_cobranca.db")
    _aplicar(conn, _migrations_ordenadas())

    t1 = _inserir_transacao(conn)
    t2 = _inserir_transacao(conn)
    conn.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = 'sumup', gateway_cobranca_id = 'chk_1' WHERE id = ?",
        (t1,),
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "UPDATE transacoes_financeiras SET gateway_nome = 'sumup', gateway_cobranca_id = 'chk_1' WHERE id = ?",
            (t2,),
        )
        conn.commit()
    conn.close()


def test_indice_unico_gateway_cobranca_permite_varios_nulos(tmp_path):
    conn = _conn(tmp_path, "uq_cobranca_nulos.db")
    _aplicar(conn, _migrations_ordenadas())

    _inserir_transacao(conn)
    _inserir_transacao(conn)
    total = conn.execute(
        "SELECT COUNT(*) AS n FROM transacoes_financeiras WHERE gateway_cobranca_id IS NULL"
    ).fetchone()["n"]
    assert total == 2
    conn.close()


def test_indice_unico_gateway_link_token_bloqueia_token_repetido(tmp_path):
    conn = _conn(tmp_path, "uq_token.db")
    _aplicar(conn, _migrations_ordenadas())

    t1 = _inserir_transacao(conn)
    t2 = _inserir_transacao(conn)
    conn.execute("UPDATE transacoes_financeiras SET gateway_link_token = 'tok_abc' WHERE id = ?", (t1,))
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE transacoes_financeiras SET gateway_link_token = 'tok_abc' WHERE id = ?", (t2,))
        conn.commit()
    conn.close()
