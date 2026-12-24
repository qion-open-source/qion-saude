from app.repositories import calendario as repo


def _criar_pontual(db, titulo: str, data: str, usuario_id: int = 1) -> int:
    eid = repo.criar_evento(usuario_id, titulo, "PONTUAL", None, data, db)
    db.commit()
    return eid


def _criar_usuario(db) -> None:
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.commit()


# ── criar_evento ──────────────────────────────────────────────────────────────


def test_criar_evento_pontual_insere(db_conn):
    _criar_usuario(db_conn)
    eid = _criar_pontual(db_conn, "Feriado Nacional", "2026-09-07")
    row = repo.buscar_por_id(eid, db_conn)
    assert row is not None
    assert row["titulo"] == "Feriado Nacional"
    assert row["tipo"] == "PONTUAL"
    assert row["data_programada"] == "2026-09-07"


# ── datas_bloqueadas: PONTUAL ─────────────────────────────────────────────────


def test_datas_bloqueadas_pontual_data_exata(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "Recesso", "2026-07-09")
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-07-01", "2026-07-31", db_conn)
    assert "2026-07-09" in bloqueadas


def test_datas_bloqueadas_fora_do_range_nao_aparece(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "Evento Agosto", "2026-08-15")
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-07-01", "2026-07-31", db_conn)
    assert "2026-08-15" not in bloqueadas


# ── datas_bloqueadas: FIXO ────────────────────────────────────────────────────


def test_datas_bloqueadas_fixo_expande_para_ano(db_conn):
    _criar_usuario(db_conn)
    repo.criar_evento(1, "Natal", "FIXO", "12-25", "0000-00-00", db_conn)
    db_conn.commit()
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-12-01", "2026-12-31", db_conn)
    assert "2026-12-25" in bloqueadas


# ── datas_bloqueadas: MOVEL (Páscoa) ─────────────────────────────────────────


def test_datas_bloqueadas_movel_pascoa_2026(db_conn):
    """Páscoa 2026 = 05/04; PASCOA-2 (Sexta-feira Santa) = 03/04."""
    _criar_usuario(db_conn)
    repo.criar_evento(1, "Sexta-feira Santa", "MOVEL", "PASCOA-2", "0000-00-00", db_conn)
    db_conn.commit()
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-04-01", "2026-04-30", db_conn)
    assert "2026-04-03" in bloqueadas


# ── cache: invalidação ────────────────────────────────────────────────────────


def test_datas_bloqueadas_cache_invalida_apos_criar(db_conn):
    _criar_usuario(db_conn)
    repo._invalidar_cache()
    antes = repo.datas_bloqueadas("2026-11-01", "2026-11-30", db_conn)
    assert "2026-11-15" not in antes

    _criar_pontual(db_conn, "Proclamação da República", "2026-11-15")
    # criar_evento já invalida o cache
    depois = repo.datas_bloqueadas("2026-11-01", "2026-11-30", db_conn)
    assert "2026-11-15" in depois


# ── definir_ativo ─────────────────────────────────────────────────────────────


