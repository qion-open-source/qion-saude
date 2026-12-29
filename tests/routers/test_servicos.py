import re


def test_listar_servicos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/servicos/")
    assert resp.status_code == 403


def test_criar_servico(client_autenticado):
    resp = client_autenticado.post(
        "/servicos/novo",
        data={"codigo": "CONS01", "descricao": "Consulta padrão"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_criar_servico_codigo_duplicado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('EXIST', 'Existente')")
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/servicos/novo",
        data={"codigo": "EXIST", "descricao": "Outro"},
    )
    assert resp.status_code == 422


def test_criar_servico_com_valor_unitario_persiste(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/servicos/novo",
        data={"codigo": "VAL01", "descricao": "Com valor", "valor_unitario": "199.9"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT valor_unitario FROM servicos WHERE codigo='VAL01'").fetchone()
    assert row["valor_unitario"] == 199.9


def test_criar_servico_valor_negativo_422_com_eco(client_autenticado):
    resp = client_autenticado.post(
        "/servicos/novo",
        data={"codigo": "NEG01", "descricao": "Inválido", "valor_unitario": "-5"},
    )
    assert resp.status_code == 422
    assert "maior ou igual a zero" in resp.text
    assert 'value="NEG01"' in resp.text
    assert 'value="Inválido"' in resp.text


def test_toggle_servico(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('SV01', 'Serviço 1')")
    db_conn_com_dados.commit()
    cur = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='SV01'").fetchone()
    resp = client_autenticado.post(f"/servicos/{cur['id']}/desativar")
    assert resp.status_code == 200
    # toggle retorna HTML (partial _linha.html) para atualização in-place via HTMX
    assert "svc-row-" in resp.text


def test_form_editar_exibe_valor_unitario_com_duas_casas(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('FMT01', 'Formatado', 50)"
    )
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='FMT01'").fetchone()["id"]
    resp = client_autenticado.get(f"/servicos/{servico_id}/editar")
    assert resp.status_code == 200
    assert 'value="50.00"' in resp.text


def test_form_editar_valor_unitario_com_centavos(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('FMT02', 'Com centavos', 12.5)"
    )
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='FMT02'").fetchone()["id"]
    resp = client_autenticado.get(f"/servicos/{servico_id}/editar")
    assert resp.status_code == 200
    assert 'value="12.50"' in resp.text


def test_form_editar_valor_unitario_default_zero_formatado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('FMT03', 'Sem valor')")
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='FMT03'").fetchone()["id"]
    resp = client_autenticado.get(f"/servicos/{servico_id}/editar")
    assert resp.status_code == 200
    assert 'value="0.00"' in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_servicos_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('PS01', 'Page size')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/servicos/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_servicos_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('PS02', 'Page size')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/servicos/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_servicos_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('PS03', 'Page size')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/servicos/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_servico_preserva_page_size_no_retorno(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('RETPS', 'Ret page size')")
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='RETPS'").fetchone()["id"]

    resp = client_autenticado.get(f"/servicos/{servico_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/servicos/{servico_id}/editar",
        data={
            "codigo": "RETPS",
            "descricao": "Ret page size editado",
            "valor_unitario": "0",
            "ret_page": "1",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


def test_editar_servico_erro_reexibe_o_digitado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('EXIST', 'Existente')")
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('ED01', 'Antigo', 10)")
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='ED01'").fetchone()["id"]

    resp = client_autenticado.post(
        f"/servicos/{servico_id}/editar",
        data={"codigo": "EXIST", "descricao": "Descrição digitada", "valor_unitario": "33.3"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "já existe em outro serviço" in resp.text
    assert 'value="EXIST"' in resp.text
    assert 'value="Descrição digitada"' in resp.text
    assert 'value="33.30"' in resp.text
    assert f'action="/servicos/{servico_id}/editar"' in resp.text


# Item 1.3 do painel Aprendizado Coevolutivo: o valor que a pessoa limpou volta limpo, não "0.00".
def test_criar_servico_erro_devolve_o_valor_limpo(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('EXIST', 'Existente')")
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        "/servicos/novo", data={"codigo": "EXIST", "descricao": "Outra", "valor_unitario": ""}
    )

    assert resp.status_code == 422
    assert re.search(r'name="valor_unitario"[^>]*\svalue=""', resp.text)


def test_editar_servico_erro_devolve_o_valor_limpo(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao) VALUES ('EXIST', 'Existente')")
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('ED01', 'Antigo', 10)")
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo='ED01'").fetchone()["id"]

    resp = client_autenticado.post(
        f"/servicos/{servico_id}/editar",
        data={"codigo": "EXIST", "descricao": "Outra", "valor_unitario": ""},
    )

    assert resp.status_code == 422
    assert re.search(r'name="valor_unitario"[^>]*\svalue=""', resp.text)


def test_servico_com_valor_negativo_menor_que_um_centavo_volta_com_erro(client_autenticado, db_conn_com_dados):
    dados = {"codigo": "S8", "descricao": "Limpeza", "valor_unitario": "-0.001"}

    resp = client_autenticado.post("/servicos/novo", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM servicos WHERE codigo = 'S8'").fetchone()[0] == 0
