from app.repositories import pessoas as repo


def test_criar_pessoa(db_conn):
    pessoa_id = repo.criar_pessoa(
        {"nome_completo": "Ana", "cpf": "00000000001", "email": "ana@test.com"},
        db_conn,
    )
    assert isinstance(pessoa_id, int)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, db_conn)
    assert pessoa["nome_completo"] == "Ana"


def test_listar_pacientes_filtra(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pedro Alves', '11111111111', 'p@p.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Maria Souza', '22222222222', 'm@m.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()
    resultado = repo.listar_pacientes("Pedro", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "Pedro Alves"


def test_listar_responsaveis_join(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'a@a.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Responsavel', '22222222222', 'b@b.com')")
    db_conn.commit()
    db_conn.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade) VALUES (1, 2, 'outros')"
    )
    db_conn.commit()
    resultado = repo.listar_responsaveis(1, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "Responsavel"


# ── TC-033-06: funções com baixa cobertura ────────────────────────────────────


def _seed_paciente(conn) -> tuple[int, int]:
    """Insere pessoa e paciente; retorna (pessoa_id, paciente_id)."""
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Paciente TC6', '33333333333')")
    conn.commit()
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    paciente_id = repo.criar_paciente(pessoa_id, None, conn)
    conn.commit()
    return pessoa_id, paciente_id


def test_criar_paciente_insere_na_tabela(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('João', '55555555555')")
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    pac_id = repo.criar_paciente(pessoa_id, "obs", db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT pessoa_id, observacoes FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["pessoa_id"] == pessoa_id
    assert row["observacoes"] == "obs"


def test_atualizar_pessoa_modifica_nome(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Original"}, db_conn)
    db_conn.commit()
    repo.atualizar_pessoa(pessoa_id, {"nome_completo": "Atualizado"}, db_conn)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, db_conn)
    assert pessoa["nome_completo"] == "Atualizado"


def test_desativar_e_reativar_paciente(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.desativar_paciente(pac_id, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT ativo FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["ativo"] == 0
    repo.reativar_paciente(pac_id, db_conn)
    db_conn.commit()
    row2 = db_conn.execute("SELECT ativo FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row2["ativo"] == 1


def test_adicionar_responsavel_cria_relacao(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Resp', '44444444444')")
    db_conn.commit()
    resp_pessoa_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    rel_id = repo.adicionar_responsavel(pac_id, resp_pessoa_id, "pai", False, db_conn)
    db_conn.commit()
    assert isinstance(rel_id, int)
    resultado = repo.listar_responsaveis(pac_id, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["grau_proximidade"] == "pai"


def test_remover_responsavel_desativa(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Resp2', '66666666666')")
    db_conn.commit()
    resp_pid = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    rel_id = repo.adicionar_responsavel(pac_id, resp_pid, "mae", False, db_conn)
    db_conn.commit()
    repo.remover_responsavel(rel_id, db_conn)
    db_conn.commit()
    resultado = repo.listar_responsaveis(pac_id, db_conn)
    assert len(resultado) == 0


def test_tem_responsavel_principal_retorna_correto(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    assert repo.tem_responsavel_principal(pac_id, db_conn) is False
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Principal', '77777777777')")
    db_conn.commit()
    resp_pid = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    repo.adicionar_responsavel(pac_id, resp_pid, "outros", True, db_conn)
    db_conn.commit()
    assert repo.tem_responsavel_principal(pac_id, db_conn) is True


def test_definir_principal_limpa_outros(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('R1', '88888888881')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('R2', '88888888882')")
    db_conn.commit()
    pid1 = db_conn.execute("SELECT id FROM pessoas WHERE cpf='88888888881'").fetchone()[0]
    pid2 = db_conn.execute("SELECT id FROM pessoas WHERE cpf='88888888882'").fetchone()[0]
    rel1 = repo.adicionar_responsavel(pac_id, pid1, "outros", True, db_conn)
    rel2 = repo.adicionar_responsavel(pac_id, pid2, "outros", False, db_conn)
    db_conn.commit()
    repo.definir_principal(pac_id, rel2, db_conn)
    r1 = db_conn.execute("SELECT principal FROM paciente_responsaveis WHERE id=?", (rel1,)).fetchone()
    r2 = db_conn.execute("SELECT principal FROM paciente_responsaveis WHERE id=?", (rel2,)).fetchone()
    assert r1["principal"] == 0
    assert r2["principal"] == 1


def test_buscar_responsavel_principal_com_responsavel_ativo(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Resp Principal', '99999999999')")
    db_conn.commit()
    resp_pid = db_conn.execute("SELECT id FROM pessoas WHERE cpf='99999999999'").fetchone()[0]
    repo.adicionar_responsavel(pac_id, resp_pid, "mae", True, db_conn)
    db_conn.commit()
    resultado = repo.buscar_responsavel_principal(pac_id, db_conn)
    assert resultado is not None
    assert resultado["nome_completo"] == "Resp Principal"
    assert resultado["cpf"] == "99999999999"


def test_buscar_responsavel_principal_sem_responsavel(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    assert repo.buscar_responsavel_principal(pac_id, db_conn) is None


def test_buscar_responsavel_principal_apenas_nao_principal(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Resp Secundario', '99999999998')")
    db_conn.commit()
    resp_pid = db_conn.execute("SELECT id FROM pessoas WHERE cpf='99999999998'").fetchone()[0]
    repo.adicionar_responsavel(pac_id, resp_pid, "outros", False, db_conn)
    db_conn.commit()
    assert repo.buscar_responsavel_principal(pac_id, db_conn) is None


def test_buscar_responsavel_principal_paciente_inexistente(db_conn):
    assert repo.buscar_responsavel_principal(999999, db_conn) is None


def test_listar_pacientes_ativos_resumo_exclui_inativos(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.desativar_paciente(pac_id, db_conn)
    db_conn.commit()
    resultado = repo.listar_pacientes_ativos_resumo(db_conn)
    ids = [r["id"] for r in resultado]
    assert pac_id not in ids


def test_buscar_pessoas_autocomplete_filtra(db_conn):
    repo.criar_pessoa({"nome_completo": "Beatriz Alves"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Carlos Melo"}, db_conn)
    db_conn.commit()
    resultado = repo.buscar_pessoas_autocomplete("Beatriz", db_conn)
    nomes = [r["nome_completo"] for r in resultado]
    assert any("Beatriz" in n for n in nomes)
    assert not any("Carlos" in n for n in nomes)


# ── pacientes.codigo ───────────────────────────────────────────────────────────


def test_criar_paciente_com_codigo(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Com Codigo", "cpf": "12312312312"}, db_conn)
    db_conn.commit()
    pac_id = repo.criar_paciente(pessoa_id, None, db_conn, codigo="PAC001")
    db_conn.commit()
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["codigo"] == "PAC001"


def test_criar_paciente_sem_codigo_continua_funcionando(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Sem Codigo", "cpf": "32132132132"}, db_conn)
    db_conn.commit()
    pac_id = repo.criar_paciente(pessoa_id, "obs", db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT codigo, observacoes FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["codigo"] is None
    assert row["observacoes"] == "obs"


def test_atualizar_observacoes_paciente_com_codigo(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.atualizar_observacoes_paciente(pac_id, "nova obs", db_conn, codigo="COD-9")
    db_conn.commit()
    row = db_conn.execute("SELECT codigo, observacoes FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["codigo"] == "COD-9"
    assert row["observacoes"] == "nova obs"


def test_atualizar_observacoes_paciente_limpa_codigo(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.atualizar_observacoes_paciente(pac_id, "obs", db_conn, codigo="COD-9")
    db_conn.commit()
    repo.atualizar_observacoes_paciente(pac_id, "obs", db_conn, codigo=None)
    db_conn.commit()
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["codigo"] is None


def test_atualizar_observacoes_paciente_sem_codigo_nao_regride(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.atualizar_observacoes_paciente(pac_id, "obs simples", db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT observacoes FROM pacientes WHERE id=?", (pac_id,)).fetchone()
    assert row["observacoes"] == "obs simples"


def test_buscar_paciente_por_id_retorna_codigo(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Com Codigo", "cpf": "45645645645"}, db_conn)
    db_conn.commit()
    pac_id = repo.criar_paciente(pessoa_id, None, db_conn, codigo="XYZ")
    db_conn.commit()
    paciente = repo.buscar_paciente_por_id(pac_id, db_conn)
    assert paciente["codigo"] == "XYZ"


def test_buscar_paciente_por_id_codigo_none_quando_ausente(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    paciente = repo.buscar_paciente_por_id(pac_id, db_conn)
    assert paciente["codigo"] is None


def test_listar_pacientes_busca_por_codigo_exato_e_parcial(db_conn):
    pessoa1 = repo.criar_pessoa({"nome_completo": "Fulano Um", "cpf": "78978978978"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa1, None, db_conn, codigo="ABC123")
    pessoa2 = repo.criar_pessoa({"nome_completo": "Ciclano Dois", "cpf": "65465465465"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa2, None, db_conn, codigo="ZZZ999")
    db_conn.commit()

    exato = repo.listar_pacientes("ABC123", db_conn)
    assert len(exato) == 1
    assert exato[0]["nome_completo"] == "Fulano Um"

    parcial = repo.listar_pacientes("ABC", db_conn)
    assert len(parcial) == 1
    assert parcial[0]["nome_completo"] == "Fulano Um"


def test_contar_pacientes_busca_por_codigo(db_conn):
    pessoa1 = repo.criar_pessoa({"nome_completo": "Fulano Um", "cpf": "78978978978"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa1, None, db_conn, codigo="ABC123")
    db_conn.commit()
    assert repo.contar_pacientes("ABC123", db_conn) == 1
    assert repo.contar_pacientes("NADA", db_conn) == 0


def test_listar_pacientes_busca_por_nome_e_cpf_sem_regressao(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pedro Alves', '11111111111', 'p@p.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Maria Souza', '22222222222', 'm@m.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()
    por_nome = repo.listar_pacientes("Pedro", db_conn)
    assert len(por_nome) == 1
    assert por_nome[0]["nome_completo"] == "Pedro Alves"
    por_cpf = repo.listar_pacientes("22222222222", db_conn)
    assert len(por_cpf) == 1
    assert por_cpf[0]["nome_completo"] == "Maria Souza"


# ── contar_pessoas / listar_pessoas (família "pessoas", não "pacientes") ──────


def test_contar_pessoas_sem_busca_conta_todas(db_conn):
    repo.criar_pessoa({"nome_completo": "Alfa", "cpf": "10000000001"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Beta", "cpf": "10000000002"}, db_conn)
    db_conn.commit()
    assert repo.contar_pessoas(None, db_conn) == 2


def test_contar_pessoas_com_busca_por_nome(db_conn):
    repo.criar_pessoa({"nome_completo": "Zebra Contato", "cpf": "10000000003"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Outra Pessoa", "cpf": "10000000004"}, db_conn)
    db_conn.commit()
    assert repo.contar_pessoas("zebra", db_conn) == 1


def test_contar_pessoas_com_busca_por_cpf(db_conn):
    repo.criar_pessoa({"nome_completo": "Fulano", "cpf": "99988877766"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Ciclano", "cpf": "11122233344"}, db_conn)
    db_conn.commit()
    assert repo.contar_pessoas("99988877766", db_conn) == 1


def test_listar_pessoas_sem_busca_retorna_todas(db_conn):
    repo.criar_pessoa({"nome_completo": "Alfa", "cpf": "10000000001"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Beta", "cpf": "10000000002"}, db_conn)
    db_conn.commit()
    resultado = repo.listar_pessoas(None, db_conn)
    assert len(resultado) == 2


def test_listar_pessoas_com_busca_discrimina(db_conn):
    repo.criar_pessoa({"nome_completo": "Zebra Contato", "cpf": "10000000003"}, db_conn)
    repo.criar_pessoa({"nome_completo": "Outra Pessoa", "cpf": "10000000004"}, db_conn)
    db_conn.commit()
    resultado = repo.listar_pessoas("zebra", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "Zebra Contato"


def test_listar_pessoas_eh_paciente_reflete_registro_em_pacientes(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Com Paciente", "cpf": "10000000005"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa_id, None, db_conn)
    repo.criar_pessoa({"nome_completo": "Sem Paciente", "cpf": "10000000006"}, db_conn)
    db_conn.commit()
    resultado = {r["nome_completo"]: r["eh_paciente"] for r in repo.listar_pessoas(None, db_conn)}
    assert resultado["Com Paciente"] == 1
    assert resultado["Sem Paciente"] == 0


# ── buscar_paciente_por_pessoa_id / buscar_telefone_por_pessoa_id ────────────


def test_buscar_paciente_por_pessoa_id_encontrado(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Tem Paciente", "cpf": "20000000001"}, db_conn)
    db_conn.commit()
    pac_id = repo.criar_paciente(pessoa_id, None, db_conn)
    db_conn.commit()
    row = repo.buscar_paciente_por_pessoa_id(pessoa_id, db_conn)
    assert row is not None
    assert row["id"] == pac_id


def test_buscar_paciente_por_pessoa_id_nao_encontrado(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Sem Paciente", "cpf": "20000000002"}, db_conn)
    db_conn.commit()
    assert repo.buscar_paciente_por_pessoa_id(pessoa_id, db_conn) is None


def test_buscar_telefone_por_pessoa_id_com_telefone(db_conn):
    pessoa_id = repo.criar_pessoa(
        {"nome_completo": "Com Telefone", "cpf": "20000000003", "telefone": "11988887777"}, db_conn
    )
    db_conn.commit()
    assert repo.buscar_telefone_por_pessoa_id(pessoa_id, db_conn) == "11988887777"


def test_buscar_telefone_por_pessoa_id_sem_telefone(db_conn):
    pessoa_id = repo.criar_pessoa({"nome_completo": "Sem Telefone", "cpf": "20000000004"}, db_conn)
    db_conn.commit()
    assert repo.buscar_telefone_por_pessoa_id(pessoa_id, db_conn) is None


def test_buscar_telefone_por_pessoa_id_pessoa_inexistente(db_conn):
    assert repo.buscar_telefone_por_pessoa_id(999999, db_conn) is None


# ── contar_pacientes sem busca / listar_pacientes_ativos_resumo com usuario_id ─


def test_contar_pacientes_sem_busca_conta_todos(db_conn):
    pessoa1 = repo.criar_pessoa({"nome_completo": "Paciente Um", "cpf": "30000000001"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa1, None, db_conn)
    pessoa2 = repo.criar_pessoa({"nome_completo": "Paciente Dois", "cpf": "30000000002"}, db_conn)
    db_conn.commit()
    repo.criar_paciente(pessoa2, None, db_conn)
    db_conn.commit()
    assert repo.contar_pacientes(None, db_conn) == 2


def test_listar_pacientes_ativos_resumo_filtro_usuario_id(db_conn):
    pessoa_prof = repo.criar_pessoa({"nome_completo": "Prof", "cpf": "30000000003"}, db_conn)
    db_conn.commit()
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'prof@t.com', 'x')", (pessoa_prof,))
    db_conn.commit()
    uid = db_conn.execute("SELECT id FROM usuarios WHERE pessoa_id=?", (pessoa_prof,)).fetchone()["id"]

    pessoa_com_ag = repo.criar_pessoa({"nome_completo": "Com Agendamento", "cpf": "30000000004"}, db_conn)
    db_conn.commit()
    pac_com_ag = repo.criar_paciente(pessoa_com_ag, None, db_conn)
    db_conn.commit()
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, ?, '2026-12-10T09:00', '2026-12-10T09:30', 'agendado')",
        (uid, pac_com_ag),
    )
    db_conn.commit()

    pessoa_sem_ag = repo.criar_pessoa({"nome_completo": "Sem Agendamento", "cpf": "30000000005"}, db_conn)
    db_conn.commit()
    pac_sem_ag = repo.criar_paciente(pessoa_sem_ag, None, db_conn)
    db_conn.commit()

    resultado = repo.listar_pacientes_ativos_resumo(db_conn, usuario_id=uid)
    ids = {r["id"] for r in resultado}
    assert pac_com_ag in ids
    assert pac_sem_ag not in ids


# ── paciente_anexos (CRUD direto, sem agendamento) ────────────────────────────


def _dados_anexo_paciente(paciente_id: int, **overrides) -> dict:
    dados = {
        "paciente_id": paciente_id,
        "data_aquisicao": "2026-01-10",
        "criado_por": None,
        "nome_arquivo_original": "exame.pdf",
        "nome_arquivo_armazenado": "stored-exame.pdf",
        "caminho_arquivo": "/tmp/stored-exame.pdf",
        "mime_type": "application/pdf",
        "tamanho_bytes": 2048,
        "caminho_preview": None,
    }
    dados.update(overrides)
    return dados


def test_listar_anexos_paciente_ordenado_por_data_desc(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    dados_a = _dados_anexo_paciente(pac_id, data_aquisicao="2026-01-05", nome_arquivo_original="a.pdf")
    dados_b = _dados_anexo_paciente(pac_id, data_aquisicao="2026-02-10", nome_arquivo_original="b.pdf")
    repo.inserir_anexo_paciente(dados_a, db_conn)
    repo.inserir_anexo_paciente(dados_b, db_conn)
    db_conn.commit()
    resultado = repo.listar_anexos_paciente(pac_id, db_conn)
    assert len(resultado) == 2
    assert resultado[0]["nome_arquivo_original"] == "b.pdf"
    assert resultado[1]["nome_arquivo_original"] == "a.pdf"


def test_listar_anexos_paciente_filtra_por_paciente(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    repo.inserir_anexo_paciente(_dados_anexo_paciente(pac_id), db_conn)
    db_conn.commit()
    assert repo.listar_anexos_paciente(999999, db_conn) == []


def test_inserir_e_buscar_anexo_paciente(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    anexo_id = repo.inserir_anexo_paciente(_dados_anexo_paciente(pac_id), db_conn)
    db_conn.commit()
    assert isinstance(anexo_id, int)
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, db_conn)
    assert anexo["paciente_id"] == pac_id
    assert anexo["data_aquisicao"] == "2026-01-10"
    assert anexo["nome_arquivo_original"] == "exame.pdf"
    assert anexo["caminho_preview"] is None


def test_inserir_anexo_paciente_com_preview(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    anexo_id = repo.inserir_anexo_paciente(
        _dados_anexo_paciente(pac_id, mime_type="image/heic", caminho_preview="/tmp/preview.webp"), db_conn
    )
    db_conn.commit()
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, db_conn)
    assert anexo["caminho_preview"] == "/tmp/preview.webp"


def test_buscar_anexo_paciente_por_id_inexistente(db_conn):
    assert repo.buscar_anexo_paciente_por_id(999999, db_conn) is None


def test_atualizar_data_aquisicao_anexo_paciente_atualiza_data_e_atualizado_em(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    anexo_id = repo.inserir_anexo_paciente(_dados_anexo_paciente(pac_id), db_conn)
    db_conn.commit()
    db_conn.execute("UPDATE paciente_anexos SET atualizado_em = '2020-01-01 00:00:00' WHERE id = ?", (anexo_id,))
    db_conn.commit()
    repo.atualizar_data_aquisicao_anexo_paciente(anexo_id, "2026-02-20", db_conn)
    db_conn.commit()
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, db_conn)
    assert anexo["data_aquisicao"] == "2026-02-20"
    assert anexo["atualizado_em"] != "2020-01-01 00:00:00"


def test_remover_anexo_paciente(db_conn):
    _, pac_id = _seed_paciente(db_conn)
    anexo_id = repo.inserir_anexo_paciente(_dados_anexo_paciente(pac_id), db_conn)
    db_conn.commit()
    repo.remover_anexo_paciente(anexo_id, db_conn)
    db_conn.commit()
    assert repo.buscar_anexo_paciente_por_id(anexo_id, db_conn) is None
