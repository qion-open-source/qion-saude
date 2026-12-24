from app.repositories import servicos as repo


def _criar(db, codigo: str = "S001", descricao: str = "Serviço A", valor_unitario: float = 0) -> int:
    sid = repo.criar_servico(codigo, descricao, valor_unitario, db)
    db.commit()
    return sid


# ── criar_servico ─────────────────────────────────────────────────────────────


def test_criar_servico_persiste(db_conn):
    sid = _criar(db_conn)
    assert isinstance(sid, int)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["codigo"] == "S001"
    assert row["ativo"] == 1


def test_criar_servico_persiste_valor_unitario(db_conn):
    sid = _criar(db_conn, valor_unitario=150.5)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 150.5


def test_criar_servico_sem_valor_grava_zero(db_conn):
    sid = _criar(db_conn)
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["valor_unitario"] == 0


# ── atualizar_servico ─────────────────────────────────────────────────────────


def test_atualizar_servico_modifica_campos(db_conn):
    sid = _criar(db_conn)
    repo.atualizar_servico(sid, "S001", "Atualizado", 0, db_conn)
    db_conn.commit()
    assert repo.buscar_servico_por_id(sid, db_conn)["descricao"] == "Atualizado"


# ── definir_ativo ─────────────────────────────────────────────────────────────


def test_definir_ativo_desativa_e_reativa(db_conn):
    sid = _criar(db_conn)
    repo.definir_ativo(sid, False, db_conn)
    db_conn.commit()
    assert repo.buscar_servico_por_id(sid, db_conn)["ativo"] == 0
    repo.definir_ativo(sid, True, db_conn)
    db_conn.commit()
    assert repo.buscar_servico_por_id(sid, db_conn)["ativo"] == 1


# ── upsert_servico ────────────────────────────────────────────────────────────


def test_upsert_insere_novo(db_conn):
    repo.upsert_servico("U001", "Novo via upsert", db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='U001'").fetchone()
    assert row["descricao"] == "Novo via upsert"


def test_upsert_atualiza_existente_idempotente(db_conn):
    _criar(db_conn, "U001", "Original")
    repo.upsert_servico("U001", "Atualizado via upsert", db_conn)
    db_conn.commit()
    count = db_conn.execute("SELECT COUNT(*) FROM servicos WHERE codigo='U001'").fetchone()[0]
    assert count == 1
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='U001'").fetchone()
    assert row["descricao"] == "Atualizado via upsert"


def test_upsert_nao_altera_valor_unitario_ja_cadastrado(db_conn):
    """Regressão: reimportar um código existente via CSV/implantação não deve zerar
    um valor_unitario já cadastrado pela UI — upsert_servico só atualiza descricao."""
    _criar(db_conn, "U002", "Original", valor_unitario=99.9)
    repo.upsert_servico("U002", "Nova descrição via reimportação", db_conn)
    db_conn.commit()
    row = repo.buscar_servico_por_id(
        db_conn.execute("SELECT id FROM servicos WHERE codigo='U002'").fetchone()["id"], db_conn
    )
    assert row["descricao"] == "Nova descrição via reimportação"
    assert row["valor_unitario"] == 99.9


# ── set_exibir_agendamento ────────────────────────────────────────────────────


def test_set_exibir_agendamento_ativa_flag(db_conn):
    sid = _criar(db_conn)
    repo.set_exibir_agendamento(sid, 1, db_conn)
    db_conn.commit()
    row = repo.buscar_servico_por_id(sid, db_conn)
    assert row["exibir_agendamento"] == 1


def test_set_exibir_agendamento_desativa_flag(db_conn):
    sid = _criar(db_conn)
    repo.set_exibir_agendamento(sid, 1, db_conn)
    db_conn.commit()
    repo.set_exibir_agendamento(sid, 0, db_conn)
    db_conn.commit()
    assert repo.buscar_servico_por_id(sid, db_conn)["exibir_agendamento"] == 0


# ── listar_servicos_para_agendamento ─────────────────────────────────────────


def test_listar_servicos_para_agendamento_exclui_ocultos(db_conn):
    sid_vis = _criar(db_conn, "V001", "Visível")
    _criar(db_conn, "O001", "Oculto")
    repo.set_exibir_agendamento(sid_vis, 1, db_conn)
    db_conn.commit()
    rows = repo.listar_servicos_para_agendamento(db_conn)
    codigos = [r["codigo"] for r in rows]
    assert "V001" in codigos
    assert "O001" not in codigos


# ── listar_servicos_para_edicao_agendamento ───────────────────────────────────


def test_listar_servicos_para_edicao_inclui_ja_vinculado(db_conn):
    """Serviço oculto (exibir_agendamento=0) aparece se já está no agendamento."""
    # Setup: usuário, paciente, agendamento
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)"
        " VALUES (1, 1, '2026-12-10T09:00', '2026-12-10T09:30', 'agendado')"
    )
    db_conn.commit()
    ag_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # Serviço oculto vinculado ao agendamento
    sid_oculto = _criar(db_conn, "OC01", "Oculto vinculado")
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario)"
        " VALUES (?, ?, 1, 0.0)",
        (ag_id, sid_oculto),
    )
    db_conn.commit()

    rows = repo.listar_servicos_para_edicao_agendamento(ag_id, db_conn)
    codigos = [r["codigo"] for r in rows]
    assert "OC01" in codigos


