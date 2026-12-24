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


def _banco(tmp_path, nome):
    conn = sqlite3.connect(str(tmp_path / nome))
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=94))
    return conn


def _administrador_com_pj(conn):
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Adm', 'adm@t.com')").lastrowid
    usuario = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'adm@t.com', 'x', 'administrador')",
        (pessoa,),
    ).lastrowid
    pj = conn.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'Clínica')",
        (usuario,),
    ).lastrowid
    empresa = conn.execute("INSERT INTO pagamento_empresas (nome, provedor) VALUES ('Asaas', 'asaas')").lastrowid
    conn.commit()
    return usuario, pj, empresa


def _credencial(conn, empresa, usuario, titular_tipo="pf", pj=None, webhook="w1"):
    return conn.execute(
        "INSERT INTO pagamento_credenciais (empresa_id, usuario_id, titular_tipo, pessoa_juridica_id, "
        "api_key_cifrada, webhook_id_publico) VALUES (?, ?, ?, ?, 'k', ?)",
        (empresa, usuario, titular_tipo, pj, webhook),
    ).lastrowid


def test_migration_094_aplica_sobre_banco_na_093(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m094a.db"))
    _aplicar(conn, _migrations(ate=93))
    migration_094 = _migrations(so=94)
    assert len(migration_094) == 1

    _aplicar(conn, migration_094)

    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"pagamento_empresas", "pagamento_credenciais"} <= tabelas
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_credencial_nasce_inativa_e_em_producao(tmp_path):
    conn = _banco(tmp_path, "m094b.db")
    usuario, _, empresa = _administrador_com_pj(conn)

    credencial = _credencial(conn, empresa, usuario)

    linha = conn.execute("SELECT ativo, ambiente FROM pagamento_credenciais WHERE id = ?", (credencial,)).fetchone()
    assert linha == (0, "producao")


def test_provedor_aceita_so_asaas(tmp_path):
    conn = _banco(tmp_path, "m094c.db")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO pagamento_empresas (nome, provedor) VALUES ('Outra', 'sumup')")


@pytest.mark.parametrize(("titular_tipo", "com_pj"), [("pf", True), ("pj", False), ("socio", False)])
def test_titular_e_pessoa_juridica_combinam(tmp_path, titular_tipo, com_pj):
    conn = _banco(tmp_path, "m094d.db")
    usuario, pj, empresa = _administrador_com_pj(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _credencial(conn, empresa, usuario, titular_tipo, pj if com_pj else None)


def test_uma_credencial_ativa_por_titular(tmp_path):
    conn = _banco(tmp_path, "m094e.db")
    usuario, pj, empresa = _administrador_com_pj(conn)
    pf_1 = _credencial(conn, empresa, usuario, webhook="w1")
    pf_2 = _credencial(conn, empresa, usuario, webhook="w2")
    pj_1 = _credencial(conn, empresa, usuario, "pj", pj, webhook="w3")

    conn.execute("UPDATE pagamento_credenciais SET ativo = 1 WHERE id IN (?, ?)", (pf_1, pj_1))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE pagamento_credenciais SET ativo = 1 WHERE id = ?", (pf_2,))


def test_webhook_id_publico_e_unico(tmp_path):
    conn = _banco(tmp_path, "m094f.db")
    usuario, _, empresa = _administrador_com_pj(conn)
    _credencial(conn, empresa, usuario, webhook="mesmo")
    with pytest.raises(sqlite3.IntegrityError):
        _credencial(conn, empresa, usuario, webhook="mesmo")
