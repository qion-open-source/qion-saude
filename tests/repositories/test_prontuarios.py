from app.repositories import prontuarios as repo


def _seed(db, status: str = "em_atendimento") -> tuple[int, int, int]:
    """Insere usuário, paciente e agendamento. Retorna (ag_id, paciente_id=1, usuario_id=1)."""
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, '2026-12-10T09:00', '2026-12-10T09:30', ?)
        """,
        (status,),
    )
    db.commit()
    ag_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    return ag_id, 1, 1  # ag_id, paciente_id, usuario_id


def _inserir_prontuario(db, ag_id: int, paciente_id: int, usuario_id: int, conteudo: str = "texto") -> int:
    cur = db.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento)"
        " VALUES (?, ?, ?, ?, '2026-12-10')",
        (ag_id, paciente_id, usuario_id, conteudo),
    )
    db.commit()
    return cur.lastrowid


# ── criar_prontuario ──────────────────────────────────────────────────────────


def test_criar_prontuario_persiste_campos(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = repo.criar_prontuario(
        {
            "agendamento_id": ag_id,
            "paciente_id": pac_id,
            "usuario_id": uid,
            "conteudo": "<p>Queixa</p>",
            "data_atendimento": "2026-12-10",
        },
        db_conn,
    )
    db_conn.commit()
    row = db_conn.execute("SELECT * FROM prontuarios WHERE id=?", (pr_id,)).fetchone()
    assert row["agendamento_id"] == ag_id
    assert row["conteudo"] == "<p>Queixa</p>"
    assert row["assinado"] == 0


# ── listar_por_agendamento ────────────────────────────────────────────────────


def test_listar_por_agendamento_retorna_multiplos(db_conn):
    """Migration 027 permite múltiplos prontuários por agendamento."""
    ag_id, pac_id, uid = _seed(db_conn)
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "1ª versão")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "2ª versão")
    rows = repo.listar_por_agendamento(ag_id, db_conn)
    assert len(rows) == 2
    assert rows[0]["conteudo"] is not None


# ── contar_evolucao_paciente / listar_evolucao_paciente ────────────────────────


def test_listar_evolucao_paciente_agrupa_por_agendamento(db_conn):
    """Um agendamento com múltiplos prontuários gera um único card (linha) na Evolução."""
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "1ª versão")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "2ª versão")
    assert repo.contar_evolucao_paciente(pac_id, None, None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, None, None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["agendamento_id"] == ag_id
    assert rows[0]["profissional_nome"] == "Prof"


def test_listar_evolucao_paciente_filtra_por_paciente(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    assert repo.contar_evolucao_paciente(9999, None, None, None, db_conn) == 0
    assert repo.listar_evolucao_paciente(9999, None, None, None, 0, 10, db_conn) == []


def test_listar_evolucao_paciente_busca_normaliza_acentos_e_caixa(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "Queixa de cefaleia intensa")
    assert repo.contar_evolucao_paciente(pac_id, "CEFALÉIA", None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, "cefaleia", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.contar_evolucao_paciente(pac_id, "termo-inexistente", None, None, db_conn) == 0


def test_listar_evolucao_paciente_paginacao(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    db_conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, '2026-12-11T09:00', '2026-12-11T09:30', 'concluido')
        """
    )
    db_conn.commit()
    ag_id2 = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _inserir_prontuario(db_conn, ag_id2, pac_id, uid)
    assert repo.contar_evolucao_paciente(pac_id, None, None, None, db_conn) == 2
    primeira = repo.listar_evolucao_paciente(pac_id, None, None, None, 0, 1, db_conn)
    segunda = repo.listar_evolucao_paciente(pac_id, None, None, None, 1, 1, db_conn)
    assert len(primeira) == 1
    assert len(segunda) == 1
    assert primeira[0]["agendamento_id"] != segunda[0]["agendamento_id"]


def test_listar_evolucao_paciente_exclui_status_nao_concluido(db_conn):
    """Regressão do bug do contador: agendamento fora de 'concluido' não deve contar/listar."""
    ag_id, pac_id, uid = _seed(db_conn, status="agendado")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid, "Queixa de cefaleia intensa")
    assert repo.contar_evolucao_paciente(pac_id, "cefaleia", None, None, db_conn) == 0
    assert repo.listar_evolucao_paciente(pac_id, "cefaleia", None, None, 0, 10, db_conn) == []


