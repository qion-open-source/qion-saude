from app.repositories import pops as repo


def _dados_modelo(categoria_id=1, codigo_pop="POP-BIO-001", titulo="Higienização de mãos"):
    return {
        "categoria_id": categoria_id,
        "codigo_pop": codigo_pop,
        "titulo": titulo,
        "orgao_regulador": "ANVISA",
        "conteudo": "<p>Conteúdo {{cabecalho_nome}}</p>",
    }


# ── pop_categorias ──────────────────────────────────────────────────────────


def test_seed_de_categorias_aplicada_pela_migration(db_conn):
    total = repo.contar_categorias(db_conn)
    assert total == 6


def test_criar_e_buscar_categoria(db_conn):
    categoria_id = repo.criar_categoria("Odontologia", "POPs odontológicos", db_conn)
    db_conn.commit()
    categoria = repo.buscar_categoria_por_id(categoria_id, db_conn)
    assert categoria["nome"] == "Odontologia"
    assert categoria["descricao"] == "POPs odontológicos"
    assert categoria["ativo"] == 1


def test_buscar_categoria_por_nome(db_conn):
    assert repo.buscar_categoria_por_nome("Biossegurança", db_conn) is not None
    assert repo.buscar_categoria_por_nome("Inexistente", db_conn) is None


def test_listar_categorias_busca_br_normalizada(db_conn):
    # "biosseguranca" (sem acento) deve encontrar "Biossegurança" via normalize()
    resultado = repo.listar_categorias(db_conn, busca="biosseguranca")
    assert len(resultado) == 1
    assert resultado[0]["nome"] == "Biossegurança"


def test_atualizar_categoria(db_conn):
    categoria_id = repo.criar_categoria("Temp", None, db_conn)
    db_conn.commit()
    repo.atualizar_categoria(categoria_id, "Temp Renomeada", "nova descrição", db_conn)
    db_conn.commit()
    categoria = repo.buscar_categoria_por_id(categoria_id, db_conn)
    assert categoria["nome"] == "Temp Renomeada"
    assert categoria["descricao"] == "nova descrição"


def test_desativar_e_ativar_categoria(db_conn):
    categoria_id = repo.criar_categoria("Temp", None, db_conn)
    db_conn.commit()
    repo.desativar_categoria(categoria_id, db_conn)
    db_conn.commit()
    assert repo.buscar_categoria_por_id(categoria_id, db_conn)["ativo"] == 0
    assert categoria_id not in [c["id"] for c in repo.listar_categorias_ativas(db_conn)]

    repo.ativar_categoria(categoria_id, db_conn)
    db_conn.commit()
    assert repo.buscar_categoria_por_id(categoria_id, db_conn)["ativo"] == 1
    assert categoria_id in [c["id"] for c in repo.listar_categorias_ativas(db_conn)]


def test_listar_categorias_paginado(db_conn):
    total = repo.contar_categorias(db_conn)
    pagina = repo.listar_categorias(db_conn, offset=0, limit=2)
    assert len(pagina) == 2
    assert total == 6


def test_buscar_categoria_por_nome_normalizado_existente(db_conn):
    row = repo.buscar_categoria_por_nome_normalizado("biosseguranca", db_conn)
    assert row is not None
    assert "id" in row.keys()
    assert "ativo" in row.keys()


def test_buscar_categoria_por_nome_normalizado_inexistente(db_conn):
    assert repo.buscar_categoria_por_nome_normalizado("categoria-inexistente", db_conn) is None


def test_buscar_categorias_por_nomes_normalizados_mistura(db_conn):
    resultado = repo.buscar_categorias_por_nomes_normalizados(["biosseguranca", "inexistente"], db_conn)
    assert set(resultado.keys()) == {"biosseguranca"}
    assert "id" in resultado["biosseguranca"]
    assert "ativo" in resultado["biosseguranca"]


