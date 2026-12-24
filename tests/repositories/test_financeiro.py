from datetime import datetime, timedelta

from app.repositories import financeiro as repo


def _seed_basico(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr. Lucas', '1', 'a@a.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'a@a.com', 'x', 'administrador')")
    db.execute("INSERT INTO profissional (usuario_id, ocupacao, percentual_comissao) VALUES (1, 'Dentista', 30)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '2', 'b@b.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('S1', 'Limpeza', 100)")
    db.commit()


def _criar_agendamento(db, operadora_id=None, usuario_id=1, status="concluido", inicio="2026-07-01T10:00:00"):
    fim = (datetime.fromisoformat(inicio) + timedelta(minutes=30)).isoformat()
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, "
        "tipo, operadora_id) VALUES (?, 1, ?, ?, ?, 'atendimento', ?)",
        (usuario_id, inicio, fim, status, operadora_id),
    )
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


# ── operadoras ──────────────────────────────────────────────────────────────


def test_criar_e_buscar_operadora(db_conn):
    op_id = repo.criar_operadora("Bradesco Saúde", db_conn)
    db_conn.commit()
    row = repo.buscar_operadora_por_id(op_id, db_conn)
    assert row["nome"] == "Bradesco Saúde"
    assert row["ativo"] == 1


def test_listar_operadoras_filtro_normalize(db_conn):
    repo.criar_operadora("Único Saúde", db_conn)
    repo.criar_operadora("Outra", db_conn)
    db_conn.commit()
    resultado = repo.listar_operadoras(db_conn, busca="unico")
    assert len(resultado) == 1
    assert resultado[0]["nome"] == "Único Saúde"


def test_ativar_desativar_operadora(db_conn):
    op_id = repo.criar_operadora("Amil", db_conn)
    db_conn.commit()
    repo.desativar_operadora(op_id, db_conn)
    db_conn.commit()
    assert repo.buscar_operadora_por_id(op_id, db_conn)["ativo"] == 0
    repo.ativar_operadora(op_id, db_conn)
    db_conn.commit()
    assert repo.buscar_operadora_por_id(op_id, db_conn)["ativo"] == 1


# ── categorias ──────────────────────────────────────────────────────────────


def test_seeds_categorias_sistema(db_conn):
    atendimentos = repo.buscar_categoria_atendimentos_id(db_conn)
    comissoes = repo.buscar_categoria_comissoes_id(db_conn)
    assert atendimentos != comissoes
    cat = repo.buscar_categoria_por_id(atendimentos, db_conn)
    assert cat["sistema"] == 1
    assert cat["tipo"] == "receita"


def test_criar_categoria_e_listar_por_tipo(db_conn):
    repo.criar_categoria("Uniformes", "despesa", db_conn)
    db_conn.commit()
    despesas = repo.listar_categorias(db_conn, tipo="despesa", limit=100, apenas_ativos=True)
    nomes = [c["nome"] for c in despesas]
    assert "Uniformes" in nomes
    receitas = repo.listar_categorias(db_conn, tipo="receita", limit=100, apenas_ativos=True)
    assert "Uniformes" not in [c["nome"] for c in receitas]


# ── transações ──────────────────────────────────────────────────────────────


def test_criar_transacao_e_filtros(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    t_id = repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Consulta Maria",
            "valor": 100.0,
            "data_vencimento": "2026-08-01",
        },
        db_conn,
    )
    db_conn.commit()
    assert repo.contar_transacoes(db_conn, tipo="receita") == 1
    assert repo.contar_transacoes(db_conn, tipo="despesa") == 0
    assert repo.contar_transacoes(db_conn, busca="maria") == 1
    assert repo.contar_transacoes(db_conn, busca="inexistente") == 0
    row = repo.buscar_transacao_por_id(t_id, db_conn)
    assert row["categoria_nome"] == "Atendimentos"