def test_listar_evolucao_paciente_busca_por_codigo_servico(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta')")
    db_conn.execute("INSERT INTO agendamento_servicos (agendamento_id, servico_id) VALUES (?, 1)", (ag_id,))
    db_conn.commit()
    assert repo.contar_evolucao_paciente(pac_id, "CONS", None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, "CONS", None, None, 0, 10, db_conn)
    assert len(rows) == 1


def test_listar_evolucao_paciente_busca_por_descricao_servico(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta Avaliação')")
    db_conn.execute("INSERT INTO agendamento_servicos (agendamento_id, servico_id) VALUES (?, 1)", (ag_id,))
    db_conn.commit()
    assert repo.contar_evolucao_paciente(pac_id, "AVALIACAO", None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, "avaliação", None, None, 0, 10, db_conn)
    assert len(rows) == 1


def test_listar_evolucao_paciente_busca_por_nome_profissional(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    assert repo.contar_evolucao_paciente(pac_id, "PROF", None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, "prof", None, None, 0, 10, db_conn)
    assert len(rows) == 1


def test_listar_evolucao_paciente_busca_por_identidade_profissional(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-12345')")
    db_conn.commit()
    assert repo.contar_evolucao_paciente(pac_id, "12345", None, None, db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, "12345", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.listar_evolucao_paciente(pac_id, "99999", None, None, 0, 10, db_conn) == []


def test_listar_evolucao_paciente_busca_nao_filtra_mais_por_data_atendimento(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    assert repo.contar_evolucao_paciente(pac_id, "2026-12-10", None, None, db_conn) == 0
    assert repo.listar_evolucao_paciente(pac_id, "2026-12-10", None, None, 0, 10, db_conn) == []


def test_listar_evolucao_paciente_filtra_por_data(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    db_conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, '2026-12-20T09:00', '2026-12-20T09:30', 'concluido')
        """
    )
    db_conn.commit()
    ag_id2 = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _inserir_prontuario(db_conn, ag_id2, pac_id, uid)
    assert repo.contar_evolucao_paciente(pac_id, None, "2026-12-01", "2026-12-15", db_conn) == 1
    rows = repo.listar_evolucao_paciente(pac_id, None, "2026-12-01", "2026-12-15", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["agendamento_id"] == ag_id


# ── existe_por_agendamento ────────────────────────────────────────────────────


def test_existe_por_agendamento_true_com_prontuario(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    assert repo.existe_por_agendamento(ag_id, db_conn) is True


def test_existe_por_agendamento_false_sem_prontuario(db_conn):
    ag_id, pac_id, uid = _seed(db_conn, status="concluido")
    assert repo.existe_por_agendamento(ag_id, db_conn) is False


# ── buscar_por_id ─────────────────────────────────────────────────────────────


def test_buscar_por_id_retorna_dados(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid, "conteúdo X")
    row = repo.buscar_por_id(pr_id, db_conn)
    assert row is not None
    assert row["conteudo"] == "conteúdo X"


def test_buscar_por_id_retorna_none_inexistente(db_conn):
    assert repo.buscar_por_id(9999, db_conn) is None


# ── atualizar_conteudo ────────────────────────────────────────────────────────


def test_atualizar_conteudo_modifica_registro(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid, "original")
    repo.atualizar_conteudo(pr_id, "atualizado", db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(pr_id, db_conn)["conteudo"] == "atualizado"


# ── assinar ───────────────────────────────────────────────────────────────────


def test_assinar_atualiza_flags(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    repo.assinar(pr_id, uid, "abc123", db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pr_id, db_conn)
    assert row["assinado"] == 1
    assert row["hash_assinatura"] == "abc123"
    assert row["assinado_por"] == uid


# ── remover_prontuario ────────────────────────────────────────────────────────


def test_remover_exclui_registro(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    repo.remover_prontuario(pr_id, db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(pr_id, db_conn) is None


# ── modelos ───────────────────────────────────────────────────────────────────


def test_contar_modelos_inicial_zero(db_conn):
    assert repo.contar_modelos(db_conn) == 0


def test_criar_modelo_persiste(db_conn):
    mid = repo.criar_modelo("Anamnese", "Desc", "<p>HTML</p>", db_conn)
    db_conn.commit()
    assert isinstance(mid, int)
    assert repo.contar_modelos(db_conn) == 1


def test_listar_modelos_paginado(db_conn):
    repo.criar_modelo("Alpha", "Desc", "HTML", db_conn)
    repo.criar_modelo("Beta", "Desc", "HTML", db_conn)
    db_conn.commit()
    rows = repo.listar_modelos_paginado(db_conn, offset=0, limit=10)
    assert len(rows) == 2
    assert rows[0]["titulo"] == "Alpha"


def test_buscar_modelos_por_texto_filtra(db_conn):
    repo.criar_modelo("Avaliação Postural", "Fisio", "HTML", db_conn)
    repo.criar_modelo("Outro Modelo", "X", "HTML", db_conn)
    db_conn.commit()
    rows = repo.buscar_modelos_por_texto("postural", db_conn)
    assert len(rows) == 1
    assert "Avaliação" in rows[0]["titulo"]


def test_buscar_modelo_por_id_retorna_none_inexistente(db_conn):
    assert repo.buscar_modelo_por_id(9999, db_conn) is None


def test_atualizar_modelo_modifica_campos(db_conn):
    mid = repo.criar_modelo("Original", "Desc", "HTML", db_conn)
    db_conn.commit()
    repo.atualizar_modelo(mid, "Atualizado", "Nova desc", "Novo HTML", db_conn)
    db_conn.commit()
    row = repo.buscar_modelo_por_id(mid, db_conn)
    assert row["titulo"] == "Atualizado"
    assert row["descricao"] == "Nova desc"


def test_definir_ativo_modelo_grava_o_valor(db_conn):
    mid = repo.criar_modelo("Modelo", "D", "H", db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(mid, db_conn)["ativo"] == 1
    repo.definir_ativo_modelo(mid, False, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(mid, db_conn)["ativo"] == 0
    repo.definir_ativo_modelo(mid, True, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(mid, db_conn)["ativo"] == 1


# ── limpar_assinatura / limpar_assinaturas_agendamento ────────────────────────


def test_limpar_assinatura_zera_os_4_campos(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    repo.assinar(pr_id, uid, "hash123", db_conn)
    db_conn.commit()
    repo.limpar_assinatura(pr_id, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pr_id, db_conn)
    assert row["assinado"] == 0
    assert row["assinado_em"] is None
    assert row["assinado_por"] is None
    assert row["hash_assinatura"] is None


def test_limpar_assinaturas_agendamento_isolado_por_agendamento(db_conn):
    ag_id, pac_id, uid = _seed(db_conn)
    pr_id = _inserir_prontuario(db_conn, ag_id, pac_id, uid)
    repo.assinar(pr_id, uid, "hash1", db_conn)
    db_conn.commit()

    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, '2026-12-11T09:00', '2026-12-11T09:30', 'em_atendimento')"
    )
    db_conn.commit()
    ag2_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    pr2_id = _inserir_prontuario(db_conn, ag2_id, pac_id, uid)
    repo.assinar(pr2_id, uid, "hash2", db_conn)
    db_conn.commit()

    repo.limpar_assinaturas_agendamento(ag_id, db_conn)
    db_conn.commit()

    row1 = repo.buscar_por_id(pr_id, db_conn)
    row2 = repo.buscar_por_id(pr2_id, db_conn)
    assert row1["assinado"] == 0
    assert row1["assinado_em"] is None
    assert row1["assinado_por"] is None
    assert row1["hash_assinatura"] is None
    assert row2["assinado"] == 1


# ── modelos de prontuário — busca e normalização ─────────────────────────────


def test_contar_modelos_filtro_busca_por_titulo(db_conn):
    repo.criar_modelo("Avaliação Postural", "Fisio", "HTML", db_conn)
    repo.criar_modelo("Outro Modelo", "X", "HTML", db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn, busca="postural") == 1


def test_contar_modelos_filtro_busca_por_descricao(db_conn):
    repo.criar_modelo("Modelo A", "Descrição especial", "HTML", db_conn)
    repo.criar_modelo("Modelo B", "Outra coisa", "HTML", db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn, busca="especial") == 1


def test_listar_modelos_paginado_filtro_busca(db_conn):
    repo.criar_modelo("Avaliação Postural", "Fisio", "HTML", db_conn)
    repo.criar_modelo("Outro Modelo", "X", "HTML", db_conn)
    db_conn.commit()
    rows = repo.listar_modelos_paginado(db_conn, busca="postural")
    assert len(rows) == 1
    assert rows[0]["titulo"] == "Avaliação Postural"


def test_buscar_modelos_por_titulos_normalizados_mistura(db_conn):
    repo.criar_modelo("Avaliação Médica", "D", "H", db_conn)
    db_conn.commit()
    resultado = repo.buscar_modelos_por_titulos_normalizados(["avaliacao medica", "inexistente"], db_conn)
    assert set(resultado.keys()) == {"avaliacao medica"}
    assert "id" in resultado["avaliacao medica"]
    assert "ativo" in resultado["avaliacao medica"]


def test_upsert_modelo_insere_quando_nao_existe(db_conn):
    repo.upsert_modelo({"titulo": "Novo Modelo", "descricao": "Desc", "conteudo": "HTML"}, db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn, busca="Novo Modelo") == 1


def test_upsert_modelo_atualiza_quando_ja_existe(db_conn):
    mid = repo.criar_modelo("Modelo Existente", "Desc", "HTML", db_conn)
    db_conn.commit()
    repo.upsert_modelo({"titulo": "modelo existente", "descricao": "Nova desc", "conteudo": "Novo HTML"}, db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn) == 1
    modelo = repo.buscar_modelo_por_id(mid, db_conn)
    assert modelo["conteudo"] == "Novo HTML"
