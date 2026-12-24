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


def test_migration_098_cria_tentativas_login_e_mantem_as_colunas_de_usuarios(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m098.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=97))
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Dr Fulano')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, tentativas_falha) VALUES (1, 'dr@t.com', 'x', 3)")
    conn.commit()

    _aplicar(conn, _migrations(so=98))

    colunas = {r["name"]: r for r in conn.execute("PRAGMA table_info(tentativas_login)")}
    assert list(colunas) == ["chave", "tentativas", "bloqueado_ate", "atualizado_em"]
    assert colunas["chave"]["pk"] == 1
    assert conn.execute("SELECT tentativas_falha FROM usuarios").fetchone()[0] == 3


def test_migration_098_pode_rodar_de_novo(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m098b.db"))
    _aplicar(conn, _migrations(ate=98))
    _aplicar(conn, _migrations(so=98))
