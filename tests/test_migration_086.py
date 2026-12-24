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


def test_migration_086_cria_a_tabela_das_cobrancas_anteriores(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m086.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=85))
    conn.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', 1, 'Consulta', 100.0, '2026-09-30')"
    )
    conn.commit()
    _aplicar(conn, _migrations(so=86))

    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(cobrancas_anteriores)")}
    assert colunas == {
        "id",
        "transacao_id",
        "gateway_nome",
        "gateway_cobranca_id",
        "limpa_por",
        "limpa_em",
        "gateway_status_bruto",
        "pago_em",
        "resultado",
    }
    conn.execute(
        "INSERT INTO cobrancas_anteriores (transacao_id, gateway_nome, gateway_cobranca_id) VALUES (1, 'sumup', 'c1')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO cobrancas_anteriores (transacao_id, gateway_nome, gateway_cobranca_id) "
            "VALUES (1, 'sumup', 'c1')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE cobrancas_anteriores SET resultado = 'outro' WHERE id = 1")
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()
