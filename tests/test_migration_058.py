import re
import sqlite3
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"

FINALIDADES_9 = (
    "confirmacao_agendamento",
    "lembrete_consulta",
    "envio_documento",
    "envio_documento_aceite",
    "mensagem_resposta",
    "mensagem_livre",
    "enviar_nova_senha",
    "enviar_convite",
    "recuperar_senha",
)


def _migrations_ordenadas():
    arquivos = [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)]
    return sorted(arquivos, key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)))


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


def test_migration_058_aplica_em_banco_novo(tmp_path):
    db_path = tmp_path / "novo.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _aplicar(conn, _migrations_ordenadas())

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []

    colunas_fila = {r["name"] for r in conn.execute("PRAGMA table_info(mensagem_fila)")}
    assert "finalidade" in colunas_fila

    conn.execute("SELECT 1 FROM documento_aceites")  # não deve levantar OperationalError

    indices = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    for nome in (
        "idx_wapp_tpl_nome",
        "idx_wapp_tpl_status",
        "uq_wapp_tpl_finalidade",
        "idx_documento_aceites_documento",
        "uq_documento_aceites_doc_wamid",
    ):
        assert nome in indices
    conn.close()


def test_migration_058_aplica_incrementalmente_e_preserva_dados(tmp_path):
    db_path = tmp_path / "existente.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    todas = _migrations_ordenadas()
    ate_057 = [f for f in todas if int(re.match(r"^(\d+)_", f.name).group(1)) <= 57]
    migration_058 = [f for f in todas if f.name.startswith("058_")]
    assert len(migration_058) == 1

    _aplicar(conn, ate_057)

    # Estado anterior: só 3 finalidades aceitas em wapp_templates; envio_documento_aceite falha.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """
            INSERT INTO wapp_templates
                (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
            VALUES ('tpl_meta_1', 'tpl_existente', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'envio_documento_aceite')
            """
        )
    conn.rollback()

    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl_meta_1', 'tpl_existente', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'envio_documento')
        """
    )
    conn.commit()

    colunas_fila_antes = {r["name"] for r in conn.execute("PRAGMA table_info(mensagem_fila)")}
    assert "finalidade" not in colunas_fila_antes

    _aplicar(conn, migration_058)

    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    assert fk_violations == []

    # Dado pré-existente preservado após a recriação de wapp_templates
    row = conn.execute("SELECT finalidade FROM wapp_templates WHERE template_id_meta = 'tpl_meta_1'").fetchone()
    assert row["finalidade"] == "envio_documento"

    colunas_fila_depois = {r["name"] for r in conn.execute("PRAGMA table_info(mensagem_fila)")}
    assert "finalidade" in colunas_fila_depois
    conn.close()


class TestCheckFinalidadeWappTemplates:
    def _conn(self, tmp_path):
        db_path = tmp_path / "check.db"
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _aplicar(conn, _migrations_ordenadas())
        return conn

    def _inserir(self, conn, meta_id, finalidade):
        conn.execute(
            """
            INSERT INTO wapp_templates
                (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
            VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', '[]', ?)
            """,
            (meta_id, meta_id, finalidade),
        )
        conn.commit()

    @pytest.mark.parametrize("finalidade", FINALIDADES_9)
    def test_aceita_as_9_finalidades(self, tmp_path, finalidade):
        conn = self._conn(tmp_path)
        self._inserir(conn, f"tpl_{finalidade}", finalidade)
        row = conn.execute(
            "SELECT finalidade FROM wapp_templates WHERE template_id_meta = ?",
            (f"tpl_{finalidade}",),
        ).fetchone()
        assert row["finalidade"] == finalidade
        conn.close()

    def test_rejeita_finalidade_invalida(self, tmp_path):
        conn = self._conn(tmp_path)
        with pytest.raises(sqlite3.IntegrityError):
            self._inserir(conn, "tpl_invalido", "finalidade_inexistente")
        conn.close()

    def test_permite_finalidade_nula(self, tmp_path):
        conn = self._conn(tmp_path)
        self._inserir(conn, "tpl_sem_finalidade", None)
        row = conn.execute(
            "SELECT finalidade FROM wapp_templates WHERE template_id_meta = 'tpl_sem_finalidade'"
        ).fetchone()
        assert row["finalidade"] is None
        conn.close()

    def test_unique_parcial_bloqueia_segundo_template_mesma_finalidade(self, tmp_path):
        conn = self._conn(tmp_path)
        self._inserir(conn, "tpl_x1", "recuperar_senha")
        with pytest.raises(sqlite3.IntegrityError):
            self._inserir(conn, "tpl_x2", "recuperar_senha")
        conn.close()

    def test_unique_parcial_permite_varios_templates_sem_finalidade(self, tmp_path):
        conn = self._conn(tmp_path)
        self._inserir(conn, "tpl_null_1", None)
        self._inserir(conn, "tpl_null_2", None)
        total = conn.execute("SELECT COUNT(*) AS n FROM wapp_templates").fetchone()["n"]
        assert total == 2
        conn.close()


