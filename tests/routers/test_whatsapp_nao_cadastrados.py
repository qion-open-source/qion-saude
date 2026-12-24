def _recebida(db, wamid, de_numero, pessoa_id=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    db.commit()


def test_conversa_de_numero_nao_cadastrado_mostra_etiqueta_e_atalho(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "Não cadastrado" in resp.text
    assert 'href="/pacientes/novo?mensagem_recebida_id=' in resp.text
    assert "telefone=" not in resp.text


def test_lista_de_conversas_marca_numero_nao_cadastrado(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert "Não cadastrado" in resp.text


def test_conversa_de_pessoa_cadastrada_nao_mostra_etiqueta(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '+5511977776666' WHERE id = 2")
    db_conn_com_dados.commit()
    _recebida(db_conn_com_dados, "w1", "+5511977776666", pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "Não cadastrado" not in resp.text


def test_mensagens_recebidas_de_numero_nao_cadastrado_tem_atalho(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar")
    assert resp.status_code == 200
    assert "Não cadastrado" in resp.text
    assert "/pacientes/novo?mensagem_recebida_id=" in resp.text
    assert "telefone=" not in resp.text


def test_novo_paciente_preenche_o_telefone_vindo_do_chat(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    rid = db_conn_com_dados.execute("SELECT id FROM wapp_mensagens_recebidas WHERE wamid = 'w1'").fetchone()[0]
    resp = client_autenticado.get("/pacientes/novo", params={"mensagem_recebida_id": rid})
    assert resp.status_code == 200
    assert 'value="(11) 97777-6666"' in resp.text
