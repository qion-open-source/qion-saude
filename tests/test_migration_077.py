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


def test_migration_077_cria_bsuid_vazio_nas_mensagens_antigas_e_indice(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m077.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=76))
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES ('w1', '+5511977776666', 'text', 'Oi', '{}', '0')"
    )
    conn.commit()
    _aplicar(conn, _migrations(so=77))
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(wapp_mensagens_recebidas)")}
    assert "bsuid" in colunas
    indices = {r["name"] for r in conn.execute("PRAGMA index_list(wapp_mensagens_recebidas)")}
    assert "idx_wapp_recv_bsuid" in indices
    row = conn.execute("SELECT bsuid FROM wapp_mensagens_recebidas WHERE wamid = 'w1'").fetchone()
    assert row["bsuid"] is None
