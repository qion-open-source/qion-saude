from app.repositories import agendamentos as repo


def _seed(db) -> tuple[int, int]:
    """Insere usuário e paciente. Retorna (usuario_id=1, paciente_id=1)."""
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.commit()
    return 1, 1


def _inserir_agendamento(db, usuario_id: int, paciente_id: int, status: str = "agendado") -> int:
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, ?, '2026-12-10T09:00', '2026-12-10T09:30', ?)
        """,
        (usuario_id, paciente_id, status),
    )
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


# ── contar_por_status ─────────────────────────────────────────────────────────


def test_contar_por_status_todos_zero_sem_dados(db_conn):
    _seed(db_conn)
    resultado = repo.contar_por_status(1, None, None, db_conn)
    assert isinstance(resultado, dict)
    assert len(resultado) == 9
    assert all(v == 0 for v in resultado.values())


def test_contar_por_status_apos_insercao(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    _inserir_agendamento(db_conn, uid, pac_id, "concluido")
    resultado = repo.contar_por_status(uid, None, None, db_conn)
    assert resultado["agendado"] == 2
    assert resultado["concluido"] == 1
    assert resultado["cancelado"] == 0


# ── contar_lista ──────────────────────────────────────────────────────────────


def test_contar_lista_sem_filtros(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.contar_lista(uid, None, [], None, None, db_conn) == 1


def test_contar_lista_filtra_por_status(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    _inserir_agendamento(db_conn, uid, pac_id, "cancelado")
    assert repo.contar_lista(uid, None, ["agendado"], None, None, db_conn) == 1
    assert repo.contar_lista(uid, None, ["agendado", "cancelado"], None, None, db_conn) == 2


def test_contar_lista_status_tocado_sem_selecao_fica_vazio(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    assert repo.contar_lista(uid, None, [], None, None, db_conn, status_tocado=True) == 0


def test_contar_lista_sem_tocar_ignora_ausencia_de_status(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    assert repo.contar_lista(uid, None, [], None, None, db_conn, status_tocado=False) == 1


# ── listar_paginado ───────────────────────────────────────────────────────────


def test_listar_paginado_retorna_nome_paciente(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    rows = repo.listar_paginado(uid, None, [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["paciente_nome"] is not None


def test_listar_paginado_com_offset(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    _inserir_agendamento(db_conn, uid, pac_id)
    primeira = repo.listar_paginado(uid, None, [], None, None, 0, 1, db_conn)
    segunda = repo.listar_paginado(uid, None, [], None, None, 1, 1, db_conn)
    assert len(primeira) == 1
    assert len(segunda) == 1
    assert primeira[0]["id"] != segunda[0]["id"]


# ── contar_por_paciente / listar_por_paciente ──────────────────────────────────


def test_contar_por_paciente_filtra_corretamente(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.contar_por_paciente(pac_id, db_conn) == 2
    assert repo.contar_por_paciente(9999, db_conn) == 0


def test_contar_por_paciente_status_tocado_sem_selecao_fica_vazio(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    assert repo.contar_por_paciente(pac_id, db_conn, status_list=[], status_tocado=True) == 0
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, status_list=[], status_tocado=True)
    assert rows == []


def test_listar_por_paciente_retorna_campos_esperados(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "concluido")
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["status"] == "concluido"
    assert rows[0]["profissional_nome"] == "Prof"


def test_listar_por_paciente_paginacao(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    _inserir_agendamento(db_conn, uid, pac_id)
    primeira = repo.listar_por_paciente(pac_id, 0, 1, db_conn)
    segunda = repo.listar_por_paciente(pac_id, 1, 1, db_conn)
    assert len(primeira) == 1
    assert len(segunda) == 1
    assert primeira[0]["id"] != segunda[0]["id"]


def test_listar_por_paciente_filtra_por_status_list(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    _inserir_agendamento(db_conn, uid, pac_id, "concluido")
    assert repo.contar_por_paciente(pac_id, db_conn, status_list=["concluido"]) == 1
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, status_list=["concluido"])
    assert len(rows) == 1
    assert rows[0]["status"] == "concluido"


def test_listar_por_paciente_busca_por_observacoes(db_conn):
    uid, pac_id = _seed(db_conn)
    ag_id = _inserir_agendamento(db_conn, uid, pac_id)
    db_conn.execute("UPDATE agendamentos SET observacoes = 'Retorno pós-cirúrgico' WHERE id = ?", (ag_id,))
    db_conn.commit()
    assert repo.contar_por_paciente(pac_id, db_conn, busca="pos-cirurgico") == 1
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, busca="pos-cirurgico")
    assert len(rows) == 1
    assert repo.contar_por_paciente(pac_id, db_conn, busca="termo-inexistente") == 0


def test_listar_por_paciente_busca_por_nome_profissional(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.contar_por_paciente(pac_id, db_conn, busca="PROF") == 1
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, busca="prof")
    assert len(rows) == 1


def test_listar_por_paciente_busca_por_identidade_profissional(db_conn):
    uid, pac_id = _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-12345')")
    db_conn.commit()
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.contar_por_paciente(pac_id, db_conn, busca="12345") == 1
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, busca="12345")
    assert len(rows) == 1
    assert repo.listar_por_paciente(pac_id, 0, 10, db_conn, busca="99999") == []


# ── contar_lista / listar_paginado — busca_profissional ────────────────────────


def _seed_dois_profissionais(db) -> tuple[int, int, int]:
    """Além de _seed, cria um segundo profissional. Retorna (uid1, uid2, pac_id)."""
    uid1, pac_id = _seed(db)
    db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-111')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro Prof', '22222222222', 'op@op.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (3, 'op@op.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (2, 'CRM-222')")
    db.commit()
    return uid1, 2, pac_id


def test_contar_lista_e_listar_paginado_busca_profissional_por_nome(db_conn):
    uid1, uid2, pac_id = _seed_dois_profissionais(db_conn)
    _inserir_agendamento(db_conn, uid1, pac_id)
    _inserir_agendamento(db_conn, uid2, pac_id)
    assert repo.contar_lista(None, None, [], None, None, db_conn, busca_profissional="Outro") == 1
    rows = repo.listar_paginado(None, None, [], None, None, 0, 10, db_conn, busca_profissional="Outro")
    assert len(rows) == 1
    assert rows[0]["profissional_nome"] == "Outro Prof"


def test_contar_lista_e_listar_paginado_busca_profissional_por_identidade(db_conn):
    uid1, uid2, pac_id = _seed_dois_profissionais(db_conn)
    _inserir_agendamento(db_conn, uid1, pac_id)
    _inserir_agendamento(db_conn, uid2, pac_id)
    assert repo.contar_lista(None, None, [], None, None, db_conn, busca_profissional="CRM-222") == 1
    rows = repo.listar_paginado(None, None, [], None, None, 0, 10, db_conn, busca_profissional="CRM-222")
    assert len(rows) == 1
    assert rows[0]["profissional_identidade"] == "CRM-222"


def test_listar_paginado_retorna_colunas_profissional_mesmo_sem_busca(db_conn):
    uid, pac_id = _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-999')")
    db_conn.commit()
    _inserir_agendamento(db_conn, uid, pac_id)
    rows = repo.listar_paginado(uid, None, [], None, None, 0, 10, db_conn)
    assert rows[0]["profissional_nome"] == "Prof"
    assert rows[0]["profissional_identidade"] == "CRM-999"


def test_busca_profissional_nao_afeta_coluna_responsavel_legal(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    rows = repo.listar_paginado(uid, None, [], None, None, 0, 10, db_conn)
    assert rows[0]["responsavel_nome"] is None


def test_listar_por_paciente_filtra_por_data(db_conn):
    uid, pac_id = _seed(db_conn)
    ag1 = _inserir_agendamento(db_conn, uid, pac_id)
    db_conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, ?, '2026-12-20T09:00', '2026-12-20T09:30', 'agendado')
        """,
        (uid, pac_id),
    )
    db_conn.commit()
    assert repo.contar_por_paciente(pac_id, db_conn, data_inicio="2026-12-01", data_fim="2026-12-15") == 1
    rows = repo.listar_por_paciente(pac_id, 0, 10, db_conn, data_inicio="2026-12-01", data_fim="2026-12-15")
    assert len(rows) == 1
    assert rows[0]["id"] == ag1