# ── buscar_servicos_por_codigos ───────────────────────────────────────────────


def test_buscar_servicos_por_codigos_lista_vazia_retorna_dict_vazio(db_conn):
    resultado = repo.buscar_servicos_por_codigos([], db_conn)
    assert resultado == {}


def test_contar_servicos_apenas_ativos(db_conn):
    _criar(db_conn, "A001", "Ativo")
    sid = _criar(db_conn, "I001", "Inativo")
    repo.definir_ativo(sid, False, db_conn)
    db_conn.commit()
    assert repo.contar_servicos(apenas_ativos=True, conn=db_conn) == 1
    assert repo.contar_servicos(apenas_ativos=False, conn=db_conn) == 2


# ── buscar_servico_por_codigo / contar_servicos_exibir_agendamento ───────────


def test_buscar_servico_por_codigo_encontrado(db_conn):
    _criar(db_conn, "S002", "Serviço B")
    row = repo.buscar_servico_por_codigo("S002", db_conn)
    assert row is not None


def test_buscar_servico_por_codigo_nao_encontrado(db_conn):
    assert repo.buscar_servico_por_codigo("INEXISTENTE", db_conn) is None


def test_contar_servicos_exibir_agendamento(db_conn):
    sid1 = _criar(db_conn, "E001", "Exibido")
    _criar(db_conn, "E002", "Nao exibido")
    repo.set_exibir_agendamento(sid1, 1, db_conn)
    db_conn.commit()
    assert repo.contar_servicos_exibir_agendamento(db_conn) == 1


# ── listar_servicos / contar_servicos — retorno básico e filtro busca ────────


def test_listar_servicos_retorno_basico(db_conn):
    _criar(db_conn, "L001", "Serviço Lista")
    resultado = repo.listar_servicos(False, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["codigo"] == "L001"


def test_listar_servicos_paginacao(db_conn):
    for i in range(3):
        _criar(db_conn, f"P00{i}", f"Serviço {i}")
    pagina1 = repo.listar_servicos(False, db_conn, offset=0, limit=2)
    pagina2 = repo.listar_servicos(False, db_conn, offset=2, limit=2)
    assert len(pagina1) == 2
    assert len(pagina2) == 1


def test_contar_e_listar_servicos_filtro_busca_por_codigo(db_conn):
    _criar(db_conn, "COD123", "Descricao A")
    _criar(db_conn, "OUTRO", "Descricao B")
    assert repo.contar_servicos(False, db_conn, busca="COD123") == 1
    resultado = repo.listar_servicos(False, db_conn, busca="COD123")
    assert len(resultado) == 1
    assert resultado[0]["codigo"] == "COD123"


def test_contar_e_listar_servicos_filtro_busca_por_descricao(db_conn):
    _criar(db_conn, "D001", "Avaliação Postural")
    _criar(db_conn, "D002", "Outro Serviço")
    assert repo.contar_servicos(False, db_conn, busca="postural") == 1
    resultado = repo.listar_servicos(False, db_conn, busca="postural")
    assert len(resultado) == 1
    assert resultado[0]["codigo"] == "D001"


# ── buscar_servicos_agendamento vs. buscar_servicos_ativos (escopo diferente) ─


def test_buscar_servicos_agendamento_vs_ativos_escopo_diferente(db_conn):
    sid_visivel = _criar(db_conn, "VIS01", "Servico Visivel")
    _criar(db_conn, "OCU01", "Servico Oculto")
    repo.set_exibir_agendamento(sid_visivel, 1, db_conn)
    db_conn.commit()

    resultado_agendamento = repo.buscar_servicos_agendamento("servico", db_conn)
    codigos_agendamento = {r["codigo"] for r in resultado_agendamento}
    assert codigos_agendamento == {"VIS01"}

    resultado_ativos = repo.buscar_servicos_ativos("servico", db_conn)
    codigos_ativos = {r["codigo"] for r in resultado_ativos}
    assert codigos_ativos == {"VIS01", "OCU01"}


def test_buscar_servicos_por_codigos_mistura_existentes_e_inexistentes(db_conn):
    sid = _criar(db_conn, "COD01", "Servico A")
    db_conn.commit()
    resultado = repo.buscar_servicos_por_codigos(["COD01", "INEXISTENTE"], db_conn)
    assert set(resultado.keys()) == {"COD01"}
    assert resultado["COD01"]["id"] == sid


# Item 1.105 do painel Achados de Uso: o serviço inativado que já está no agendamento continua na edição.
def test_listar_servicos_para_edicao_inclui_inativo_ja_vinculado(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    ag_id = db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)"
        " VALUES (1, 1, '2026-12-10T09:00', '2026-12-10T09:30', 'agendado')"
    ).lastrowid
    db_conn.commit()
    vinculado = _criar(db_conn, "IN01", "Inativo vinculado")
    solto = _criar(db_conn, "IN02", "Inativo solto")
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario)"
        " VALUES (?, ?, 2, 50.0)",
        (ag_id, vinculado),
    )
    repo.definir_ativo(vinculado, False, db_conn)
    repo.definir_ativo(solto, False, db_conn)
    db_conn.commit()

    codigos = [r["codigo"] for r in repo.listar_servicos_para_edicao_agendamento(ag_id, db_conn)]

    assert "IN01" in codigos
    assert "IN02" not in codigos
