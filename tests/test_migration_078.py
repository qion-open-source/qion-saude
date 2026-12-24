import re
import sqlite3
from pathlib import Path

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


def test_migration_078_cria_tipo_vazio_nas_ocorrencias_antigas(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m078.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=77))
    conn.execute("INSERT INTO implantacao_lotes (modo, pacote_hash) VALUES ('dry_run', 'h1')")
    lote_id = conn.execute("SELECT id FROM implantacao_lotes").fetchone()["id"]
    conn.execute(
        "INSERT INTO implantacao_ocorrencias (lote_id, entidade, linha, severidade, campo, mensagem) "
        "VALUES (?, 'pessoas', 2, 'erro', 'cpf', 'CPF 123 inválido')",
        (lote_id,),
    )
    conn.commit()
    _aplicar(conn, _migrations(so=78))
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(implantacao_ocorrencias)")}
    assert "tipo" in colunas
    row = conn.execute("SELECT tipo, mensagem FROM implantacao_ocorrencias").fetchone()
    assert row["tipo"] is None
    assert row["mensagem"] == "CPF 123 inválido"
