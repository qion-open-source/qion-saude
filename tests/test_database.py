import re
import sqlite3

import app.database
from app.database import _dividir_statements, _executar_migration, get_connection, otimizar_banco
from tests.conftest import MIGRATIONS_DIR, _run_migrations_in_memory


def test_migrations_aplicam_sem_erro():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    _run_migrations_in_memory(conn)
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "pessoas" in tabelas
    assert "pacientes" in tabelas
    assert "agendamentos" in tabelas
    assert "prontuarios" in tabelas
    assert "mensagem_fila" in tabelas
    assert "wapp_mensagens_recebidas" in tabelas
    conn.close()


def test_migration_pacientes_codigo_aplica_sobre_banco_populado():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    _run_migrations_in_memory(conn)
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Já Existia', '99999999999')")
    conn.commit()
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    conn.commit()
    row = conn.execute("SELECT codigo FROM pacientes WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
    assert row[0] is None
    conn.close()


def test_migration_pessoas_juridicas_codigo_aplica_sobre_banco_populado():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    _run_migrations_in_memory(conn)
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Já Existia', '99999999999')")
    conn.commit()
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'a@a.com', 'h')", (pessoa_id,))
    conn.commit()
    usuario_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'PJ')",
        (usuario_id,),
    )
    conn.commit()
    row = conn.execute("SELECT codigo FROM pessoas_juridicas WHERE usuario_id = ?", (usuario_id,)).fetchone()
    assert row[0] is None
    conn.close()


def test_schema_version_incrementa():
    conn = sqlite3.connect(":memory:")
    _run_migrations_in_memory(conn)
    versoes = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    assert versoes == len(arquivos)
    conn.close()


def test_integrity_check():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    _run_migrations_in_memory(conn)
    resultado = conn.execute("PRAGMA integrity_check").fetchone()[0]
    assert resultado == "ok"
    conn.close()


# ── _dividir_statements — não quebrar CREATE TRIGGER ... BEGIN ... END; ─────


def test_dividir_statements_preserva_corpo_de_trigger():
    sql = (
        "CREATE TABLE t (id INTEGER);\n"
        "CREATE TRIGGER trg_no_update BEFORE UPDATE ON t BEGIN\n"
        "    SELECT RAISE(ABORT, 'imutavel');\n"
        "END;\n"
        "CREATE INDEX idx_t ON t(id);\n"
    )
    statements = _dividir_statements(sql)
    assert len(statements) == 3
    assert statements[1].startswith("CREATE TRIGGER trg_no_update")
    assert statements[1].rstrip().endswith("END;")


def test_migration_053_triggers_aplicam_via_executar_migration():
    # Regressão: _executar_migration usava sql.split(";") ingênuo, que fatiava o
    # corpo de CREATE TRIGGER ... BEGIN ... END; no meio (OperationalError: incomplete
    # input). Este teste roda a migration real pelo caminho de produção (não
    # executescript(), usado só nos fixtures de teste) para provar o fix.
    migration_053 = (MIGRATIONS_DIR / "053_log_auditoria.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, pessoa_id INTEGER, email TEXT, senha_hash TEXT)")
    _executar_migration(conn, migration_053)
    conn.execute("INSERT INTO usuarios (id) VALUES (1)")
    conn.execute(
        "INSERT INTO log_auditoria (usuario_id, acao, entidade, entidade_id, dados_depois) "
        "VALUES (1, 'CREATE', 'pacientes', 1, '{}')"
    )
    try:
        conn.execute("UPDATE log_auditoria SET acao = 'DELETE' WHERE id = 1")
        raise AssertionError("trigger de imutabilidade não bloqueou UPDATE")
    except sqlite3.IntegrityError:
        pass
    try:
        conn.execute("DELETE FROM log_auditoria WHERE id = 1")
        raise AssertionError("trigger de imutabilidade não bloqueou DELETE")
    except sqlite3.IntegrityError:
        pass
    conn.close()


# ── get_connection — PRAGMAs de performance (Fase 1) ────────────────────────


def test_get_connection_aplica_pragmas_de_performance(tmp_path, monkeypatch):
    monkeypatch.setattr(app.database, "caminho_banco", lambda: tmp_path / "pragmas.db")
    conn = get_connection()
    try:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
        assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2  # MEMORY
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_otimizar_banco_executa_sem_erro(tmp_path, monkeypatch):
    monkeypatch.setattr(app.database, "caminho_banco", lambda: tmp_path / "optimize.db")
    otimizar_banco()
