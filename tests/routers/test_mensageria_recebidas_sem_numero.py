def _recebida(db, wamid, de_numero, bsuid=None, perfil_nome=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, bsuid, perfil_nome) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0', ?, ?)",
        (wamid, de_numero, bsuid, perfil_nome),
    )
    db.commit()


def test_recebida_sem_numero_nao_oferece_responder_nem_cadastrar(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "", "US.111", "Ana")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar")
    assert resp.status_code == 200
    assert "~Ana · Sem número" in resp.text
    assert "/pacientes/novo?telefone=" not in resp.text
    assert "/mensageria/fila/nova?numero=" not in resp.text


def test_recebida_com_numero_continua_com_responder_e_cadastrar(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "BR.222", "Maria")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar")
    assert resp.status_code == 200
    assert "Sem número" not in resp.text
    assert 'href="/pacientes/novo?mensagem_recebida_id=' in resp.text
    assert "/mensageria/fila/nova?mensagem_recebida_id=" in resp.text
    assert "%2B5511977776666" not in resp.text