def test_contar_e_listar_categorias_apenas_ativas(db_conn):
    categoria_id = repo.criar_categoria("Temp Desativada", None, db_conn)
    db_conn.commit()
    repo.desativar_categoria(categoria_id, db_conn)
    db_conn.commit()

    todas = repo.contar_categorias(db_conn)
    ativas = repo.contar_categorias(db_conn, apenas_ativas=True)
    assert ativas == todas - 1

    resultado_ativas = repo.listar_categorias(db_conn, apenas_ativas=True, limit=100)
    assert categoria_id not in {c["id"] for c in resultado_ativas}
    resultado_todas = repo.listar_categorias(db_conn, apenas_ativas=False, limit=100)
    assert categoria_id in {c["id"] for c in resultado_todas}


# ── pop_modelos ──────────────────────────────────────────────────────────────


def test_criar_e_buscar_modelo(db_conn):
    modelo_id = repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn)
    assert modelo["codigo_pop"] == "POP-BIO-001"
    assert modelo["titulo"] == "Higienização de mãos"
    assert modelo["categoria_nome"] == "Biossegurança"
    assert modelo["versao"] == "1.0"
    assert modelo["fonte_cabecalho"] == "auto"
    assert modelo["ativo"] == 1


def test_buscar_modelo_por_codigo(db_conn):
    repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_codigo("POP-BIO-001", db_conn) is not None
    assert repo.buscar_modelo_por_codigo("POP-INEXISTENTE", db_conn) is None


def test_unicidade_codigo_pop_gera_integrity_error(db_conn):
    import sqlite3

    repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    try:
        repo.criar_modelo(_dados_modelo(titulo="Outro título"), db_conn)
        raise AssertionError("deveria levantar IntegrityError")
    except sqlite3.IntegrityError:
        db_conn.rollback()


def test_atualizar_modelo(db_conn):
    modelo_id = repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    dados = _dados_modelo(categoria_id=2, codigo_pop="POP-BIO-001", titulo="Título Editado")
    dados["versao"] = "2.0"
    repo.atualizar_modelo(modelo_id, dados, db_conn)
    db_conn.commit()
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn)
    assert modelo["titulo"] == "Título Editado"
    assert modelo["categoria_id"] == 2
    assert modelo["versao"] == "2.0"


