def _enviada(db, entregue_em=None, lido_em=None):
    cur = db.execute(
        "INSERT INTO mensagem_fila "
        "(usuario_id, pessoa_id, corpo, numero_destino, status, wamid, enviado_em, entregue_em, lido_em) "
        "VALUES (1, 2, 'Oi', '+5511977776666', 'enviado', 'w-entrega', CURRENT_TIMESTAMP, ?, ?)",
        (entregue_em, lido_em),
    )
    db.commit()
    return cur.lastrowid


def _conversa(client):
    return client.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "numero": "+5511977776666"})


def test_bolha_do_chat_mostra_lida(client_autenticado, db_conn_com_dados):
    _enviada(db_conn_com_dados, "2026-10-20 10:01:00", "2026-10-20 10:02:00")
    resp = _conversa(client_autenticado)
    assert resp.status_code == 200
    assert 'status-lido">Lida</span>' in resp.text


def test_bolha_do_chat_mostra_entregue(client_autenticado, db_conn_com_dados):
    _enviada(db_conn_com_dados, "2026-10-20 10:01:00")
    resp = _conversa(client_autenticado)
    assert resp.status_code == 200
    assert 'status-entregue">Entregue</span>' in resp.text


def test_detalhe_da_fila_mostra_entrega_e_leitura(client_autenticado, db_conn_com_dados):
    mid = _enviada(db_conn_com_dados, "2026-10-20 10:01:00", "2026-10-20 10:02:00")
    resp = client_autenticado.get(f"/mensageria/fila/{mid}/ver")
    assert resp.status_code == 200
    assert "Entregue em" in resp.text
    assert "Lida em" in resp.text
    assert 'status-lido">Lida</span>' in resp.text


def test_lista_da_fila_mostra_lida(client_autenticado, db_conn_com_dados):
    _enviada(db_conn_com_dados, "2026-10-20 10:01:00", "2026-10-20 10:02:00")
    resp = client_autenticado.get("/mensageria/fila/buscar", params={"status": "enviado"})
    assert resp.status_code == 200
    assert 'status-lido">Lida</span>' in resp.text
