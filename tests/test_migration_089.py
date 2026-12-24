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


# Item 24.45: os lotes executados antes viram a origem "Importação inicial", com as chaves de pessoas a documentos.
def test_migration_089_guarda_as_chaves_dos_lotes_executados(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m089.db"))
    _aplicar(conn, _migrations(ate=88))
    conn.executemany(
        "INSERT INTO implantacao_lotes (id, modo, status, pacote_hash) VALUES (?, ?, ?, ?)",
        [(1, "dry_run", "concluido", "h"), (2, "executar", "concluido", "h"), (3, "executar", "falhou", "h2")],
    )
    conn.executemany(
        "INSERT INTO implantacao_mapa (lote_id, entidade, chave_legada, id_qion) VALUES (?, ?, ?, ?)",
        [
            (2, "profissionais", "P1", 1),
            (2, "pessoas", "10", 5),
            (2, "agendamentos", "20", 7),
            (3, "pessoas", "10", 9),
        ],
    )
    conn.commit()

    _aplicar(conn, _migrations(so=89))

    origens = conn.execute("SELECT id, nome FROM implantacao_origens").fetchall()
    assert [nome for _id, nome in origens] == ["Importação inicial"]
    origem_id = origens[0][0]
    lotes = conn.execute("SELECT id, origem_id FROM implantacao_lotes ORDER BY id").fetchall()
    assert lotes == [(1, None), (2, origem_id), (3, None)]
    chaves = conn.execute(
        "SELECT origem_id, entidade, chave_legada, id_qion, lote_id FROM implantacao_chaves ORDER BY entidade"
    ).fetchall()
    assert chaves == [(origem_id, "agendamentos", "20", 7, 2), (origem_id, "pessoas", "10", 5, 2)]


def test_migration_089_sem_lote_executado_nao_cria_origem(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m089v.db"))
    _aplicar(conn, _migrations(ate=88))
    conn.execute("INSERT INTO implantacao_lotes (modo, status, pacote_hash) VALUES ('dry_run', 'concluido', 'h')")
    conn.commit()

    _aplicar(conn, _migrations(so=89))

    assert conn.execute("SELECT COUNT(*) FROM implantacao_origens").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM implantacao_chaves").fetchone()[0] == 0