def test_desativar_e_ativar_modelo(db_conn):
    modelo_id = repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    repo.desativar_modelo(modelo_id, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(modelo_id, db_conn)["ativo"] == 0

    repo.ativar_modelo(modelo_id, db_conn)
    db_conn.commit()
    assert repo.buscar_modelo_por_id(modelo_id, db_conn)["ativo"] == 1


def test_listar_modelos_filtro_categoria(db_conn):
    repo.criar_modelo(_dados_modelo(categoria_id=1, codigo_pop="POP-BIO-001", titulo="A"), db_conn)
    repo.criar_modelo(_dados_modelo(categoria_id=2, codigo_pop="POP-LIM-001", titulo="B"), db_conn)
    db_conn.commit()
    resultado = repo.listar_modelos(db_conn, categoria_id=1)
    assert len(resultado) == 1
    assert resultado[0]["codigo_pop"] == "POP-BIO-001"


def test_listar_modelos_filtro_orgao_regulador(db_conn):
    repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-001", titulo="A"), db_conn)
    dados_b = _dados_modelo(codigo_pop="POP-BIO-002", titulo="B")
    dados_b["orgao_regulador"] = "CRM"
    repo.criar_modelo(dados_b, db_conn)
    db_conn.commit()
    resultado = repo.listar_modelos(db_conn, orgao_regulador="CRM")
    assert len(resultado) == 1
    assert resultado[0]["codigo_pop"] == "POP-BIO-002"


def test_listar_modelos_busca_por_codigo_ou_titulo(db_conn):
    repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-001", titulo="Higienização de mãos"), db_conn)
    db_conn.commit()
    assert len(repo.listar_modelos(db_conn, busca="POP-BIO")) == 1
    assert len(repo.listar_modelos(db_conn, busca="higienizacao")) == 1
    assert len(repo.listar_modelos(db_conn, busca="inexistente")) == 0


def test_listar_modelos_apenas_ativos(db_conn):
    modelo_id = repo.criar_modelo(_dados_modelo(), db_conn)
    db_conn.commit()
    repo.desativar_modelo(modelo_id, db_conn)
    db_conn.commit()
    assert repo.listar_modelos(db_conn, apenas_ativos=True) == []
    assert len(repo.listar_modelos(db_conn, apenas_ativos=False)) == 1


def test_buscar_modelos_por_ids_ignora_inativos_e_inexistentes(db_conn):
    ativo_id = repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-001", titulo="A"), db_conn)
    inativo_id = repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-002", titulo="B"), db_conn)
    db_conn.commit()
    repo.desativar_modelo(inativo_id, db_conn)
    db_conn.commit()

    resultado = repo.buscar_modelos_por_ids([ativo_id, inativo_id, 99999], db_conn)
    assert len(resultado) == 1
    assert resultado[0]["id"] == ativo_id


def test_buscar_modelos_por_ids_lista_vazia(db_conn):
    assert repo.buscar_modelos_por_ids([], db_conn) == []


def test_listar_orgaos_reguladores_em_uso_sem_modelos(db_conn):
    assert repo.listar_orgaos_reguladores_em_uso(db_conn) == []


def test_listar_orgaos_reguladores_em_uso_retorna_distintos_e_ordenados(db_conn):
    repo.criar_modelo(_dados_modelo(codigo_pop="POP-001", titulo="A"), db_conn)  # orgao_regulador="ANVISA"
    repo.criar_modelo({**_dados_modelo(codigo_pop="POP-002", titulo="B"), "orgao_regulador": "COFEN"}, db_conn)
    repo.criar_modelo({**_dados_modelo(codigo_pop="POP-003", titulo="C"), "orgao_regulador": "ANVISA"}, db_conn)
    db_conn.commit()

    assert repo.listar_orgaos_reguladores_em_uso(db_conn) == ["ANVISA", "COFEN"]


def test_listar_orgaos_reguladores_em_uso_ignora_vazios_e_nulos(db_conn):
    repo.criar_modelo({**_dados_modelo(codigo_pop="POP-004", titulo="D"), "orgao_regulador": None}, db_conn)
    repo.criar_modelo({**_dados_modelo(codigo_pop="POP-005", titulo="E"), "orgao_regulador": "   "}, db_conn)
    repo.criar_modelo({**_dados_modelo(codigo_pop="POP-006", titulo="F"), "orgao_regulador": "CRM"}, db_conn)
    db_conn.commit()

    assert repo.listar_orgaos_reguladores_em_uso(db_conn) == ["CRM"]


def test_contar_modelos_total_e_com_filtro(db_conn):
    repo.criar_modelo(_dados_modelo(categoria_id=1, codigo_pop="POP-BIO-001", titulo="A"), db_conn)
    repo.criar_modelo(_dados_modelo(categoria_id=2, codigo_pop="POP-LIM-001", titulo="B"), db_conn)
    db_conn.commit()
    assert repo.contar_modelos(db_conn) == 2
    assert repo.contar_modelos(db_conn, categoria_id=1) == 1


def test_buscar_modelos_por_codigos_mistura_e_nao_filtra_ativo(db_conn):
    ativo_id = repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-001", titulo="A"), db_conn)
    inativo_id = repo.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-002", titulo="B"), db_conn)
    db_conn.commit()
    repo.desativar_modelo(inativo_id, db_conn)
    db_conn.commit()

    resultado = repo.buscar_modelos_por_codigos(["POP-BIO-001", "POP-BIO-002", "POP-INEXISTENTE"], db_conn)
    assert set(resultado.keys()) == {"POP-BIO-001", "POP-BIO-002"}
    assert resultado["POP-BIO-001"]["id"] == ativo_id
    assert resultado["POP-BIO-002"]["id"] == inativo_id
    assert resultado["POP-BIO-002"]["ativo"] == 0
