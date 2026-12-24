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


def test_migration_093_comeca_sem_nome_de_arquivo(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m093.db"))
    _aplicar(conn, _migrations(ate=93))

    linha = conn.execute("SELECT imagens_tela, icone_arquivo, logo_arquivo FROM marca_config WHERE id = 1").fetchone()
    assert linha == (0, None, None)


def test_migration_093_da_nome_as_imagens_ja_aplicadas_pela_tela(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m093b.db"))
    _aplicar(conn, _migrations(ate=92))
    conn.execute("UPDATE marca_config SET imagens_tela = 1, imagens_versao = 2 WHERE id = 1")
    conn.commit()
    _aplicar(conn, _migrations(so=93))

    linha = conn.execute("SELECT imagens_versao, icone_arquivo, logo_arquivo FROM marca_config WHERE id = 1").fetchone()
    assert linha == (2, "icone.png", "logo.png")
