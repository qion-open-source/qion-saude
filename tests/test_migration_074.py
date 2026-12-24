import re
import sqlite3
from pathlib import Path

from app.whatsapp.phone_validator import normalizar_e164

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


def test_migration_074_poe_o_telefone_em_e164_e_liga_as_recebidas(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m074.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations(ate=73))
    antes = ["(31) 98429-4661", "31 3333-4444", "11.98765.4321", "+5511988887777", "123", "abc", None]
    sql = "INSERT INTO pessoas (nome_completo, telefone) VALUES ('P', ?)"
    ids = [conn.execute(sql, (t,)).lastrowid for t in antes]
    _recebida(conn, "w1", "+553184294661")
    _recebida(conn, "w2", "+553133334444")
    _recebida(conn, "w3", "+5511977776666")
    conn.commit()

    _aplicar(conn, _migrations(so=74))

    depois = [conn.execute("SELECT telefone FROM pessoas WHERE id = ?", (i,)).fetchone()[0] for i in ids]
    assert depois == ["+5531984294661", "+553133334444", "+5511987654321", "+5511988887777", "123", "abc", None]
    for original, novo in zip(antes, depois, strict=True):
        if original and novo != original:
            assert normalizar_e164(original) == novo
    linhas = conn.execute("SELECT wamid, pessoa_id FROM wapp_mensagens_recebidas ORDER BY wamid")
    assert [tuple(r) for r in linhas.fetchall()] == [("w1", ids[0]), ("w2", ids[1]), ("w3", None)]