def test_dar_baixa_estornar_cancelar(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    t_id = repo.criar_transacao(
        {"tipo": "receita", "categoria_id": cat_id, "descricao": "X", "valor": 50.0, "data_vencimento": "2026-08-01"},
        db_conn,
    )
    db_conn.commit()
    repo.dar_baixa(t_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()
    row = repo.buscar_transacao_por_id(t_id, db_conn)
    assert row["status"] == "pago" and row["data_pagamento"] == "2026-08-01"

    repo.estornar(t_id, db_conn)
    db_conn.commit()
    row = repo.buscar_transacao_por_id(t_id, db_conn)
    assert row["status"] == "pendente" and row["data_pagamento"] is None

    repo.cancelar(t_id, db_conn)
    db_conn.commit()
    assert repo.buscar_transacao_por_id(t_id, db_conn)["status"] == "cancelado"


# ── vínculos e invariante ────────────────────────────────────────────────────


def test_vinculo_e_invariante_agendamento(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    t_id = repo.criar_transacao(
        {"tipo": "receita", "categoria_id": cat_id, "descricao": "X", "valor": 50.0, "data_vencimento": "2026-08-01"},
        db_conn,
    )
    assert repo.buscar_transacao_ativa_por_agendamento(ag_id, db_conn) is None
    repo.vincular_agendamento(t_id, ag_id, db_conn)
    db_conn.commit()
    ativa = repo.buscar_transacao_ativa_por_agendamento(ag_id, db_conn)
    assert ativa["id"] == t_id

    # cancelar a transação libera o agendamento (invariante lida no service; aqui
    # confirmamos que a consulta de leitura já reflete a exclusão por status).
    repo.cancelar(t_id, db_conn)
    db_conn.commit()
    assert repo.buscar_transacao_ativa_por_agendamento(ag_id, db_conn) is None


# ── elegibilidade de lote ────────────────────────────────────────────────────


def test_listar_agendamentos_elegiveis_lote(db_conn):
    _seed_basico(db_conn)
    op_id = repo.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag_dentro = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-07-10T10:00:00")
    ag_fora = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-06-01T10:00:00")
    db_conn.commit()

    elegiveis = repo.listar_agendamentos_elegiveis_lote(op_id, "2026-07-01", "2026-07-31", db_conn)
    ids = {e["id"] for e in elegiveis}
    assert ag_dentro in ids
    assert ag_fora not in ids

    # já vinculado a uma transação ativa deixa de ser elegível
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    t_id = repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "operadora_id": op_id,
            "descricao": "Lote",
            "valor": 100.0,
            "data_vencimento": "2026-08-01",
            "forma_pagamento": "convenio",
        },
        db_conn,
    )
    repo.vincular_agendamento(t_id, ag_dentro, db_conn)
    db_conn.commit()
    elegiveis = repo.listar_agendamentos_elegiveis_lote(op_id, "2026-07-01", "2026-07-31", db_conn)
    assert ag_dentro not in {e["id"] for e in elegiveis}


# ── comissões ────────────────────────────────────────────────────────────────


def test_comissoes_pendentes_agrupadas_e_por_usuario(db_conn):
    _seed_basico(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "despesa",
            "categoria_id": cat_com,
            "usuario_id": 1,
            "descricao": "Comissão — Dr. Lucas — X",
            "valor": 30.0,
            "data_vencimento": "2026-08-01",
            "status": "pendente",
        },
        db_conn,
    )
    db_conn.commit()
    grupos = repo.listar_comissoes_pendentes_agrupadas(db_conn)
    assert len(grupos) == 1
    assert grupos[0]["usuario_id"] == 1
    assert grupos[0]["total"] == 30.0
    pendentes = repo.listar_comissoes_pendentes_usuario(1, db_conn)
    assert len(pendentes) == 1


def test_buscar_percentuais_comissao(db_conn):
    _seed_basico(db_conn)
    percentuais = repo.buscar_percentuais_comissao([1], db_conn)
    assert percentuais == {1: 30.0}
    assert repo.buscar_percentuais_comissao([], db_conn) == {}


# ── sugestão de valor (dados-fonte) ──────────────────────────────────────────


