import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"
_DA_SUMUP = {"usuario_pagamento_config", "idx_usuario_pagamento_config_usuario"}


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


def _banco(tmp_path, nome, ate):
    conn = sqlite3.connect(str(tmp_path / nome))
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=ate))
    return conn


def _objetos(conn):
    return {linha[0] for linha in conn.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def test_banco_novo_nasce_sem_a_tabela_da_sumup(tmp_path):
    conn = _banco(tmp_path, "novo.db", 96)

    assert not _DA_SUMUP & _objetos(conn)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_banco_na_095_com_configuracao_gravada_perde_so_a_tabela_da_sumup(tmp_path):
    conn = _banco(tmp_path, "existente.db", 95)
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Adm', 'adm@t.com')").lastrowid
    usuario = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'adm@t.com', 'x', 'administrador')",
        (pessoa,),
    ).lastrowid
    conn.execute(
        "INSERT INTO usuario_pagamento_config (usuario_id, gateway_nome, api_key_cifrada) VALUES (?, 'sumup', 'k')",
        (usuario,),
    )
    conn.commit()
    antes = _objetos(conn)

    assert len(_migrations(so=96)) == 1
    _aplicar(conn, _migrations(so=96))

    assert antes - _objetos(conn) == _DA_SUMUP
    assert conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_migration_096_roda_de_novo_sem_erro(tmp_path):
    conn = _banco(tmp_path, "duas_vezes.db", 96)

    _aplicar(conn, _migrations(so=96))

    assert not _DA_SUMUP & _objetos(conn)
    conn.close()