# ── paciente_pertence_a_usuario ─────────────────────────────────────────────


def test_paciente_pertence_a_usuario_true(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.paciente_pertence_a_usuario(pac_id, uid, db_conn) is True


def test_paciente_pertence_a_usuario_false_sem_agendamento(db_conn):
    uid, pac_id = _seed(db_conn)
    assert repo.paciente_pertence_a_usuario(pac_id, uid, db_conn) is False


def test_paciente_pertence_a_usuario_false_agendamento_de_outro_usuario(db_conn):
    uid1, uid2, pac_id = _seed_dois_profissionais(db_conn)
    _inserir_agendamento(db_conn, uid2, pac_id)
    assert repo.paciente_pertence_a_usuario(pac_id, uid1, db_conn) is False


# ── pessoa_paciente_pertence_a_usuario (Perfil Clínico, item 1.26) ──────────


def test_pessoa_paciente_pertence_a_usuario_true_pela_pessoa_do_paciente(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.pessoa_paciente_pertence_a_usuario(2, uid, db_conn) is True


def test_pessoa_paciente_pertence_a_usuario_false_agendamento_de_outro_usuario(db_conn):
    uid1, uid2, pac_id = _seed_dois_profissionais(db_conn)
    _inserir_agendamento(db_conn, uid2, pac_id)
    assert repo.pessoa_paciente_pertence_a_usuario(2, uid1, db_conn) is False


def test_pessoa_paciente_pertence_a_usuario_false_pessoa_que_nao_e_paciente(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    assert repo.pessoa_paciente_pertence_a_usuario(1, uid, db_conn) is False


# ── contar_por_status — filtros de usuario_id/data ──────────────────────────


def test_contar_por_status_usuario_id_none_soma_todos(db_conn):
    uid1, uid2, pac_id = _seed_dois_profissionais(db_conn)
    _inserir_agendamento(db_conn, uid1, pac_id, "agendado")
    _inserir_agendamento(db_conn, uid2, pac_id, "agendado")
    resultado = repo.contar_por_status(None, None, None, db_conn)
    assert resultado["agendado"] == 2


def test_contar_por_status_filtro_data_inicio(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    resultado = repo.contar_por_status(uid, "2026-12-01", None, db_conn)
    assert resultado["agendado"] == 1


def test_contar_por_status_filtro_data_fim(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    resultado = repo.contar_por_status(uid, None, "2026-09-01", db_conn)
    assert resultado["agendado"] == 1


# ── contar_lista — filtros de busca/data ────────────────────────────────────


def _criar_paciente(conn, nome, cpf):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)", (nome, cpf, f"{cpf}@t.com"))
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    conn.commit()
    return conn.execute("SELECT id FROM pacientes WHERE pessoa_id = ?", (pessoa_id,)).fetchone()["id"]


def test_contar_lista_filtro_busca_por_nome_paciente(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    pac2_id = _criar_paciente(db_conn, "Zebra Contato", "33333333333")
    _inserir_agendamento(db_conn, uid, pac2_id)
    assert repo.contar_lista(uid, "pac", [], None, None, db_conn) == 1


def test_contar_lista_filtro_data_inicio(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    assert repo.contar_lista(uid, None, [], "2026-12-01", None, db_conn) == 1


def test_contar_lista_filtro_data_fim(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id)
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    assert repo.contar_lista(uid, None, [], None, "2026-09-01", db_conn) == 1


# ── listar_paginado — filtros de busca/data ─────────────────────────────────


def test_listar_paginado_filtro_busca_por_nome_paciente(db_conn):
    uid, pac_id = _seed(db_conn)
    ag1 = _inserir_agendamento(db_conn, uid, pac_id)
    pac2_id = _criar_paciente(db_conn, "Zebra Contato", "33333333333")
    _inserir_agendamento(db_conn, uid, pac2_id)
    rows = repo.listar_paginado(uid, "pac", [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag1


def test_listar_paginado_filtro_data_inicio(db_conn):
    uid, pac_id = _seed(db_conn)
    ag_novo = _inserir_agendamento(db_conn, uid, pac_id)
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    rows = repo.listar_paginado(uid, None, [], "2026-12-01", None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag_novo


def test_listar_paginado_filtro_data_fim(db_conn):
    uid, pac_id = _seed(db_conn)
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-08-01T09:00', '2026-08-01T09:30', 'agendado')",
        (uid, pac_id),
    )
    db_conn.commit()
    ag_antigo = db_conn.execute("SELECT id FROM agendamentos WHERE data_hora_inicio='2026-08-01T09:00'").fetchone()[
        "id"
    ]
    _inserir_agendamento(db_conn, uid, pac_id)
    rows = repo.listar_paginado(uid, None, [], None, "2026-09-01", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag_antigo


# ── listar_paginado — status_list / status_tocado ───────────────────────────


def test_listar_paginado_filtra_por_status_list(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    ag_cancelado = _inserir_agendamento(db_conn, uid, pac_id, "cancelado")
    rows = repo.listar_paginado(uid, None, ["cancelado"], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag_cancelado


def test_listar_paginado_status_tocado_sem_selecao_fica_vazio(db_conn):
    uid, pac_id = _seed(db_conn)
    _inserir_agendamento(db_conn, uid, pac_id, "agendado")
    rows = repo.listar_paginado(uid, None, [], None, None, 0, 10, db_conn, status_tocado=True)
    assert rows == []