def test_somar_valor_servicos_e_catalogo(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    assert repo.somar_valor_servicos_agendamento(ag_id, db_conn) == 0
    assert repo.somar_valor_catalogo_agendamento(ag_id, db_conn) == 0

    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) VALUES (?, 1, 2, 0)",
        (ag_id,),
    )
    db_conn.commit()
    assert repo.somar_valor_servicos_agendamento(ag_id, db_conn) == 0
    assert repo.somar_valor_catalogo_agendamento(ag_id, db_conn) == 200.0

    db_conn.execute("UPDATE agendamento_servicos SET valor_unitario = 150 WHERE agendamento_id = ?", (ag_id,))
    db_conn.commit()
    assert repo.somar_valor_servicos_agendamento(ag_id, db_conn) == 300.0


def test_resolver_pessoa_pagadora_paciente_sem_responsavel(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    pessoa_id = repo.resolver_pessoa_pagadora(ag_id, db_conn)
    assert pessoa_id == 2  # pessoa do paciente


def test_resolver_pessoa_pagadora_prefere_responsavel_principal(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Responsável', '3', 'c@c.com')")
    db_conn.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade, principal, ativo) "
        "VALUES (1, 3, 'mae', 1, 1)"
    )
    db_conn.commit()
    pessoa_id = repo.resolver_pessoa_pagadora(ag_id, db_conn)
    assert pessoa_id == 3


# ── agendamento básico ──────────────────────────────────────────────────────


