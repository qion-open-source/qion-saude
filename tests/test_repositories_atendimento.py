import sqlite3

from app.repositories.atendimento import enfileirar_mensagem


def _inserir_dados_base(conn: sqlite3.Connection) -> tuple[int, int, int]:
    """Insere pessoa e template mínimos; retorna (pessoa_id, agendamento_id, usuario_id)."""
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Paciente Teste', 'p@ex.com')")
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Prof Teste', 'prof@ex.com')")
    prof_pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'prof@ex.com', 'x')",
        (prof_pessoa_id,),
    )
    usuario_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, ?, '2026-07-01T09:00:00', '2026-07-01T09:30:00', 'agendado')
        """,
        (usuario_id, paciente_id),
    )
    agendamento_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl01', 'confirmacao', 'pt_BR', 'UTILITY', 'APPROVED', '[]',
                'confirmacao_agendamento')
        """
    )
    conn.commit()
    return pessoa_id, agendamento_id, usuario_id


class TestEnfileirarMensagem:
    def test_agendado_para_none_usa_fallback_e_nao_levanta_integrity_error(self, db_conn):
        """A-R-001: agendado_para=None deve usar _agora() como fallback, evitando NOT NULL violation."""
        pessoa_id, agendamento_id, usuario_id = _inserir_dados_base(db_conn)

        enfileirar_mensagem(
            usuario_id=usuario_id,
            pessoa_id=pessoa_id,
            numero_destino="+5511999999999",
            tipo="agendamento",
            agendamento_id=agendamento_id,
            agendado_para=None,
            conn=db_conn,
            variaveis=["Paciente Teste", "01/07/2026 às 09:00", "Prof Teste", "Endereço Teste"],
        )

        row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
        assert row is not None, "Mensagem não foi inserida"
        assert row["agendado_para"] is not None, "agendado_para ficou NULL após fallback"

    def test_agendado_para_explicito_e_preservado(self, db_conn):
        """Quando agendado_para é fornecido, o valor deve ser preservado."""
        pessoa_id, agendamento_id, usuario_id = _inserir_dados_base(db_conn)
        data_esperada = "2026-07-01T08:00:00"

        enfileirar_mensagem(
            usuario_id=usuario_id,
            pessoa_id=pessoa_id,
            numero_destino="+5511999999999",
            tipo="agendamento",
            agendamento_id=agendamento_id,
            agendado_para=data_esperada,
            conn=db_conn,
            variaveis=["Paciente Teste", "01/07/2026 às 09:00", "Prof Teste", "Endereço Teste"],
        )

        row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
        assert row["agendado_para"] == data_esperada
