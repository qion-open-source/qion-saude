import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"


def _migrations_ordenadas():
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted(arquivos, key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)))


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def test_migration_054_aplica_em_banco_novo(tmp_path):
    db_path = tmp_path / "novo.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []

    colunas_profissional = {r["name"] for r in conn.execute("PRAGMA table_info(profissional)")}
    assert "percentual_comissao" in colunas_profissional

    colunas_agendamentos = {r["name"] for r in conn.execute("PRAGMA table_info(agendamentos)")}
    assert "operadora_id" in colunas_agendamentos

    colunas_servicos = {r["name"] for r in conn.execute("PRAGMA table_info(servicos)")}
    assert "valor_unitario" in colunas_servicos

    for tabela in ("operadoras", "categorias_financeiras", "transacoes_financeiras", "transacao_agendamentos"):
        conn.execute(f"SELECT 1 FROM {tabela}")  # não deve levantar OperationalError

    categorias = {r["nome"]: r["sistema"] for r in conn.execute("SELECT nome, sistema FROM categorias_financeiras")}
    assert categorias["Atendimentos"] == 1
    assert categorias["Comissões"] == 1
    assert categorias["Serviços"] == 0
    conn.close()


def test_migration_054_aplica_incrementalmente_sobre_banco_ja_na_053(tmp_path):
    db_path = tmp_path / "existente.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    todas = _migrations_ordenadas()
    ate_053 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 53]
    migration_054 = [f for f in todas if f.name.startswith("054_")]
    assert len(migration_054) == 1

    _aplicar(conn, ate_053)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "operadoras" not in tabelas_antes
    assert "transacoes_financeiras" not in tabelas_antes

    _aplicar(conn, migration_054)

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []
    tabelas_depois = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "operadoras" in tabelas_depois
    assert "categorias_financeiras" in tabelas_depois
    assert "transacoes_financeiras" in tabelas_depois
    assert "transacao_agendamentos" in tabelas_depois
    conn.close()