def test_buscar_agendamento_basico_encontra(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    row = repo.buscar_agendamento_basico(ag_id, db_conn)
    assert row is not None
    assert row["id"] == ag_id
    assert row["tipo"] == "atendimento"


def test_buscar_agendamento_basico_inexistente_retorna_none(db_conn):
    assert repo.buscar_agendamento_basico(99999, db_conn) is None


# ── operadoras (lacunas) ─────────────────────────────────────────────────────


def test_contar_e_listar_operadoras_apenas_ativos(db_conn):
    ativa_id = repo.criar_operadora("Ativa Saúde", db_conn)
    inativa_id = repo.criar_operadora("Inativa Saúde", db_conn)
    db_conn.commit()
    repo.desativar_operadora(inativa_id, db_conn)
    db_conn.commit()
    assert repo.contar_operadoras(db_conn, apenas_ativos=True) == 1
    resultado = repo.listar_operadoras(db_conn, apenas_ativos=True)
    assert len(resultado) == 1
    assert resultado[0]["id"] == ativa_id


def test_buscar_operadora_por_nome_exato_e_inexistente(db_conn):
    repo.criar_operadora("Porto Seguro", db_conn)
    db_conn.commit()
    row = repo.buscar_operadora_por_nome("Porto Seguro", db_conn)
    assert row is not None
    assert repo.buscar_operadora_por_nome("Não Existe", db_conn) is None


def test_buscar_operadora_por_nome_normalizado_ignora_acento_caixa(db_conn):
    repo.criar_operadora("São Cristóvão Saúde", db_conn)
    db_conn.commit()
    row = repo.buscar_operadora_por_nome_normalizado("sao cristovao saude", db_conn)
    assert row is not None
    assert repo.buscar_operadora_por_nome_normalizado("nao existe", db_conn) is None


def test_atualizar_operadora_altera_nome(db_conn):
    op_id = repo.criar_operadora("Nome Antigo", db_conn)
    db_conn.commit()
    repo.atualizar_operadora(op_id, "Nome Novo", db_conn)
    db_conn.commit()
    assert repo.buscar_operadora_por_id(op_id, db_conn)["nome"] == "Nome Novo"


# ── categorias (lacunas) ─────────────────────────────────────────────────────


def test_contar_e_listar_categorias_sem_filtro_relativo(db_conn):
    antes = repo.contar_categorias(db_conn)
    repo.criar_categoria("Categoria Nova", "despesa", db_conn)
    db_conn.commit()
    assert repo.contar_categorias(db_conn) == antes + 1
    assert len(repo.listar_categorias(db_conn, limit=100)) == antes + 1


def test_listar_categorias_filtro_por_tipo_inclui_ambos(db_conn):
    repo.criar_categoria("Categoria Ambos", "ambos", db_conn)
    db_conn.commit()
    receitas = repo.listar_categorias(db_conn, tipo="receita", limit=100)
    despesas = repo.listar_categorias(db_conn, tipo="despesa", limit=100)
    assert "Categoria Ambos" in [c["nome"] for c in receitas]
    assert "Categoria Ambos" in [c["nome"] for c in despesas]


def test_contar_e_listar_categorias_apenas_ativos(db_conn):
    inativa_id = repo.criar_categoria("Categoria Inativa", "despesa", db_conn)
    db_conn.commit()
    repo.desativar_categoria(inativa_id, db_conn)
    db_conn.commit()
    todas = repo.contar_categorias(db_conn)
    ativas = repo.contar_categorias(db_conn, apenas_ativos=True)
    assert ativas == todas - 1
    resultado = repo.listar_categorias(db_conn, apenas_ativos=True, limit=100)
    assert inativa_id not in {c["id"] for c in resultado}


def test_listar_categorias_filtro_por_busca(db_conn):
    repo.criar_categoria("Zebra Especial", "despesa", db_conn)
    db_conn.commit()
    resultado = repo.listar_categorias(db_conn, busca="zebra")
    assert len(resultado) == 1
    assert resultado[0]["nome"] == "Zebra Especial"
    assert repo.contar_categorias(db_conn, busca="zebra") == 1


def test_buscar_categoria_por_nome_exato_e_inexistente(db_conn):
    row = repo.buscar_categoria_por_nome("Atendimentos", db_conn)
    assert row is not None
    assert repo.buscar_categoria_por_nome("Não Existe", db_conn) is None


def test_buscar_categorias_por_nomes_normalizados_mistura(db_conn):
    resultado = repo.buscar_categorias_por_nomes_normalizados(["atendimentos", "comissoes", "inexistente"], db_conn)
    assert set(resultado.keys()) == {"atendimentos", "comissoes"}
    assert resultado["atendimentos"]["sistema"] == 1
    assert resultado["atendimentos"]["ativo"] == 1
    assert "id" in resultado["atendimentos"]


def test_atualizar_categoria_altera_nome_e_tipo(db_conn):
    cat_id = repo.criar_categoria("Categoria X", "despesa", db_conn)
    db_conn.commit()
    repo.atualizar_categoria(cat_id, "Categoria Y", "receita", db_conn)
    db_conn.commit()
    row = repo.buscar_categoria_por_id(cat_id, db_conn)
    assert row["nome"] == "Categoria Y"
    assert row["tipo"] == "receita"


def test_ativar_desativar_categoria(db_conn):
    cat_id = repo.criar_categoria("Categoria Z", "despesa", db_conn)
    db_conn.commit()
    repo.desativar_categoria(cat_id, db_conn)
    db_conn.commit()
    assert repo.buscar_categoria_por_id(cat_id, db_conn)["ativo"] == 0
    repo.ativar_categoria(cat_id, db_conn)
    db_conn.commit()
    assert repo.buscar_categoria_por_id(cat_id, db_conn)["ativo"] == 1


# ── transações (filtros isolados) ───────────────────────────────────────────


def _dados_transacao(categoria_id, **overrides):
    base = {
        "tipo": "despesa",
        "categoria_id": categoria_id,
        "descricao": "Transação teste",
        "valor": 10.0,
        "data_vencimento": "2026-08-01",
    }
    base.update(overrides)
    return base


def test_listar_transacoes_sem_filtro_retorna_todas(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, descricao="A"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, descricao="B"), db_conn)
    db_conn.commit()
    assert len(repo.listar_transacoes(db_conn)) == 2


def test_listar_transacoes_filtro_tipo_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="receita"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="despesa"), db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn, tipo="receita")
    assert len(resultado) == 1
    assert resultado[0]["tipo"] == "receita"