def test_definir_ativo_grava_o_valor_e_invalida_cache(db_conn):
    _criar_usuario(db_conn)
    eid = _criar_pontual(db_conn, "Evento", "2026-10-12")
    repo.definir_ativo(eid, False, db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(eid, db_conn)
    assert row["ativo"] == 0
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-10-01", "2026-10-31", db_conn)
    assert "2026-10-12" not in bloqueadas


# ── listar_eventos ────────────────────────────────────────────────────────────


def test_listar_eventos_paginado_retorna_correto(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "A", "2026-01-01")
    _criar_pontual(db_conn, "B", "2026-02-01")
    assert repo.contar_eventos(True, db_conn) == 2
    rows = repo.listar_eventos(True, db_conn, offset=0, limit=10)
    assert len(rows) == 2


# ── atualizar_evento / buscar_eventos_por_titulo_e_data / upsert_evento ──────


def test_atualizar_evento_persiste_campos(db_conn):
    _criar_usuario(db_conn)
    eid = _criar_pontual(db_conn, "Original", "2026-05-01")
    repo.atualizar_evento(eid, "Atualizado", "PONTUAL", None, "2026-05-02", db_conn)
    db_conn.commit()
    row = repo.buscar_por_id(eid, db_conn)
    assert row["titulo"] == "Atualizado"
    assert row["data_programada"] == "2026-05-02"


def test_buscar_eventos_por_titulo_e_data_mistura_existentes_e_inexistentes(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "Evento Existente", "2026-05-01")
    resultado = repo.buscar_eventos_por_titulo_e_data(
        [("evento existente", "2026-05-01"), ("inexistente", "2099-01-01")], db_conn
    )
    assert set(resultado.keys()) == {("evento existente", "2026-05-01")}
    assert "id" in resultado[("evento existente", "2026-05-01")]
    assert "ativo" in resultado[("evento existente", "2026-05-01")]


def test_upsert_evento_insere_quando_nao_existe(db_conn):
    _criar_usuario(db_conn)
    repo.upsert_evento(
        {"criado_por": 1, "titulo": "Novo Evento", "tipo": "PONTUAL", "data_programada": "2026-06-01"}, db_conn
    )
    db_conn.commit()
    assert repo.contar_eventos(False, db_conn) == 1


def test_upsert_evento_atualiza_quando_ja_existe(db_conn):
    _criar_usuario(db_conn)
    eid = _criar_pontual(db_conn, "Evento Existente", "2026-06-01")
    repo.upsert_evento(
        {"titulo": "evento existente", "tipo": "PONTUAL", "data_programada": "2026-06-01", "padrao": None}, db_conn
    )
    db_conn.commit()
    assert repo.contar_eventos(False, db_conn) == 1
    row = repo.buscar_por_id(eid, db_conn)
    assert row["titulo"] == "evento existente"


# ── contar_eventos / listar_eventos — filtro busca ────────────────────────────


def test_contar_e_listar_eventos_filtro_busca_por_titulo(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "Recesso de Natal", "2026-12-24")
    _criar_pontual(db_conn, "Outro Evento", "2026-01-01")
    assert repo.contar_eventos(False, db_conn, busca="natal") == 1
    rows = repo.listar_eventos(False, db_conn, busca="natal")
    assert len(rows) == 1
    assert rows[0]["titulo"] == "Recesso de Natal"


def test_contar_e_listar_eventos_filtro_busca_por_padrao(db_conn):
    _criar_usuario(db_conn)
    repo.criar_evento(1, "Natal", "FIXO", "12-25", "0000-00-00", db_conn)
    repo.criar_evento(1, "Ano Novo", "FIXO", "01-01", "0000-00-00", db_conn)
    db_conn.commit()
    assert repo.contar_eventos(False, db_conn, busca="12-25") == 1
    rows = repo.listar_eventos(False, db_conn, busca="12-25")
    assert len(rows) == 1
    assert rows[0]["padrao"] == "12-25"


def test_contar_e_listar_eventos_filtro_busca_por_data_programada(db_conn):
    _criar_usuario(db_conn)
    _criar_pontual(db_conn, "Evento A", "2026-03-15")
    _criar_pontual(db_conn, "Evento B", "2026-04-20")
    assert repo.contar_eventos(False, db_conn, busca="2026-03-15") == 1
    rows = repo.listar_eventos(False, db_conn, busca="2026-03-15")
    assert len(rows) == 1
    assert rows[0]["data_programada"] == "2026-03-15"


# ── edge cases: 29/02 e cache-hit de datas_bloqueadas ─────────────────────────


def test_expandir_fixo_29_02_pula_ano_nao_bissexto_e_inclui_bissexto(db_conn):
    _criar_usuario(db_conn)
    repo.criar_evento(1, "Evento Bissexto", "FIXO", "02-29", "0000-00-00", db_conn)
    db_conn.commit()
    repo._invalidar_cache()
    bloqueadas = repo.datas_bloqueadas("2026-01-01", "2028-12-31", db_conn)
    assert "2028-02-29" in bloqueadas
    assert not any(d.startswith("2026-02-29") or d.startswith("2027-02-29") for d in bloqueadas)


def test_datas_bloqueadas_cache_hit_nao_reflete_insert_sem_invalidar(db_conn):
    _criar_usuario(db_conn)
    repo._invalidar_cache()
    primeira = repo.datas_bloqueadas("2026-09-01", "2026-09-30", db_conn)
    assert "2026-09-20" not in primeira

    # INSERT cru — bypassa criar_evento, que invalidaria o cache
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada) "
        "VALUES (1, 'Evento Direto', 'PONTUAL', NULL, '2026-09-20')"
    )
    db_conn.commit()

    segunda = repo.datas_bloqueadas("2026-09-01", "2026-09-30", db_conn)
    assert "2026-09-20" not in segunda
