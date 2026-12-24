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


def _recebida(conn, wamid, de_numero):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero),
    )


def test_migration_071_poe_o_mais_e_liga_a_pessoa_cadastrada(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m071.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=70))
    pid = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana', '+5511988887777')").lastrowid
    _recebida(conn, "w1", "5511988887777")
    _recebida(conn, "w2", "5511977776666")
    _recebida(conn, "w3", "+5511966665555")
    conn.commit()

    _aplicar(conn, _migrations(so=71))

    linhas = conn.execute("SELECT wamid, de_numero, pessoa_id FROM wapp_mensagens_recebidas ORDER BY wamid")
    assert [tuple(r) for r in linhas.fetchall()] == [
        ("w1", "+5511988887777", pid),
        ("w2", "+5511977776666", None),
        ("w3", "+5511966665555", None),
    ]