def test_listar_transacoes_filtro_status_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    pago_id = repo.criar_transacao(_dados_transacao(cat_id), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id), db_conn)
    db_conn.commit()
    repo.dar_baixa(pago_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn, status="pago")
    assert len(resultado) == 1
    assert resultado[0]["id"] == pago_id


def test_listar_transacoes_filtro_categoria_id_isolado(db_conn):
    _seed_basico(db_conn)
    cat_atend = repo.buscar_categoria_atendimentos_id(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_atend), db_conn)
    repo.criar_transacao(_dados_transacao(cat_com), db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn, categoria_id=cat_com)
    assert len(resultado) == 1
    assert resultado[0]["categoria_id"] == cat_com


def test_listar_transacoes_filtro_data_inicio_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-08-01"), db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn, data_inicio="2026-07-01")
    assert len(resultado) == 1
    assert resultado[0]["data_vencimento"] == "2026-08-01"


def test_listar_transacoes_filtro_data_fim_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-08-01"), db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn, data_fim="2026-07-01")
    assert len(resultado) == 1
    assert resultado[0]["data_vencimento"] == "2026-01-01"


def test_listar_transacoes_paginacao(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    for i in range(5):
        repo.criar_transacao(_dados_transacao(cat_id, data_vencimento=f"2026-01-0{i + 1}", descricao=f"T{i}"), db_conn)
    db_conn.commit()
    pagina1 = repo.listar_transacoes(db_conn, offset=0, limit=2)
    pagina2 = repo.listar_transacoes(db_conn, offset=2, limit=2)
    assert len(pagina1) == 2
    assert len(pagina2) == 2
    assert {t["id"] for t in pagina1}.isdisjoint({t["id"] for t in pagina2})


def test_listar_transacoes_ordenacao_data_vencimento_desc_id_desc(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-03-01"), db_conn)
    db_conn.commit()
    resultado = repo.listar_transacoes(db_conn)
    datas = [t["data_vencimento"] for t in resultado]
    assert datas == sorted(datas, reverse=True)
    empatados = [t["id"] for t in resultado if t["data_vencimento"] == "2026-01-01"]
    assert empatados == sorted(empatados, reverse=True)


def test_contar_transacoes_filtro_status_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    pago_id = repo.criar_transacao(_dados_transacao(cat_id), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id), db_conn)
    db_conn.commit()
    repo.dar_baixa(pago_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()
    assert repo.contar_transacoes(db_conn, status="pago") == 1
    assert repo.contar_transacoes(db_conn, status="pendente") == 1


def test_contar_transacoes_filtro_categoria_id_isolado(db_conn):
    _seed_basico(db_conn)
    cat_atend = repo.buscar_categoria_atendimentos_id(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_atend), db_conn)
    repo.criar_transacao(_dados_transacao(cat_com), db_conn)
    db_conn.commit()
    assert repo.contar_transacoes(db_conn, categoria_id=cat_com) == 1


def test_contar_transacoes_filtro_data_inicio_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-08-01"), db_conn)
    db_conn.commit()
    assert repo.contar_transacoes(db_conn, data_inicio="2026-07-01") == 1


def test_contar_transacoes_filtro_data_fim_isolado(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, data_vencimento="2026-08-01"), db_conn)
    db_conn.commit()
    assert repo.contar_transacoes(db_conn, data_fim="2026-07-01") == 1


# ── transações (escrita e parcelamento) ─────────────────────────────────────


