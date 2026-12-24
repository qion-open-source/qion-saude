from app.repositories import pessoas_juridicas as repo


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.commit()


def _dados_pj(usuario_id=1):
    return {
        "usuario_id": usuario_id,
        "cnpj": "11222333000181",
        "nome_fantasia": "Clínica Teste",
        "email": "clinica@test.com",
        "telefone": None,
    }


def _dados_pj2(usuario_id=1):
    return {
        "usuario_id": usuario_id,
        "cnpj": "11444777000161",
        "nome_fantasia": "Clínica Beta",
    }


# ── buscar_ativa_por_usuario ──────────────────────────────────────────────────


def test_buscar_ativa_retorna_none_sem_pj_ativa(db_conn):
    _seed(db_conn)
    assert repo.buscar_ativa_por_usuario(1, db_conn) is None


def test_buscar_ativa_retorna_pj_quando_vinculada(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.vincular(pj_id, 1, db_conn)
    db_conn.commit()
    row = repo.buscar_ativa_por_usuario(1, db_conn)
    assert row is not None
    assert row["id"] == pj_id
    assert row["cnpj"] == "11222333000181"


# ── buscar_por_id ─────────────────────────────────────────────────────────────


def test_buscar_por_id_retorna_none_se_nao_pertence(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(usuario_id=1), db_conn)
    db_conn.commit()
    assert repo.buscar_por_id(pj_id, 999, db_conn) is None


def test_buscar_por_id_retorna_pj_correta(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row is not None
    assert row["id"] == pj_id
    assert row["nome_fantasia"] == "Clínica Teste"


# ── criar ─────────────────────────────────────────────────────────────────────


def test_criar_retorna_id(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    assert isinstance(pj_id, int) and pj_id > 0


def test_criar_persiste_campos(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["cnpj"] == "11222333000181"
    assert row["nome_fantasia"] == "Clínica Teste"
    assert row["email"] == "clinica@test.com"


# ── atualizar ─────────────────────────────────────────────────────────────────


def test_atualizar_altera_campos(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.atualizar(pj_id, {**_dados_pj(), "nome_fantasia": "Novo Nome"}, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["nome_fantasia"] == "Novo Nome"


# ── desativar ─────────────────────────────────────────────────────────────────


def test_desativar_seta_ativo_zero(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.desativar(pj_id, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT ativo FROM pessoas_juridicas WHERE id = ?", (pj_id,)).fetchone()
    assert row["ativo"] == 0


# ── vincular / desvincular ────────────────────────────────────────────────────


def test_vincular_define_pj_ativa_id(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.vincular(pj_id, 1, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT pj_ativa_id FROM usuarios WHERE id = 1").fetchone()
    assert row["pj_ativa_id"] == pj_id


def test_desvincular_zera_pj_ativa_id(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.vincular(pj_id, 1, db_conn)
    db_conn.commit()
    repo.desvincular(1, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT pj_ativa_id FROM usuarios WHERE id = 1").fetchone()
    assert row["pj_ativa_id"] is None


# ── atualizar_logomarca ───────────────────────────────────────────────────────


def test_atualizar_logomarca_define_caminho(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.atualizar_logomarca(pj_id, "uploads/logomarcas/pj_1.png", db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["logomarca_foto"] == "uploads/logomarcas/pj_1.png"


def test_atualizar_logomarca_para_none_limpa_campo(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.atualizar_logomarca(pj_id, "uploads/logomarcas/pj_1.png", db_conn)
    db_conn.commit()
    repo.atualizar_logomarca(pj_id, None, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["logomarca_foto"] is None


# ── codigo ────────────────────────────────────────────────────────────────────


def test_criar_persiste_codigo(db_conn):
    _seed(db_conn)
    pj_id = repo.criar({**_dados_pj(), "codigo": "PJ001"}, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] == "PJ001"


def test_criar_sem_codigo_fica_none(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] is None


def test_atualizar_altera_codigo(db_conn):
    _seed(db_conn)
    pj_id = repo.criar({**_dados_pj(), "codigo": "PJ001"}, db_conn)
    db_conn.commit()
    repo.atualizar(pj_id, {**_dados_pj(), "codigo": "PJ002"}, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] == "PJ002"


def test_buscar_ativa_por_usuario_retorna_codigo(db_conn):
    _seed(db_conn)
    pj_id = repo.criar({**_dados_pj(), "codigo": "PJ001"}, db_conn)
    db_conn.commit()
    repo.vincular(pj_id, 1, db_conn)
    db_conn.commit()
    row = repo.buscar_ativa_por_usuario(1, db_conn)
    assert row["codigo"] == "PJ001"


def test_listar_todas_por_usuario_busca_por_codigo_exato(db_conn):
    _seed(db_conn)
    repo.criar({**_dados_pj(), "codigo": "PJ001"}, db_conn)
    repo.criar({**_dados_pj2(), "codigo": "PJ002"}, db_conn)
    db_conn.commit()
    resultado = repo.listar_todas_por_usuario(1, db_conn, busca="PJ001")
    assert len(resultado) == 1
    assert resultado[0]["codigo"] == "PJ001"


def test_listar_todas_por_usuario_busca_por_codigo_parcial(db_conn):
    _seed(db_conn)
    repo.criar({**_dados_pj(), "codigo": "PJ001"}, db_conn)
    repo.criar({**_dados_pj2(), "codigo": "PJ002"}, db_conn)
    db_conn.commit()
    resultado = repo.contar_todas_por_usuario(1, db_conn, busca="PJ00")
    assert resultado == 2


def test_listar_todas_por_usuario_busca_por_nome_fantasia_nao_regride(db_conn):
    _seed(db_conn)
    repo.criar(_dados_pj(), db_conn)
    repo.criar(_dados_pj2(), db_conn)
    db_conn.commit()
    resultado = repo.listar_todas_por_usuario(1, db_conn, busca="Beta")
    assert len(resultado) == 1
    assert resultado[0]["nome_fantasia"] == "Clínica Beta"


def test_listar_todas_por_usuario_busca_por_cnpj_nao_regride(db_conn):
    _seed(db_conn)
    repo.criar(_dados_pj(), db_conn)
    repo.criar(_dados_pj2(), db_conn)
    db_conn.commit()
    resultado = repo.listar_todas_por_usuario(1, db_conn, busca="11444777000161")
    assert len(resultado) == 1
    assert resultado[0]["cnpj"] == "11444777000161"


# ── reativar ──────────────────────────────────────────────────────────────────


def test_reativar_seta_ativo_um(db_conn):
    _seed(db_conn)
    pj_id = repo.criar(_dados_pj(), db_conn)
    db_conn.commit()
    repo.desativar(pj_id, db_conn)
    db_conn.commit()
    repo.reativar(pj_id, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT ativo FROM pessoas_juridicas WHERE id = ?", (pj_id,)).fetchone()
    assert row["ativo"] == 1
