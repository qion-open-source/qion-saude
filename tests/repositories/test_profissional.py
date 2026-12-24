from app.repositories import profissional as repo


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr. Teste', '00000000000', 't@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 't@t.com', 'h')")
    conn.commit()


# ── criar ────────────────────────────────────────────────────────────────────


def test_criar_retorna_id_valido(db_conn):
    _seed(db_conn)
    pid = repo.criar(
        {"usuario_id": 1, "ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 123"}, db_conn
    )
    assert isinstance(pid, int) and pid > 0


def test_criar_persiste_campos(db_conn):
    _seed(db_conn)
    repo.criar(
        {"usuario_id": 1, "ocupacao": "Médico", "especialidade": "Ortopedia", "identidade": "CRM/SP 456"}, db_conn
    )
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["ocupacao"] == "Médico"
    assert row["especialidade"] == "Ortopedia"
    assert row["identidade"] == "CRM/SP 456"


def test_criar_campos_opcionais_nulos(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["ocupacao"] is None
    assert row["especialidade"] is None
    assert row["identidade"] is None
    assert row["assinatura_imagem"] is None


# ── buscar_por_usuario ────────────────────────────────────────────────────────


def test_buscar_por_usuario_retorna_none_se_ausente(db_conn):
    _seed(db_conn)
    assert repo.buscar_por_usuario(1, db_conn) is None


def test_buscar_por_usuario_retorna_registro_ativo(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1, "ocupacao": "Fisioterapeuta"}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row is not None
    assert row["usuario_id"] == 1


# ── atualizar ─────────────────────────────────────────────────────────────────


def test_atualizar_modifica_campos(db_conn):
    _seed(db_conn)
    repo.criar(
        {"usuario_id": 1, "ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 1"}, db_conn
    )
    repo.atualizar(1, {"ocupacao": "Médico", "especialidade": "Cardiologia", "identidade": "CRM/SP 2"}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["especialidade"] == "Cardiologia"
    assert row["identidade"] == "CRM/SP 2"


def test_atualizar_campo_vazio_vira_null(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1, "ocupacao": "Médico", "especialidade": "Clínica"}, db_conn)
    repo.atualizar(1, {"ocupacao": "Médico", "especialidade": "", "identidade": None}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["especialidade"] is None


# ── atualizar_assinatura_imagem ───────────────────────────────────────────────


def test_atualizar_assinatura_imagem_persiste(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1}, db_conn)
    repo.atualizar_assinatura_imagem(1, "uploads/assinaturas/rubrica.png", db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["assinatura_imagem"] == "uploads/assinaturas/rubrica.png"


def test_atualizar_assinatura_imagem_para_none(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1, "assinatura_imagem": "antigo.png"}, db_conn)
    repo.atualizar_assinatura_imagem(1, None, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["assinatura_imagem"] is None


# ── buscar_ativos ────────────────────────────────────────────────────────────


def _seed_dois_profissionais(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('José Ávila', '00000000000', 'j@j.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'j@j.com', 'h')")
    conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM/SP 111')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Maria Souza', '11111111111', 'm@m.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (2, 'm@m.com', 'h')")
    conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (2, 'CRM/SP 222')")
    conn.commit()


def test_buscar_ativos_encontra_por_nome_normalizado(db_conn):
    _seed_dois_profissionais(db_conn)
    rows = repo.buscar_ativos("avila", db_conn)
    assert len(rows) == 1
    assert rows[0]["nome_completo"] == "José Ávila"


def test_buscar_ativos_encontra_por_identidade(db_conn):
    _seed_dois_profissionais(db_conn)
    rows = repo.buscar_ativos("222", db_conn)
    assert len(rows) == 1
    assert rows[0]["usuario_id"] == 2


def test_buscar_ativos_nao_retorna_profissional_inativo(db_conn):
    _seed_dois_profissionais(db_conn)
    db_conn.execute("UPDATE profissional SET ativo = 0 WHERE usuario_id = 1")
    db_conn.commit()
    rows = repo.buscar_ativos("avila", db_conn)
    assert rows == []


def test_buscar_ativos_nao_retorna_usuario_inativo(db_conn):
    _seed_dois_profissionais(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = 2")
    db_conn.commit()
    rows = repo.buscar_ativos("222", db_conn)
    assert rows == []


def test_buscar_ativos_respeita_limit(db_conn):
    _seed_dois_profissionais(db_conn)
    rows = repo.buscar_ativos("CRM", db_conn, limit=1)
    assert len(rows) == 1


# ── listar_elegiveis_agendamento / buscar_elegiveis_agendamento ────────────────


def _inserir_horario(conn, usuario_id: int, ativo: int = 1):
    conn.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, ativo)
        VALUES (?, 2, '08:00', '18:00', ?)
        """,
        (usuario_id, ativo),
    )
    conn.commit()


def test_listar_elegiveis_agendamento_exige_horario_ativo(db_conn):
    _seed_dois_profissionais(db_conn)
    _inserir_horario(db_conn, 1)
    rows = repo.listar_elegiveis_agendamento(db_conn)
    assert len(rows) == 1
    assert rows[0]["usuario_id"] == 1


def test_listar_elegiveis_agendamento_ignora_horario_inativo(db_conn):
    _seed_dois_profissionais(db_conn)
    _inserir_horario(db_conn, 1, ativo=0)
    rows = repo.listar_elegiveis_agendamento(db_conn)
    assert rows == []


def test_listar_elegiveis_agendamento_sem_nenhum_horario(db_conn):
    _seed_dois_profissionais(db_conn)
    rows = repo.listar_elegiveis_agendamento(db_conn)
    assert rows == []


def test_buscar_elegiveis_agendamento_exige_horario_ativo(db_conn):
    _seed_dois_profissionais(db_conn)
    _inserir_horario(db_conn, 1)
    rows = repo.buscar_elegiveis_agendamento("avila", db_conn)
    assert len(rows) == 1
    assert rows[0]["usuario_id"] == 1


def test_buscar_elegiveis_agendamento_omite_sem_horario(db_conn):
    _seed_dois_profissionais(db_conn)
    _inserir_horario(db_conn, 2)
    rows = repo.buscar_elegiveis_agendamento("avila", db_conn)
    assert rows == []


# ── verificar_elegibilidade ─────────────────────────────────────────────────────


def test_verificar_elegibilidade_sem_nenhum_requisito(db_conn):
    _seed(db_conn)
    eleg = repo.verificar_elegibilidade(1, db_conn)
    assert eleg == {"tem_dados_profissionais": False, "tem_horarios": False}


def test_verificar_elegibilidade_apenas_dados_profissionais(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1}, db_conn)
    eleg = repo.verificar_elegibilidade(1, db_conn)
    assert eleg == {"tem_dados_profissionais": True, "tem_horarios": False}


def test_verificar_elegibilidade_apenas_horarios(db_conn):
    _seed(db_conn)
    _inserir_horario(db_conn, 1)
    eleg = repo.verificar_elegibilidade(1, db_conn)
    assert eleg == {"tem_dados_profissionais": False, "tem_horarios": True}


def test_verificar_elegibilidade_ambos_requisitos(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1}, db_conn)
    _inserir_horario(db_conn, 1)
    eleg = repo.verificar_elegibilidade(1, db_conn)
    assert eleg == {"tem_dados_profissionais": True, "tem_horarios": True}


def test_verificar_elegibilidade_horario_inativo_nao_conta(db_conn):
    _seed(db_conn)
    repo.criar({"usuario_id": 1}, db_conn)
    _inserir_horario(db_conn, 1, ativo=0)
    eleg = repo.verificar_elegibilidade(1, db_conn)
    assert eleg == {"tem_dados_profissionais": True, "tem_horarios": False}


# ── listar_ativos ────────────────────────────────────────────────────────────


def test_listar_ativos_retorna_profissional_ativo(db_conn):
    _seed_dois_profissionais(db_conn)
    rows = repo.listar_ativos(db_conn)
    usuario_ids = {r["usuario_id"] for r in rows}
    assert usuario_ids == {1, 2}


def test_listar_ativos_exclui_profissional_inativo(db_conn):
    _seed_dois_profissionais(db_conn)
    db_conn.execute("UPDATE profissional SET ativo = 0 WHERE usuario_id = 1")
    db_conn.commit()
    rows = repo.listar_ativos(db_conn)
    usuario_ids = {r["usuario_id"] for r in rows}
    assert usuario_ids == {2}


def test_listar_ativos_exclui_usuario_inativo(db_conn):
    _seed_dois_profissionais(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = 2")
    db_conn.commit()
    rows = repo.listar_ativos(db_conn)
    usuario_ids = {r["usuario_id"] for r in rows}
    assert usuario_ids == {1}