def test_atualizar_transacao_altera_campos(db_conn):
    _seed_basico(db_conn)
    cat_atend = repo.buscar_categoria_atendimentos_id(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    t_id = repo.criar_transacao(_dados_transacao(cat_atend, descricao="Original", valor=10.0), db_conn)
    db_conn.commit()
    repo.atualizar_transacao(
        t_id,
        {
            "categoria_id": cat_com,
            "pessoa_id": None,
            "descricao": "Atualizada",
            "valor": 99.0,
            "data_vencimento": "2026-09-01",
            "forma_pagamento": "pix",
        },
        db_conn,
    )
    db_conn.commit()
    row = repo.buscar_transacao_por_id(t_id, db_conn)
    assert row["categoria_id"] == cat_com
    assert row["descricao"] == "Atualizada"
    assert row["valor"] == 99.0
    assert row["data_vencimento"] == "2026-09-01"
    assert row["forma_pagamento"] == "pix"


def test_listar_parcelas_futuras_exclui_passadas_e_canceladas(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    p1 = repo.criar_transacao(
        _dados_transacao(cat_id, descricao="Parcela 1", parcela_numero=1, parcela_total=3, grupo_parcela="G1"),
        db_conn,
    )
    p2 = repo.criar_transacao(
        _dados_transacao(cat_id, descricao="Parcela 2", parcela_numero=2, parcela_total=3, grupo_parcela="G1"),
        db_conn,
    )
    p3 = repo.criar_transacao(
        _dados_transacao(cat_id, descricao="Parcela 3", parcela_numero=3, parcela_total=3, grupo_parcela="G1"),
        db_conn,
    )
    db_conn.commit()
    repo.cancelar(p3, db_conn)
    db_conn.commit()
    futuras = repo.listar_parcelas_futuras("G1", 1, db_conn)
    ids = {f["id"] for f in futuras}
    assert p2 in ids
    assert p1 not in ids
    assert p3 not in ids


# ── vínculo transação ↔ agendamento (lacunas) ───────────────────────────────


def test_listar_agendamentos_da_transacao_soma_valor_servicos(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 2, 50)",
        (ag_id,),
    )
    db_conn.commit()
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    t_id = repo.criar_transacao(_dados_transacao(cat_id), db_conn)
    repo.vincular_agendamento(t_id, ag_id, db_conn)
    db_conn.commit()
    resultado = repo.listar_agendamentos_da_transacao(t_id, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["agendamento_id"] == ag_id
    assert resultado[0]["valor_servicos"] == 100.0


def test_listar_agendamentos_elegiveis_lote_exclui_ids_informados(db_conn):
    _seed_basico(db_conn)
    op_id = repo.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag1 = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-07-10T10:00:00")
    ag2 = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-07-15T10:00:00")
    db_conn.commit()
    elegiveis = repo.listar_agendamentos_elegiveis_lote(op_id, "2026-07-01", "2026-07-31", db_conn, excluir_ids=[ag1])
    ids = {e["id"] for e in elegiveis}
    assert ag2 in ids
    assert ag1 not in ids


# ── comissões (lacunas) ──────────────────────────────────────────────────────


def test_buscar_nome_usuario_encontra_e_none(db_conn):
    _seed_basico(db_conn)
    assert repo.buscar_nome_usuario(1, db_conn) == "Dr. Lucas"
    assert repo.buscar_nome_usuario(99999, db_conn) is None


def test_buscar_comissoes_derivadas_exclui_canceladas(db_conn):
    _seed_basico(db_conn)
    cat_atend = repo.buscar_categoria_atendimentos_id(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    origem_id = repo.criar_transacao(_dados_transacao(cat_atend, tipo="receita"), db_conn)
    db_conn.commit()
    derivada_pendente = repo.criar_transacao(
        _dados_transacao(cat_com, transacao_origem_id=origem_id, usuario_id=1), db_conn
    )
    derivada_cancelada = repo.criar_transacao(
        _dados_transacao(cat_com, transacao_origem_id=origem_id, usuario_id=1), db_conn
    )
    db_conn.commit()
    repo.cancelar(derivada_cancelada, db_conn)
    db_conn.commit()
    derivadas = repo.buscar_comissoes_derivadas(origem_id, db_conn)
    ids = {d["id"] for d in derivadas}
    assert derivada_pendente in ids
    assert derivada_cancelada not in ids


def test_cancelar_comissoes_pendentes_derivadas_so_afeta_pendentes(db_conn):
    _seed_basico(db_conn)
    cat_atend = repo.buscar_categoria_atendimentos_id(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    origem_id = repo.criar_transacao(_dados_transacao(cat_atend, tipo="receita"), db_conn)
    db_conn.commit()
    pendente_id = repo.criar_transacao(_dados_transacao(cat_com, transacao_origem_id=origem_id, usuario_id=1), db_conn)
    paga_id = repo.criar_transacao(_dados_transacao(cat_com, transacao_origem_id=origem_id, usuario_id=1), db_conn)
    db_conn.commit()
    repo.dar_baixa(paga_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()

    repo.cancelar_comissoes_pendentes_derivadas(origem_id, db_conn)
    db_conn.commit()

    assert repo.buscar_transacao_por_id(pendente_id, db_conn)["status"] == "cancelado"
    assert repo.buscar_transacao_por_id(paga_id, db_conn)["status"] == "pago"


def test_contar_e_listar_comissoes_usuario_com_e_sem_filtro_status(db_conn):
    _seed_basico(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    pendente_id = repo.criar_transacao(_dados_transacao(cat_com, usuario_id=1), db_conn)
    paga_id = repo.criar_transacao(_dados_transacao(cat_com, usuario_id=1), db_conn)
    db_conn.commit()
    repo.dar_baixa(paga_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()

    assert repo.contar_comissoes_usuario(db_conn, 1) == 2
    assert repo.contar_comissoes_usuario(db_conn, 1, status="pendente") == 1
    todas = repo.listar_comissoes_usuario(db_conn, 1)
    assert len(todas) == 2
    so_pendentes = repo.listar_comissoes_usuario(db_conn, 1, status="pendente")
    assert len(so_pendentes) == 1
    assert so_pendentes[0]["id"] == pendente_id


def test_listar_comissoes_usuario_paginacao(db_conn):
    _seed_basico(db_conn)
    cat_com = repo.buscar_categoria_comissoes_id(db_conn)
    for i in range(3):
        repo.criar_transacao(_dados_transacao(cat_com, usuario_id=1, data_vencimento=f"2026-01-0{i + 1}"), db_conn)
    db_conn.commit()
    pagina1 = repo.listar_comissoes_usuario(db_conn, 1, offset=0, limit=2)
    pagina2 = repo.listar_comissoes_usuario(db_conn, 1, offset=2, limit=2)
    assert len(pagina1) == 2
    assert len(pagina2) == 1


# ── painel ───────────────────────────────────────────────────────────────────


def test_somar_pendentes_por_tipo_soma_apenas_pendente_do_tipo(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", valor=100.0), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="despesa", valor=50.0), db_conn)
    paga_id = repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", valor=999.0), db_conn)
    db_conn.commit()
    repo.dar_baixa(paga_id, "2026-08-01", "pix", db_conn)
    db_conn.commit()
    assert repo.somar_pendentes_por_tipo("receita", None, None, db_conn) == 100.0
    assert repo.somar_pendentes_por_tipo("despesa", None, None, db_conn) == 50.0


def test_somar_pendentes_por_tipo_respeita_data_inicio_e_fim(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", valor=100.0, data_vencimento="2026-01-01"), db_conn)
    repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", valor=200.0, data_vencimento="2026-08-01"), db_conn)
    db_conn.commit()
    assert repo.somar_pendentes_por_tipo("receita", "2026-07-01", None, db_conn) == 200.0
    assert repo.somar_pendentes_por_tipo("receita", None, "2026-02-01", db_conn) == 100.0


def test_somar_pendentes_por_tipo_retorna_zero_sem_transacoes(db_conn):
    assert repo.somar_pendentes_por_tipo("receita", None, None, db_conn) == 0


def test_listar_vencimentos_dia_exclui_vencimento_futuro(db_conn):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    vence_hoje = repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", data_vencimento="2026-08-01"), db_conn)
    vence_futuro = repo.criar_transacao(_dados_transacao(cat_id, tipo="receita", data_vencimento="2026-09-01"), db_conn)
    db_conn.commit()
    resultado = repo.listar_vencimentos_dia("receita", "2026-08-01", db_conn)
    ids = {r["id"] for r in resultado}
    assert vence_hoje in ids
    assert vence_futuro not in ids
