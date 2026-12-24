def _recebida(db, wamid, bsuid, perfil_nome=None, criado_em=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, bsuid, perfil_nome, criado_em) "
        "VALUES (?, '', 'text', ?, '{}', '0', ?, ?, COALESCE(?, CURRENT_TIMESTAMP))",
        (wamid, f"Oi de {wamid}", bsuid, perfil_nome, criado_em),
    )
    db.commit()


def test_lista_mostra_quem_chega_sem_numero_com_link_pelo_bsuid(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana")
    _recebida(db_conn_com_dados, "w2", "US.222", "Bruno")
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert "~Ana" in resp.text
    assert "~Bruno" in resp.text
    assert 'hx-post="/mensageria/chat/conversa"' in resp.text
    assert 'hx-vals=\'{"bsuid": "US.111"}\'' in resp.text
    assert 'hx-vals=\'{"bsuid": "US.222"}\'' in resp.text
    assert "Sem número" in resp.text


def test_conversa_sem_numero_mostra_so_as_mensagens_da_pessoa_e_bloqueia_resposta(
    client_autenticado, db_conn_com_dados
):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana", "2020-01-01 00:00:00")
    _recebida(db_conn_com_dados, "w2", "US.222", "Bruno", "2020-01-01 00:00:00")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"bsuid": "US.111"})
    assert resp.status_code == 200
    assert "~Ana" in resp.text
    assert "Oi de w1" in resp.text
    assert "Oi de w2" not in resp.text
    assert "voltam quando ela escrever de novo" in resp.text
    assert "/mensageria/chat/pedir-numero" not in resp.text
    assert 'id="form-chat-responder"' not in resp.text
    assert "Salvar contato" not in resp.text
    assert "Cadastrar paciente" not in resp.text
    assert "/mensageria/chat/nova-mensagem" not in resp.text
    assert '{"bsuid": "US.111", "janela": "0", "parcial": "1"}' in resp.text
    assert resp.headers.get("HX-Trigger") == "chatLido"


def test_conversa_sem_numero_marca_como_lidas_so_as_do_bsuid(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111")
    _recebida(db_conn_com_dados, "w2", "US.222")
    client_autenticado.post("/mensageria/chat/conversa", data={"bsuid": "US.111"})
    lidas = {
        r["wamid"]: r["lida_em"] is not None
        for r in db_conn_com_dados.execute("SELECT wamid, lida_em FROM wapp_mensagens_recebidas")
    }
    assert lidas == {"w1": True, "w2": False}


def test_conversa_sem_numero_confirma_a_leitura_na_meta(client_autenticado, db_conn_com_dados, monkeypatch):
    config = {"wapp_token": "tok-teste", "wapp_phone_id": "phone-teste"}
    chamadas = []

    async def _marcar(wamid, cfg):
        chamadas.append((wamid, cfg))

    monkeypatch.setattr("app.services.whatsapp_config.obter_ativa", lambda conn: config)
    monkeypatch.setattr("app.whatsapp.api_client.marcar_como_lida", _marcar, raising=False)
    _recebida(db_conn_com_dados, "w1", "US.111")
    _recebida(db_conn_com_dados, "w2", "US.222")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"bsuid": "US.111"})
    assert resp.status_code == 200
    assert chamadas == [("w1", config)]


# ── Item 3.28: resposta pelo BSUID, pedido do número e número compartilhado ──


def _fila_do_bsuid(db, bsuid):
    return db.execute(
        "SELECT corpo, pede_numero, numero_destino, pessoa_id FROM mensagem_fila WHERE bsuid_destino = ? ORDER BY id",
        (bsuid,),
    ).fetchall()


def test_conversa_sem_numero_na_janela_tem_resposta_e_pedido_do_numero(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"bsuid": "US.111"})
    assert resp.status_code == 200
    assert 'id="form-chat-responder"' in resp.text
    assert '<input type="hidden" name="bsuid" value="US.111">' in resp.text
    assert 'hx-post="/mensageria/chat/pedir-numero"' in resp.text
    assert "não compartilhou o número" not in resp.text
    assert "/mensageria/chat/nova-mensagem" not in resp.text


def test_responder_sem_numero_entra_na_fila_pelo_bsuid(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana")
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "", "numero_destino": "", "bsuid": "US.111", "corpo": "Olá, Ana"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Trigger") == "chatMensagemEnviada"
    assert "Olá, Ana" in resp.text
    assert [tuple(r) for r in _fila_do_bsuid(db_conn_com_dados, "US.111")] == [("Olá, Ana", 0, None, None)]


def test_responder_sem_numero_fora_da_janela_mostra_o_aviso(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana", "2020-01-01 00:00:00")
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "", "numero_destino": "", "bsuid": "US.111", "corpo": "Olá, Ana"},
    )
    assert resp.status_code == 200
    assert "Fora da janela de 24 horas da Meta" in resp.text
    assert resp.headers.get("HX-Trigger") is None
    assert _fila_do_bsuid(db_conn_com_dados, "US.111") == []


def test_pedir_numero_entra_na_fila_como_mensagem_interativa(client_autenticado, db_conn_com_dados):
    from app.services import mensageria as svc

    _recebida(db_conn_com_dados, "w1", "US.111", "Ana")
    resp = client_autenticado.post("/mensageria/chat/pedir-numero", data={"bsuid": "US.111"})
    assert resp.status_code == 200
    assert resp.headers.get("HX-Trigger") == "chatMensagemEnviada"
    assert [tuple(r) for r in _fila_do_bsuid(db_conn_com_dados, "US.111")] == [(svc.TEXTO_PEDIDO_NUMERO, 1, None, None)]


def test_conversa_sem_numero_mostra_o_numero_compartilhado_e_as_acoes(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "US.111", "Ana")
    db_conn_com_dados.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, "
        "bsuid, numero_compartilhado) VALUES ('w2', '', 'contacts', 'Número compartilhado: +5511977776666', '{}', '0', "
        "'US.111', '+5511977776666')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"bsuid": "US.111"})
    assert resp.status_code == 200
    assert "Número compartilhado:" in resp.text
    assert 'hx-post="/mensageria/chat/salvar-contato/abrir"' in resp.text
    assert 'hx-post="/mensageria/chat/vincular-contato/abrir"' in resp.text
    assert "Abrir a conversa pelo número" in resp.text
    assert resp.text.count('{"numero": "+5511977776666"}') == 3
