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


def test_migration_076_liga_as_enviadas_sem_pessoa_a_quem_tem_o_numero(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m076.db"))
    conn.row_factory = sqlite3.Row
    _aplicar(conn, _migrations(ate=75))
    clinico = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('CLINICO')").lastrowid
    uid = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'c@c.com', 'h')", (clinico,)
    ).lastrowid
    pid = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('ANA', '+5511988887777')").lastrowid
    outra = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('BIA', '+5511900001111')").lastrowid
    for corpo, numero, status, pessoa_id in [
        ("m1", "+551188887777", "enviado", None),
        ("m2", "+5511988887777", "falhou", None),
        ("m3", "+5511988887777", "pendente", None),
        ("m4", "+5511977776666", "enviado", None),
        ("m5", "+5511988887777", "enviado", outra),
    ]:
        conn.execute(
            "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, numero_destino, status) VALUES (?, ?, ?, ?, ?)",
            (uid, pessoa_id, corpo, numero, status),
        )
    conn.commit()
    _aplicar(conn, _migrations(so=76))
    linhas = conn.execute("SELECT corpo, pessoa_id FROM mensagem_fila ORDER BY corpo").fetchall()
    assert [tuple(r) for r in linhas] == [("m1", pid), ("m2", pid), ("m3", None), ("m4", None), ("m5", outra)]