class TestCheckFinalidadeMensagemFila:
    def _conn(self, tmp_path):
        db_path = tmp_path / "fila.db"
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _aplicar(conn, _migrations_ordenadas())
        conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Usuario Teste', 'u@teste.com')")
        conn.execute(
            "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) "
            "VALUES (1, 'u@teste.com', 'hash', 'administrador')"
        )
        conn.commit()
        return conn

    @pytest.mark.parametrize("finalidade", FINALIDADES_9)
    def test_aceita_as_9_finalidades(self, tmp_path, finalidade):
        conn = self._conn(tmp_path)
        conn.execute(
            "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'corpo', ?)",
            (finalidade,),
        )
        conn.commit()
        row = conn.execute("SELECT finalidade FROM mensagem_fila").fetchone()
        assert row["finalidade"] == finalidade
        conn.close()

    def test_rejeita_finalidade_invalida(self, tmp_path):
        conn = self._conn(tmp_path)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'corpo', 'invalida')")
        conn.close()

    def test_finalidade_nula_para_linhas_historicas(self, tmp_path):
        conn = self._conn(tmp_path)
        conn.execute("INSERT INTO mensagem_fila (usuario_id, corpo) VALUES (1, 'corpo')")
        conn.commit()
        row = conn.execute("SELECT finalidade FROM mensagem_fila").fetchone()
        assert row["finalidade"] is None
        conn.close()


class TestDocumentoAceites:
    def _conn(self, tmp_path):
        db_path = tmp_path / "aceites.db"
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _aplicar(conn, _migrations_ordenadas())
        conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Usuario Teste', 'u@teste.com')")
        conn.execute(
            "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) "
            "VALUES (1, 'u@teste.com', 'hash', 'administrador')"
        )
        conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Paciente Teste', 'p@teste.com')")
        conn.execute(
            "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo) "
            "VALUES (1, 2, 'Doc Teste', 'termo', 'conteudo')"
        )
        conn.execute(
            "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, 'corpo', 'envio_documento_aceite')"
        )
        conn.commit()
        return conn

    def test_insere_aceite_valido(self, tmp_path):
        conn = self._conn(tmp_path)
        conn.execute(
            "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
            "VALUES (1, 1, 'wamid.123', '5511999999999')"
        )
        conn.commit()
        row = conn.execute("SELECT * FROM documento_aceites").fetchone()
        assert row["documento_id"] == 1
        assert row["wamid"] == "wamid.123"
        conn.close()

    def test_idempotencia_por_documento_e_wamid(self, tmp_path):
        conn = self._conn(tmp_path)
        conn.execute(
            "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
            "VALUES (1, 1, 'wamid.dup', '5511999999999')"
        )
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
                "VALUES (1, 1, 'wamid.dup', '5511999999999')"
            )
        conn.close()

    def test_exige_wamid_e_numero(self, tmp_path):
        conn = self._conn(tmp_path)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, numero) VALUES (1, 1, '5511999999999')"
            )
        conn.close()

    def test_cascade_ao_remover_documento(self, tmp_path):
        conn = self._conn(tmp_path)
        conn.execute(
            "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
            "VALUES (1, 1, 'wamid.casc', '5511999999999')"
        )
        conn.commit()
        conn.execute("DELETE FROM documentos WHERE id = 1")
        conn.commit()
        total = conn.execute("SELECT COUNT(*) AS n FROM documento_aceites").fetchone()["n"]
        assert total == 0
        conn.close()
