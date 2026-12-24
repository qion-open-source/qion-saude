import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"

FINALIDADES_10 = (
    "confirmacao_agendamento",
    "lembrete_consulta",
    "envio_documento",
    "envio_documento_aceite",
    "mensagem_resposta",
    "mensagem_livre",
    "enviar_nova_senha",
    "enviar_convite",
    "recuperar_senha",
    "envio_cobranca",
)


def _migrations_ordenadas():
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted(arquivos, key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)))


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def _conn(tmp_path, nome):
    conn = sqlite3.connect(str(tmp_path / nome))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _seed_usuario(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('U', '1', 'u@u.com')")
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'u@u.com', 'x', 'administrador')"
    )
    conn.commit()


def test_migration_065_aplica_em_banco_novo_e_fk_ok(tmp_path):
    conn = _conn(tmp_path, "novo.db")
    _aplicar(conn, _migrations_ordenadas())
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    # colunas de mensagem_fila preservadas integralmente
    colunas = {r["name"] for r in conn.execute("PRAGMA table_info(mensagem_fila)")}
    assert colunas >= {
        "id",
        "usuario_id",
        "pessoa_id",
        "corpo",
        "anexos",
        "agendado_para",
        "tentativas",
        "max_tentativas",
        "status",
        "erro_mensagem",
        "enviado_em",
        "cancelado_em",
        "criado_em",
        "wamid",
        "tipo",
        "template_nome",
        "template_params",
        "numero_destino",
        "doc_arquivo_id",
        "finalidade",
    }
    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    for nome in ("uq_mensagem_fila_wamid", "idx_mensagem_fila_usuario", "uq_wapp_tpl_finalidade"):
        assert nome in indices
    conn.close()


@pytest.mark.parametrize("finalidade", FINALIDADES_10)
def test_wapp_templates_aceita_as_10_finalidades(tmp_path, finalidade):
    conn = _conn(tmp_path, f"tpl_{finalidade}.db")
    _aplicar(conn, _migrations_ordenadas())
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', '[]', ?)",
        (f"m_{finalidade}", finalidade, finalidade),
    )
    conn.commit()
    assert conn.execute("SELECT finalidade FROM wapp_templates").fetchone()["finalidade"] == finalidade
    conn.close()


@pytest.mark.parametrize("finalidade", FINALIDADES_10)
def test_mensagem_fila_aceita_as_10_finalidades(tmp_path, finalidade):
    conn = _conn(tmp_path, f"fila_{finalidade}.db")
    _aplicar(conn, _migrations_ordenadas())
    _seed_usuario(conn)
    conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'c', ?)", (finalidade,))
    conn.commit()
    assert conn.execute("SELECT finalidade FROM mensagem_fila").fetchone()["finalidade"] == finalidade
    conn.close()


def test_finalidade_invalida_rejeitada_em_ambas_as_tabelas(tmp_path):
    conn = _conn(tmp_path, "inval.db")
    _aplicar(conn, _migrations_ordenadas())
    _seed_usuario(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
            "VALUES ('mx', 'x', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'nao_existe')"
        )
    conn.rollback()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'c', 'nao_existe')")
    conn.close()


def test_incremental_preserva_dados_de_mensagem_fila_e_templates(tmp_path):
    conn = _conn(tmp_path, "incr.db")
    todas = _migrations_ordenadas()
    ate_064 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 64]
    migration_065 = [f for f in todas if f.name.startswith("065_")]
    assert len(migration_065) == 1

    _aplicar(conn, ate_064)
    _seed_usuario(conn)
    conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade, wamid) "
        "VALUES (1, 'antiga', 'lembrete_consulta', 'w1')"
    )
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('m1', 'tpl', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'recuperar_senha')"
    )
    conn.commit()

    # antes da 065: envio_cobranca é rejeitada
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'c', 'envio_cobranca')")
    conn.rollback()

    _aplicar(conn, migration_065)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    fila = conn.execute("SELECT corpo, finalidade, wamid FROM mensagem_fila WHERE id = 1").fetchone()
    assert (fila["corpo"], fila["finalidade"], fila["wamid"]) == ("antiga", "lembrete_consulta", "w1")
    tpl = conn.execute("SELECT nome, finalidade FROM wapp_templates WHERE template_id_meta = 'm1'").fetchone()
    assert (tpl["nome"], tpl["finalidade"]) == ("tpl", "recuperar_senha")

    # depois da 065: envio_cobranca é aceita nas duas tabelas
    conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'nova', 'envio_cobranca')")
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('m2', 'cobranca', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'envio_cobranca')"
    )
    conn.commit()
    conn.close()
