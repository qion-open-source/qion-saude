from app.repositories import documentos as repo


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_doc(conn, status="rascunho", pessoa_id=2):
    return repo.criar_documento(
        {"usuario_id": 1, "pessoa_id": pessoa_id, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "texto"},
        conn,
    )


# ── criar_documento ─────────────────────────────────────────────────────────


def test_criar_documento_retorna_id_valido(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    assert isinstance(doc_id, int) and doc_id > 0


def test_criar_documento_status_inicial_rascunho(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    row = db_conn.execute("SELECT status FROM documentos WHERE id=?", (doc_id,)).fetchone()
    assert row["status"] == "rascunho"


# ── buscar_por_id ────────────────────────────────────────────────────────────


def test_buscar_por_id_retorna_documento(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    doc = repo.buscar_por_id(doc_id, db_conn)
    assert doc is not None
    assert doc["titulo"] == "Laudo"
    assert "pessoa_nome" in doc.keys()


def test_buscar_por_id_inexistente_retorna_none(db_conn):
    _seed(db_conn)
    assert repo.buscar_por_id(99999, db_conn) is None


# ── assinar ──────────────────────────────────────────────────────────────────


def test_assinar_atualiza_status_e_hash(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.assinar(doc_id, 1, "abc123hash", "2026/0001", "CODIGO01", db_conn)
    db_conn.commit()
    row = db_conn.execute(
        "SELECT status, hash_assinatura, codigo_verificacao_qr, assinado, assinado_por FROM documentos WHERE id=?",
        (doc_id,),
    ).fetchone()
    assert row["status"] == "finalizado"
    assert row["hash_assinatura"] == "abc123hash"
    assert row["codigo_verificacao_qr"] == "CODIGO01"
    assert row["assinado"] == 1
    assert row["assinado_por"] == 1


# ── limpar_assinatura ────────────────────────────────────────────────────────


def test_limpar_assinatura_zera_hash_e_codigo_qr(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.assinar(doc_id, 1, "abc123hash", "2026/0001", "CODIGO01", db_conn)
    repo.limpar_assinatura(doc_id, db_conn)
    db_conn.commit()
    row = db_conn.execute(
        "SELECT status, hash_assinatura, codigo_verificacao_qr FROM documentos WHERE id=?", (doc_id,)
    ).fetchone()
    assert row["status"] == "rascunho"
    assert row["hash_assinatura"] is None
    assert row["codigo_verificacao_qr"] is None


# ── cancelar ─────────────────────────────────────────────────────────────────


def test_cancelar_atualiza_status(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.cancelar(doc_id, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT status FROM documentos WHERE id=?", (doc_id,)).fetchone()
    assert row["status"] == "cancelado"


def test_cancelar_zera_hash_e_codigo_qr(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.assinar(doc_id, 1, "abc123hash", "2026/0001", "CODIGO01", db_conn)
    repo.cancelar(doc_id, db_conn)
    db_conn.commit()
    row = db_conn.execute(
        "SELECT hash_assinatura, codigo_verificacao_qr FROM documentos WHERE id=?", (doc_id,)
    ).fetchone()
    assert row["hash_assinatura"] is None
    assert row["codigo_verificacao_qr"] is None


# ── modelos ──────────────────────────────────────────────────────────────────


def test_criar_e_buscar_modelo(db_conn):
    _seed(db_conn)
    modelo_id = repo.criar_modelo(
        {"criado_por": 1, "titulo": "Receituário", "tipos_compativeis": "receita", "conteudo": "{{cabecalho_nome}}"},
        db_conn,
    )
    db_conn.commit()
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn)
    assert modelo is not None
    assert modelo["titulo"] == "Receituário"


def test_atualizar_modelo(db_conn):
    _seed(db_conn)
    modelo_id = repo.criar_modelo(
        {"criado_por": 1, "titulo": "Original", "tipos_compativeis": "", "conteudo": ""},
        db_conn,
    )
    db_conn.commit()
    repo.atualizar_modelo(modelo_id, {"titulo": "Atualizado", "tipos_compativeis": "", "conteudo": "novo"}, db_conn)
    db_conn.commit()
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn)
    assert modelo["titulo"] == "Atualizado"


# ── fonte_cabecalho (migration 039) ─────────────────────────────────────────


def test_criar_documento_persiste_fonte_cabecalho(db_conn):
    _seed(db_conn)
    doc_id = repo.criar_documento(
        {
            "usuario_id": 1,
            "pessoa_id": 2,
            "titulo": "T",
            "tipos_compativeis": "",
            "conteudo": "",
            "fonte_cabecalho": "pf",
        },
        db_conn,
    )
    db_conn.commit()
    row = db_conn.execute("SELECT fonte_cabecalho FROM documentos WHERE id=?", (doc_id,)).fetchone()
    assert row["fonte_cabecalho"] == "pf"


def test_criar_documento_fonte_cabecalho_default_auto(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT fonte_cabecalho FROM documentos WHERE id=?", (doc_id,)).fetchone()
    assert row["fonte_cabecalho"] == "auto"


def test_atualizar_documento_persiste_fonte_cabecalho(db_conn):
    _seed(db_conn)
    doc_id = repo.criar_documento(
        {
            "usuario_id": 1,
            "pessoa_id": 2,
            "titulo": "T",
            "tipos_compativeis": "",
            "conteudo": "",
            "fonte_cabecalho": "pf",
        },
        db_conn,
    )
    db_conn.commit()
    repo.atualizar_documento(
        doc_id,
        {"titulo": "T2", "conteudo": "novo", "pessoa_id": 2, "tipos_compativeis": "", "fonte_cabecalho": "pj"},
        db_conn,
    )
    db_conn.commit()
    row = db_conn.execute("SELECT fonte_cabecalho FROM documentos WHERE id=?", (doc_id,)).fetchone()
    assert row["fonte_cabecalho"] == "pj"


def test_buscar_por_id_expoe_fonte_cabecalho_e_pessoa_cpf(db_conn):
    _seed(db_conn)
    doc_id = repo.criar_documento(
        {
            "usuario_id": 1,
            "pessoa_id": 2,
            "titulo": "T",
            "tipos_compativeis": "",
            "conteudo": "",
            "fonte_cabecalho": "pj",
        },
        db_conn,
    )
    db_conn.commit()
    doc = repo.buscar_por_id(doc_id, db_conn)
    assert doc["fonte_cabecalho"] == "pj"
    assert doc["pessoa_cpf"] == "11111111111"


def test_buscar_por_id_expoe_colunas_de_pessoa_preenchidas(db_conn):
    _seed(db_conn)
    db_conn.execute(
        """
        UPDATE pessoas SET sexo='F', data_nascimento='1990-05-10', telefone='11999998888',
               logradouro='Rua A', numero='10', complemento='Ap 1', bairro='Centro',
               cidade='SP', estado='SP', cep='01000000'
        WHERE id = 2
        """
    )
    db_conn.commit()
    doc_id = _criar_doc(db_conn)
    doc = repo.buscar_por_id(doc_id, db_conn)
    assert doc["pessoa_sexo"] == "F"
    assert doc["pessoa_data_nascimento"] == "1990-05-10"
    assert doc["pessoa_telefone"] == "11999998888"
    assert doc["pessoa_email"] == "p@p.com"
    assert doc["pessoa_logradouro"] == "Rua A"
    assert doc["pessoa_numero"] == "10"
    assert doc["pessoa_complemento"] == "Ap 1"
    assert doc["pessoa_bairro"] == "Centro"
    assert doc["pessoa_cidade"] == "SP"
    assert doc["pessoa_estado"] == "SP"
    assert doc["pessoa_cep"] == "01000000"


def test_buscar_por_id_colunas_de_pessoa_none_quando_ausentes(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    doc = repo.buscar_por_id(doc_id, db_conn)
    assert doc["pessoa_sexo"] is None
    assert doc["pessoa_data_nascimento"] is None
    assert doc["pessoa_logradouro"] is None


# ── contar_documentos / listar_documentos_paginado — filtro pessoa_id ─────────


def test_contar_e_listar_documentos_paginado_sem_pessoa_id_nao_regride(db_conn):
    """Chamadores existentes (sem o novo parâmetro) continuam funcionando."""
    _seed(db_conn)
    _criar_doc(db_conn)
    _criar_doc(db_conn)
    assert repo.contar_documentos(db_conn) == 2
    assert len(repo.listar_documentos_paginado(db_conn)) == 2


def test_contar_e_listar_documentos_paginado_filtram_por_pessoa_id(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro', '22222222222', 'o@o.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (3)")
    db_conn.commit()
    _criar_doc(db_conn, pessoa_id=2)
    _criar_doc(db_conn, pessoa_id=3)
    assert repo.contar_documentos(db_conn, pessoa_id=2) == 1
    resultado = repo.listar_documentos_paginado(db_conn, pessoa_id=2)
    assert len(resultado) == 1
    assert resultado[0]["pessoa_nome"] == "Paciente"


# ── contar_documentos / listar_documentos_paginado — busca estendida ──────────


def test_listar_documentos_paginado_busca_por_numero_documento(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET numero_documento = 'DOC-2026-001' WHERE id = ?", (doc_id,))
    db_conn.commit()
    assert repo.contar_documentos(db_conn, q="DOC-2026-001") == 1
    rows = repo.listar_documentos_paginado(db_conn, q="DOC-2026-001")
    assert len(rows) == 1
    assert repo.contar_documentos(db_conn, q="DOC-9999") == 0


def test_listar_documentos_paginado_busca_por_tipos_compativeis(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    db_conn.execute('UPDATE documentos SET tipos_compativeis = \'["atestado","declaracao"]\' WHERE id = ?', (doc_id,))
    db_conn.commit()
    assert repo.contar_documentos(db_conn, q="ATESTADO") == 1
    rows = repo.listar_documentos_paginado(db_conn, q="atestado")
    assert len(rows) == 1


def test_listar_documentos_paginado_status_list_filtra_via_in(db_conn):
    _seed(db_conn)
    doc_finalizado = _criar_doc(db_conn)
    _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET status = 'finalizado' WHERE id = ?", (doc_finalizado,))
    db_conn.commit()
    assert repo.contar_documentos(db_conn, status=["finalizado"]) == 1
    rows = repo.listar_documentos_paginado(db_conn, status=["finalizado"])
    assert len(rows) == 1
    assert rows[0]["id"] == doc_finalizado


def test_listar_documentos_paginado_status_tocado_sem_selecao_fica_vazio(db_conn):
    _seed(db_conn)
    _criar_doc(db_conn)
    assert repo.contar_documentos(db_conn, status=[], status_tocado=True) == 0
    assert repo.listar_documentos_paginado(db_conn, status=[], status_tocado=True) == []


def test_listar_documentos_paginado_sem_tocar_ignora_ausencia_de_status(db_conn):
    _seed(db_conn)
    _criar_doc(db_conn)
    assert repo.contar_documentos(db_conn, status=[], status_tocado=False) == 1


# ── contar_documentos / listar_documentos_paginado — incluir_nome_pessoa ─────


def test_incluir_nome_pessoa_false_nao_filtra_por_nome(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    assert repo.contar_documentos(db_conn, q="Paciente", incluir_nome_pessoa=False) == 0
    assert repo.listar_documentos_paginado(db_conn, q="Paciente", incluir_nome_pessoa=False) == []
    assert repo.contar_documentos(db_conn, q="Laudo", incluir_nome_pessoa=False) == 1
    rows = repo.listar_documentos_paginado(db_conn, q="Laudo", incluir_nome_pessoa=False)
    assert len(rows) == 1
    assert rows[0]["id"] == doc_id


def test_incluir_nome_pessoa_default_preserva_comportamento_atual(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro', '22222222222', 'o@o.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (3)")
    db_conn.commit()
    _criar_doc(db_conn, pessoa_id=2)
    _criar_doc(db_conn, pessoa_id=3)
    assert repo.contar_documentos(db_conn, pessoa_id=2) == 1
    resultado = repo.listar_documentos_paginado(db_conn, pessoa_id=2)
    assert len(resultado) == 1
    assert resultado[0]["pessoa_nome"] == "Paciente"
    assert repo.contar_documentos(db_conn, q="Paciente") == 1


# ── buscar_por_id / contar_documentos / listar_documentos_paginado — profissional ──


def test_buscar_por_id_retorna_profissional_nome_e_identidade(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-321')")
    db_conn.commit()
    doc_id = _criar_doc(db_conn)
    doc = repo.buscar_por_id(doc_id, db_conn)
    assert doc["profissional_nome"] == "Clinico"
    assert doc["profissional_identidade"] == "CRM-321"


def _seed_dois_profissionais(conn):
    _seed(conn)
    conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-111')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro Prof', '33333333333', 'op@op.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (3, 'op@op.com', 'x')")
    conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (2, 'CRM-222')")
    conn.commit()


def test_contar_e_listar_documentos_paginado_busca_profissional_por_nome(db_conn):
    _seed_dois_profissionais(db_conn)
    repo.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    repo.criar_documento(
        {"usuario_id": 2, "pessoa_id": 2, "titulo": "Laudo2", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    db_conn.commit()
    assert repo.contar_documentos(db_conn, busca_profissional="Outro") == 1
    rows = repo.listar_documentos_paginado(db_conn, busca_profissional="Outro")
    assert len(rows) == 1
    assert rows[0]["profissional_nome"] == "Outro Prof"


def test_contar_e_listar_documentos_paginado_busca_profissional_por_identidade(db_conn):
    _seed_dois_profissionais(db_conn)
    repo.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    repo.criar_documento(
        {"usuario_id": 2, "pessoa_id": 2, "titulo": "Laudo2", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    db_conn.commit()
    assert repo.contar_documentos(db_conn, busca_profissional="CRM-222") == 1
    rows = repo.listar_documentos_paginado(db_conn, busca_profissional="CRM-222")
    assert len(rows) == 1
    assert rows[0]["profissional_identidade"] == "CRM-222"


def test_listar_documentos_paginado_retorna_tem_assinatura_icp(db_conn):
    _seed(db_conn)
    doc_com_icp = _criar_doc(db_conn)
    doc_sem_icp = _criar_doc(db_conn)
    db_conn.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
        "VALUES (?, 'assinado_icp', '/tmp/x.pdf', 'h')",
        (doc_com_icp,),
    )
    db_conn.commit()
    rows = {r["id"]: r for r in repo.listar_documentos_paginado(db_conn)}
    assert rows[doc_com_icp]["tem_assinatura_icp"] == 1
    assert rows[doc_sem_icp]["tem_assinatura_icp"] == 0


def test_listar_documentos_paginado_retorna_usuario_id(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    rows = {r["id"]: r for r in repo.listar_documentos_paginado(db_conn)}
    assert rows[doc_id]["usuario_id"] == 1


# ── proximo_numero_documento ─────────────────────────────────────────────────


def test_proximo_numero_documento_primeiro_do_ano(db_conn):
    assert repo.proximo_numero_documento("2026", db_conn) == "2026/0001"


def test_proximo_numero_documento_usa_max_nao_count(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET numero_documento = '2026/0005' WHERE id = ?", (doc_id,))
    db_conn.commit()
    # Se a função usasse COUNT em vez de MAX, o único documento existente daria
    # próximo = '2026/0002' — o teste prova que ela respeita o maior número já usado.
    assert repo.proximo_numero_documento("2026", db_conn) == "2026/0006"


# ── marcar_assinado_icp ──────────────────────────────────────────────────────


def test_marcar_assinado_icp_seta_status_assinado(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.marcar_assinado_icp(doc_id, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(doc_id, db_conn)
    assert row["status"] == "assinado"


# ── remover_documento ─────────────────────────────────────────────────────────


def test_remover_documento_apaga_fisicamente(db_conn):
    _seed(db_conn)
    doc_id = _criar_doc(db_conn)
    repo.remover_documento(doc_id, db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(doc_id, db_conn) is None


# ── contar_documentos / listar_documentos_paginado — filtro usuario_id/período ──


def test_contar_e_listar_documentos_paginado_filtro_usuario_id(db_conn):
    _seed_dois_profissionais(db_conn)
    doc1 = repo.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    repo.criar_documento(
        {"usuario_id": 2, "pessoa_id": 2, "titulo": "Laudo2", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    db_conn.commit()
    assert repo.contar_documentos(db_conn, usuario_id=1) == 1
    rows = repo.listar_documentos_paginado(db_conn, usuario_id=1)
    assert len(rows) == 1
    assert rows[0]["id"] == doc1


def test_contar_e_listar_documentos_paginado_filtro_data_inicio(db_conn):
    _seed(db_conn)
    doc_antigo = _criar_doc(db_conn)
    doc_novo = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET criado_em = '2026-01-01T00:00:00' WHERE id = ?", (doc_antigo,))
    db_conn.execute("UPDATE documentos SET criado_em = '2026-08-01T00:00:00' WHERE id = ?", (doc_novo,))
    db_conn.commit()
    assert repo.contar_documentos(db_conn, data_inicio="2026-07-01") == 1
    rows = repo.listar_documentos_paginado(db_conn, data_inicio="2026-07-01")
    assert len(rows) == 1
    assert rows[0]["id"] == doc_novo


def test_contar_e_listar_documentos_paginado_filtro_data_fim(db_conn):
    _seed(db_conn)
    doc_antigo = _criar_doc(db_conn)
    doc_novo = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET criado_em = '2026-01-01T00:00:00' WHERE id = ?", (doc_antigo,))
    db_conn.execute("UPDATE documentos SET criado_em = '2026-08-01T00:00:00' WHERE id = ?", (doc_novo,))
    db_conn.commit()
    assert repo.contar_documentos(db_conn, data_fim="2026-02-01") == 1
    rows = repo.listar_documentos_paginado(db_conn, data_fim="2026-02-01")
    assert len(rows) == 1
    assert rows[0]["id"] == doc_antigo


# ── modelos de documento — consultas ──────────────────────────────────────────


def _criar_modelo(conn, titulo, tipos_compativeis="", descricao="", ativo=True):
    modelo_id = repo.criar_modelo(
        {
            "criado_por": 1,
            "titulo": titulo,
            "tipos_compativeis": tipos_compativeis,
            "descricao": descricao,
            "conteudo": "",
        },
        conn,
    )
    conn.commit()
    if not ativo:
        conn.execute("UPDATE documento_modelos SET ativo = 0 WHERE id = ?", (modelo_id,))
        conn.commit()
    return modelo_id


def test_contar_modelos_sem_filtro(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Atestado")
    _criar_modelo(db_conn, "Receita")
    assert repo.contar_modelos(db_conn) == 2


def test_contar_modelos_filtro_busca_por_titulo(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Atestado Medico")
    _criar_modelo(db_conn, "Receita")
    assert repo.contar_modelos(db_conn, busca="atestado") == 1


def test_contar_modelos_filtro_busca_por_tipos_compativeis(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Modelo X", tipos_compativeis="laudo_especial")
    _criar_modelo(db_conn, "Modelo Y", tipos_compativeis="outro")
    assert repo.contar_modelos(db_conn, busca="laudo_especial") == 1


def test_listar_modelos_paginado_sem_busca(db_conn):
    _seed(db_conn)
    for i in range(3):
        _criar_modelo(db_conn, f"Modelo {i}")
    resultado = repo.listar_modelos_paginado(db_conn, offset=0, limit=2)
    assert len(resultado) == 2


def test_listar_modelos_paginado_com_busca(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Atestado Medico")
    _criar_modelo(db_conn, "Receita")
    resultado = repo.listar_modelos_paginado(db_conn, busca="atestado")
    assert len(resultado) == 1
    assert resultado[0]["titulo"] == "Atestado Medico"


def test_buscar_modelos_por_texto_so_ativos_titulo_ou_descricao(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Atestado", descricao="doc padrão")
    _criar_modelo(db_conn, "Outro", descricao="fala sobre atestado")
    _criar_modelo(db_conn, "Inativo Atestado", ativo=False)
    resultado = repo.buscar_modelos_por_texto("atestado", db_conn)
    titulos = {m["titulo"] for m in resultado}
    assert titulos == {"Atestado", "Outro"}


# ── modelos de documento — escrita e normalização ─────────────────────────────


def test_definir_ativo_modelo_grava_o_valor(db_conn):
    _seed(db_conn)
    modelo_id = _criar_modelo(db_conn, "Modelo Toggle")
    repo.definir_ativo_modelo(modelo_id, False, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(modelo_id, db_conn)["ativo"] == 0
    repo.definir_ativo_modelo(modelo_id, True, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(modelo_id, db_conn)["ativo"] == 1


def test_buscar_modelos_por_titulos_normalizados_mistura(db_conn):
    _seed(db_conn)
    _criar_modelo(db_conn, "Atestado Médico")
    resultado = repo.buscar_modelos_por_titulos_normalizados(["atestado medico", "inexistente"], db_conn)
    assert set(resultado.keys()) == {"atestado medico"}
    assert "id" in resultado["atestado medico"]
    assert "ativo" in resultado["atestado medico"]


def test_upsert_modelo_insere_quando_nao_existe(db_conn):
    _seed(db_conn)
    repo.upsert_modelo({"criado_por": 1, "titulo": "Novo Modelo", "tipos_compativeis": "", "conteudo": "x"}, db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn, busca="Novo Modelo") == 1


def test_upsert_modelo_atualiza_quando_ja_existe(db_conn):
    _seed(db_conn)
    modelo_id = _criar_modelo(db_conn, "Modelo Existente")
    repo.upsert_modelo(
        {"criado_por": 1, "titulo": "modelo existente", "tipos_compativeis": "", "conteudo": "conteudo novo"},
        db_conn,
    )
    db_conn.commit()
    assert repo.contar_modelos(db_conn) == 1
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn)
    assert modelo["conteudo"] == "conteudo novo"


# ── contar_por_status (painel) ────────────────────────────────────────────────


def test_contar_por_status_sem_filtro_inclui_zerados(db_conn):
    _seed(db_conn)
    _criar_doc(db_conn)
    _criar_doc(db_conn)
    resultado = repo.contar_por_status(None, None, None, db_conn)
    assert resultado == {"rascunho": 2, "finalizado": 0, "assinado": 0, "cancelado": 0, "importado": 0}


def test_contar_por_status_filtro_usuario_id(db_conn):
    _seed_dois_profissionais(db_conn)
    repo.criar_documento(
        {"usuario_id": 1, "pessoa_id": 2, "titulo": "A", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    repo.criar_documento(
        {"usuario_id": 2, "pessoa_id": 2, "titulo": "B", "tipos_compativeis": "", "conteudo": "x"}, db_conn
    )
    db_conn.commit()
    resultado = repo.contar_por_status(1, None, None, db_conn)
    assert resultado["rascunho"] == 1


def test_contar_por_status_filtro_periodo(db_conn):
    _seed(db_conn)
    doc_dentro = _criar_doc(db_conn)
    doc_fora = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET criado_em='2026-07-15T00:00:00' WHERE id=?", (doc_dentro,))
    db_conn.execute("UPDATE documentos SET criado_em='2026-01-01T00:00:00' WHERE id=?", (doc_fora,))
    db_conn.commit()
    resultado = repo.contar_por_status(None, "2026-07-01", "2026-07-31", db_conn)
    assert resultado["rascunho"] == 1


# Dia 29/10/2026 de Brasília = de 2026-10-29 03:00:00 a 2026-10-30 02:59:59 em UTC.
_BORDA_29_10_UTC = [
    ("2026-10-29 02:59:59", False),
    ("2026-10-29 03:00:00", True),
    ("2026-10-30 01:10:00", True),
    ("2026-10-30 02:59:59", True),
    ("2026-10-30 03:00:00", False),
]


def _docs_na_borda_29_10(conn):
    _seed(conn)
    for criado_em, _ in _BORDA_29_10_UTC:
        doc = _criar_doc(conn)
        conn.execute("UPDATE documentos SET criado_em = ? WHERE id = ?", (criado_em, doc))
    conn.commit()


def test_filtro_periodo_documentos_le_o_dia_de_brasilia_sobre_criado_em_utc(db_conn):
    _docs_na_borda_29_10(db_conn)
    esperados = {c for c, dentro in _BORDA_29_10_UTC if dentro}
    assert repo.contar_documentos(db_conn, data_inicio="2026-10-29", data_fim="2026-10-29") == 3
    rows = repo.listar_documentos_paginado(db_conn, data_inicio="2026-10-29", data_fim="2026-10-29")
    assert {r["criado_em"] for r in rows} == esperados


def test_contar_por_status_periodo_le_o_dia_de_brasilia_sobre_criado_em_utc(db_conn):
    _docs_na_borda_29_10(db_conn)
    assert repo.contar_por_status(None, "2026-10-29", "2026-10-29", db_conn)["rascunho"] == 3


# ── documentos importados: filtro "importado" e data de referência (1.10) ─────


def _criar_importado(conn, emissao: str) -> int:
    doc = _criar_doc(conn)
    conn.execute(
        "UPDATE documentos SET importado = 1, data_hora_emissao = ?, criado_em = '2026-11-10 15:00:00' WHERE id = ?",
        (emissao, doc),
    )
    conn.commit()
    return doc


def test_filtro_status_importado_separa_importados_dos_rascunhos(db_conn):
    _seed(db_conn)
    nativo = _criar_doc(db_conn)
    importado = _criar_importado(db_conn, "2024-03-05 10:00:00")
    assert [r["id"] for r in repo.listar_documentos_paginado(db_conn, status=["importado"])] == [importado]
    assert [r["id"] for r in repo.listar_documentos_paginado(db_conn, status=["rascunho"])] == [nativo]
    assert repo.contar_documentos(db_conn, status=["rascunho", "importado"]) == 2


def test_importado_usa_a_data_de_emissao_original(db_conn):
    _seed(db_conn)
    importado = _criar_importado(db_conn, "2024-03-05 22:30:00")
    row = repo.listar_documentos_paginado(db_conn)[0]
    assert row["id"] == importado
    assert "data_referencia" in row.keys()
    assert row["data_referencia"] == "2024-03-06 01:30:00"
    assert repo.contar_documentos(db_conn, data_inicio="2024-03-05", data_fim="2024-03-05") == 1
    assert repo.contar_documentos(db_conn, data_inicio="2026-11-10", data_fim="2026-11-10") == 0


def test_ordem_da_lista_pela_data_de_referencia(db_conn):
    _seed(db_conn)
    nativo = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET criado_em = '2025-06-01 12:00:00' WHERE id = ?", (nativo,))
    antigo = _criar_importado(db_conn, "2024-03-05 10:00:00")
    recente = _criar_importado(db_conn, "2026-01-20 10:00:00")
    ids = [r["id"] for r in repo.listar_documentos_paginado(db_conn)]
    assert ids == [recente, nativo, antigo]


def test_contar_por_status_separa_importados_pela_data_de_emissao(db_conn):
    _seed(db_conn)
    nativo = _criar_doc(db_conn)
    db_conn.execute("UPDATE documentos SET criado_em = '2026-11-10 15:00:00' WHERE id = ?", (nativo,))
    _criar_importado(db_conn, "2024-03-05 10:00:00")
    zerado = {"rascunho": 0, "finalizado": 0, "assinado": 0, "cancelado": 0, "importado": 0}
    assert repo.contar_por_status(None, None, None, db_conn) == {**zerado, "rascunho": 1, "importado": 1}
    assert repo.contar_por_status(None, "2026-11-10", "2026-11-10", db_conn) == {**zerado, "rascunho": 1}
    assert repo.contar_por_status(None, "2024-03-05", "2024-03-05", db_conn) == {**zerado, "importado": 1}
    assert repo.contar_documentos(db_conn, status=["importado"], data_inicio="2024-03-05", data_fim="2024-03-05") == 1


# Item 1.105 do painel Achados de Uso: a planilha de modelos não tem fonte_cabecalho e não pode trocá-la.
def test_upsert_modelo_existente_mantem_a_fonte_do_cabecalho(db_conn):
    _seed(db_conn)
    modelo_id = _criar_modelo(db_conn, "Modelo Existente")
    db_conn.execute("UPDATE documento_modelos SET fonte_cabecalho = 'pj' WHERE id = ?", (modelo_id,))
    db_conn.commit()

    repo.upsert_modelo(
        {"criado_por": 1, "titulo": "modelo existente", "tipos_compativeis": "", "conteudo": "conteudo novo"},
        db_conn,
    )
    db_conn.commit()

    assert repo.buscar_modelo_por_id(modelo_id, db_conn)["fonte_cabecalho"] == "pj"
