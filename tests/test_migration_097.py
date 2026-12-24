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


def _colunas(conn, tabela):
    return {r["name"]: r for r in conn.execute(f"PRAGMA table_info({tabela})")}


def _banco_na_096_com_dados(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m097.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=96))
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Dr Fulano')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino) VALUES (1, 'Oi', '+5511988887777')")
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES ('w1', '+5511988887777', 'text', 'Oi', '{}', '0')"
    )
    conn.commit()
    return conn


def test_migration_097_cria_as_colunas_e_mantem_as_linhas_antigas(tmp_path):
    conn = _banco_na_096_com_dados(tmp_path)
    _aplicar(conn, _migrations(so=97))
    fila = _colunas(conn, "mensagem_fila")
    assert "bsuid_destino" in fila
    assert fila["pede_numero"]["notnull"] == 1
    assert "numero_compartilhado" in _colunas(conn, "wapp_mensagens_recebidas")
    assert "bsuid" in _colunas(conn, "documento_aceites")
    indices = {r["name"] for r in conn.execute("PRAGMA index_list(mensagem_fila)")}
    assert "idx_mensagem_fila_bsuid_destino" in indices
    antiga = conn.execute("SELECT bsuid_destino, pede_numero FROM mensagem_fila").fetchone()
    assert (antiga["bsuid_destino"], antiga["pede_numero"]) == (None, 0)
    recebida = conn.execute("SELECT numero_compartilhado FROM wapp_mensagens_recebidas").fetchone()
    assert recebida["numero_compartilhado"] is None
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_migration_097_recusa_pede_numero_fora_de_0_e_1(tmp_path):
    conn = _banco_na_096_com_dados(tmp_path)
    _aplicar(conn, _migrations(so=97))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE mensagem_fila SET pede_numero = 2")
    conn.close()
