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


def test_migration_056_aplica_em_banco_novo(tmp_path):
    db_path = tmp_path / "novo.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []

    for tabela in ("pop_categorias", "pop_modelos"):
        conn.execute(f"SELECT 1 FROM {tabela}")  # não deve levantar OperationalError

    categorias = {r["nome"] for r in conn.execute("SELECT nome FROM pop_categorias")}
    assert categorias == {
        "Biossegurança",
        "Limpeza e Desinfecção",
        "Gestão de Resíduos (PGRSS)",
        "Atendimento Clínico",
        "Emergências",
        "Armazenamento de Medicamentos",
    }
    for row in conn.execute("SELECT ativo FROM pop_categorias"):
        assert row["ativo"] == 1
    conn.close()


def test_migration_056_aplica_incrementalmente_sobre_banco_ja_na_055(tmp_path):
    db_path = tmp_path / "existente.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    todas = _migrations_ordenadas()
    ate_055 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 55]
    migration_056 = [f for f in todas if f.name.startswith("056_")]
    assert len(migration_056) == 1

    _aplicar(conn, ate_055)
    tabelas_antes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "pop_categorias" not in tabelas_antes
    assert "pop_modelos" not in tabelas_antes

    _aplicar(conn, migration_056)

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []
    tabelas_depois = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "pop_categorias" in tabelas_depois
    assert "pop_modelos" in tabelas_depois
    conn.close()


def test_migration_056_unicidade_codigo_pop_e_nome_categoria(tmp_path):
    db_path = tmp_path / "unicidade.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    conn.execute(
        "INSERT INTO pop_modelos (categoria_id, codigo_pop, titulo, conteudo) "
        "VALUES (1, 'POP-BIO-001', 'Higienização de mãos', '<p>conteudo</p>')"
    )
    conn.commit()

    try:
        conn.execute(
            "INSERT INTO pop_modelos (categoria_id, codigo_pop, titulo, conteudo) "
            "VALUES (1, 'POP-BIO-001', 'Outro título', '<p>conteudo</p>')"
        )
        raise AssertionError("deveria ter levantado IntegrityError por codigo_pop duplicado")
    except sqlite3.IntegrityError:
        conn.rollback()

    try:
        conn.execute("INSERT INTO pop_categorias (nome) VALUES ('Biossegurança')")
        raise AssertionError("deveria ter levantado IntegrityError por nome de categoria duplicado")
    except sqlite3.IntegrityError:
        conn.rollback()

    conn.close()
