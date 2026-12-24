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


def test_migration_092_comeca_sem_imagens_da_tela_e_mantem_o_nome(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m092.db"))
    _aplicar(conn, _migrations(ate=91))
    conn.execute("UPDATE marca_config SET nome = 'Clínica Sol' WHERE id = 1")
    conn.commit()
    _aplicar(conn, _migrations(so=92))

    linha = conn.execute("SELECT nome, imagens_tela, imagens_versao FROM marca_config WHERE id = 1").fetchone()
    assert linha == ("Clínica Sol", 0, 0)


def test_migration_092_aceita_so_0_ou_1_em_imagens_tela(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m092b.db"))
    _aplicar(conn, _migrations(ate=92))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE marca_config SET imagens_tela = 2 WHERE id = 1")
