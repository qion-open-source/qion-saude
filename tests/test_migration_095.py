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
    _aplicar(conn, _migrations(ate=95))
    return conn


def _pessoa_e_credenciais(conn):
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Adm', 'adm@t.com')").lastrowid
    usuario = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'adm@t.com', 'x', 'administrador')",
        (pessoa,),
    ).lastrowid
    empresa = conn.execute("INSERT INTO pagamento_empresas (nome, provedor) VALUES ('Asaas', 'asaas')").lastrowid
    credenciais = [
        conn.execute(
            "INSERT INTO pagamento_credenciais (empresa_id, usuario_id, titular_tipo, api_key_cifrada, "
            "webhook_id_publico) VALUES (?, ?, 'pf', 'k', ?)",
            (empresa, usuario, webhook),
        ).lastrowid
        for webhook in ("w1", "w2")
    ]
    conn.commit()
    return pessoa, credenciais


def _lancamento(conn):
    categoria = conn.execute(
        "INSERT INTO categorias_financeiras (nome, tipo) VALUES ('Teste 095', 'receita')"
    ).lastrowid
    return conn.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', ?, 'Consulta', 100, '2026-12-10')",
        (categoria,),
    ).lastrowid


def test_migration_095_aplica_sobre_banco_na_094_com_evento_antigo(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m095a.db"))
    _aplicar(conn, _migrations(ate=94))
    conn.execute(
        "INSERT INTO pagamento_webhook_eventos (gateway_nome, checkout_id, payload_cifrado) VALUES ('sumup', 'c1', 'x')"
    )
    conn.commit()
    migration_095 = _migrations(so=95)
    assert len(migration_095) == 1

    _aplicar(conn, migration_095)

    assert conn.execute("SELECT credencial_id, evento_id FROM pagamento_webhook_eventos").fetchall() == [(None, None)]
    colunas = {r[1] for r in conn.execute("PRAGMA table_info(transacoes_financeiras)")}
    assert {"pagamento_credencial_id", "emissor_tipo"} <= colunas
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"pessoa_gateway_clientes", "cobranca_envios"} <= tabelas
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_evento_repetido_da_mesma_credencial_e_recusado(tmp_path):
    conn = _banco(tmp_path, "m095b.db")
    _, (credencial_1, credencial_2) = _pessoa_e_credenciais(conn)
    sql = (
        "INSERT INTO pagamento_webhook_eventos (gateway_nome, credencial_id, evento_id, checkout_id, payload_cifrado) "
        "VALUES ('asaas', ?, ?, 'pay_1', 'x')"
    )
    conn.execute(sql, (credencial_1, "evt_1"))
    conn.execute(sql, (credencial_2, "evt_1"))
    conn.execute(sql, (credencial_1, None))
    conn.execute(sql, (credencial_1, None))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, (credencial_1, "evt_1"))


def test_cliente_unico_por_pessoa_e_credencial(tmp_path):
    conn = _banco(tmp_path, "m095c.db")
    pessoa, (credencial_1, credencial_2) = _pessoa_e_credenciais(conn)
    sql = "INSERT INTO pessoa_gateway_clientes (pessoa_id, credencial_id, cliente_id) VALUES (?, ?, ?)"
    conn.execute(sql, (pessoa, credencial_1, "cus_1"))
    conn.execute(sql, (pessoa, credencial_2, "cus_2"))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, (pessoa, credencial_1, "cus_3"))


def test_emissor_tipo_aceita_so_pf_ou_pj(tmp_path):
    conn = _banco(tmp_path, "m095d.db")
    _, (credencial, _) = _pessoa_e_credenciais(conn)
    lancamento = _lancamento(conn)
    conn.execute(
        "UPDATE transacoes_financeiras SET pagamento_credencial_id = ?, emissor_tipo = 'pj' WHERE id = ?",
        (credencial, lancamento),
    )

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE transacoes_financeiras SET emissor_tipo = 'outro' WHERE id = ?", (lancamento,))


@pytest.mark.parametrize(("canal", "status"), [("sms", "enviado"), ("email", "lido")])
def test_envio_aceita_so_canais_e_resultados_conhecidos(tmp_path, canal, status):
    conn = _banco(tmp_path, "m095e.db")
    lancamento = _lancamento(conn)
    sql = "INSERT INTO cobranca_envios (transacao_id, canal, status) VALUES (?, ?, ?)"
    conn.execute(sql, (lancamento, "whatsapp", "enfileirado"))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, (lancamento, canal, status))
