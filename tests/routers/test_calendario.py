import re
from datetime import date

from app.repositories.calendario import _pascoa, datas_bloqueadas

# ── testes existentes ──────────────────────────────────────────────────────────


def test_listar_calendario_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/calendario/")
    assert resp.status_code == 403


def test_criar_evento_pontual(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Natal", "tipo": "PONTUAL", "data_programada": "2026-12-25"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_toggle_evento(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, data_programada) "
        "VALUES (1, 'Feriado', 'PONTUAL', '2026-01-01')"
    )
    db_conn_com_dados.commit()
    ev = db_conn_com_dados.execute("SELECT id FROM calendario LIMIT 1").fetchone()
    resp = client_autenticado.post(f"/calendario/{ev['id']}/desativar")
    assert resp.status_code == 200
    # toggle retorna HTML (partial _linha.html) para atualização in-place via HTMX
    assert "cal-row-" in resp.text


def test_listar_eventos(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, data_programada) "
        "VALUES (1, 'Carnaval', 'PONTUAL', '2026-02-16')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/calendario/")
    assert resp.status_code == 200
    assert "Carnaval" in resp.text


# ── tipo FIXO ──────────────────────────────────────────────────────────────────


def test_criar_evento_fixo(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Natal", "tipo": "FIXO", "padrao": "12-25"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_criar_evento_fixo_padrao_invalido(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Inválido", "tipo": "FIXO", "padrao": "25/12"},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_datas_bloqueadas_fixo(db_conn):
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada, ativo)"
        " VALUES (NULL, 'Natal', 'FIXO', '12-25', '0000-00-00', 1)"
    )
    db_conn.commit()
    bloqueadas = datas_bloqueadas("2026-12-01", "2026-12-31", db_conn)
    assert "2026-12-25" in bloqueadas

    # mesmo registro cobre múltiplos anos
    bloqueadas_multi = datas_bloqueadas("2026-12-01", "2027-12-31", db_conn)
    assert "2026-12-25" in bloqueadas_multi
    assert "2027-12-25" in bloqueadas_multi


# ── tipo MOVEL ─────────────────────────────────────────────────────────────────


def test_criar_evento_movel(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Corpus Christi", "tipo": "MOVEL", "padrao": "PASCOA+60"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_criar_evento_movel_formula_invalida(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Inválido", "tipo": "MOVEL", "padrao": "NATAL+0"},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_pascoa_algoritmo():
    # datas conhecidas para validação do algoritmo
    assert _pascoa(2024) == date(2024, 3, 31)
    assert _pascoa(2025) == date(2025, 4, 20)
    assert _pascoa(2026) == date(2026, 4, 5)
    assert _pascoa(2000) == date(2000, 4, 23)


def test_datas_bloqueadas_movel(db_conn):
    # Sexta-feira Santa 2026 = Páscoa(2026) - 2 = 2026-04-03
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada, ativo)"
        " VALUES (NULL, 'Sexta Santa', 'MOVEL', 'PASCOA-2', '0000-00-00', 1)"
    )
    db_conn.commit()
    bloqueadas = datas_bloqueadas("2026-04-01", "2026-04-30", db_conn)
    assert "2026-04-03" in bloqueadas


def test_datas_bloqueadas_movel_pascoa_pura(db_conn):
    from app.repositories.calendario import _invalidar_cache

    _invalidar_cache()
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada, ativo)"
        " VALUES (NULL, 'Páscoa', 'MOVEL', 'PASCOA', '0000-00-00', 1)"
    )
    db_conn.commit()
    bloqueadas = datas_bloqueadas("2026-04-01", "2026-04-30", db_conn)
    assert "2026-04-05" in bloqueadas


# ── page_size configurável ───────────────────────────────────────────────────


def _inserir_evento(db, titulo: str, dia: str) -> None:
    db.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, data_programada) VALUES (1, ?, 'PONTUAL', ?)",
        (titulo, dia),
    )


def test_buscar_eventos_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "PS Evento", "2026-05-01")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/calendario/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_eventos_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "PS Evento2", "2026-05-02")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/calendario/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_eventos_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "PS Evento3", "2026-05-03")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/calendario/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_evento_preserva_page_size_no_retorno(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "Ret PS", "2026-05-04")
    db_conn_com_dados.commit()
    evento_id = db_conn_com_dados.execute("SELECT id FROM calendario WHERE titulo='Ret PS'").fetchone()["id"]

    resp = client_autenticado.get(f"/calendario/{evento_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/calendario/{evento_id}/editar",
        data={
            "titulo": "Ret PS Editado",
            "tipo": "PONTUAL",
            "data_programada": "2026-05-04",
            "ret_page": "1",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


def test_datas_bloqueadas_nao_expande_inativos(db_conn):
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada, ativo)"
        " VALUES (NULL, 'Natal', 'FIXO', '12-25', '0000-00-00', 0)"
    )
    db_conn.commit()
    bloqueadas = datas_bloqueadas("2026-12-01", "2026-12-31", db_conn)
    assert "2026-12-25" not in bloqueadas


def test_editar_evento_erro_reexibe_o_digitado(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "Evento do banco", "2026-05-05")
    db_conn_com_dados.commit()
    sql = "SELECT id FROM calendario WHERE titulo='Evento do banco'"
    evento_id = db_conn_com_dados.execute(sql).fetchone()["id"]

    resp = client_autenticado.post(
        f"/calendario/{evento_id}/editar",
        data={"titulo": "Título digitado", "tipo": "FIXO", "padrao": "25/12", "ret_page": "1"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert 'value="Título digitado"' in resp.text
    assert 'value="25/12"' in resp.text
    assert '<option value="FIXO" selected>' in resp.text
    assert f'action="/calendario/{evento_id}/editar"' in resp.text
    assert "Evento do banco" not in resp.text


# Item 1.3 do painel Aprendizado Coevolutivo: a data enviada volta mesmo quando o tipo enviado a esconde.
def test_editar_evento_erro_devolve_a_data_enviada(client_autenticado, db_conn_com_dados):
    _inserir_evento(db_conn_com_dados, "Evento pontual", "2026-05-05")
    db_conn_com_dados.commit()
    sql = "SELECT id FROM calendario WHERE titulo='Evento pontual'"
    evento_id = db_conn_com_dados.execute(sql).fetchone()["id"]

    resp = client_autenticado.post(
        f"/calendario/{evento_id}/editar",
        data={"titulo": "X", "tipo": "FIXO", "padrao": "25/12", "data_programada": "2026-07-01"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert re.search(r'name="data_programada"\s+value="2026-07-01"', resp.text)


def test_criar_evento_erro_reexibe_o_digitado(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Título digitado", "tipo": "MOVEL", "padrao": "NATAL+0", "data_programada": "2026-07-01"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert 'value="Título digitado"' in resp.text
    assert '<option value="MOVEL" selected>' in resp.text
    assert 'value="NATAL+0"' in resp.text
    assert re.search(r'name="data_programada"\s+value="2026-07-01"', resp.text)
