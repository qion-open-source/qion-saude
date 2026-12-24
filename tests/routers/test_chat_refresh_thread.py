# Item 3.15 do painel WhatsApp: o refresh de 30 s troca só as bolhas e preserva o texto digitado no rodapé.


def _pessoa_com_telefone(db, telefone="+5511999999999"):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (telefone,))
    db.commit()


def _recebida(db, wamid="w1", de_numero="5511999999999", pessoa_id=2):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'text', 'Oi do paciente', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    db.commit()


def _polling(client, janela):
    return client.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "parcial": "1", "janela": janela})


def test_polling_devolve_so_as_bolhas(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert resp.status_code == 200
    assert "Oi do paciente" in resp.text
    assert "chat-painel-header" not in resp.text
    assert 'id="chat-thread"' not in resp.text


def test_polling_com_a_mesma_janela_nao_troca_o_rodape(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert "hx-swap-oob" not in resp.text
    assert 'id="form-chat-responder"' not in resp.text


def test_polling_com_janela_que_abriu_troca_o_rodape(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = _polling(client_autenticado, "0")
    assert 'id="chat-rodape-bloco" hx-swap-oob="true"' in resp.text
    assert 'id="form-chat-responder"' in resp.text
    assert '"janela": "1"' in resp.text and '"parcial": "1"' in resp.text


def test_polling_com_janela_que_fechou_troca_o_rodape(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert 'id="chat-rodape-bloco" hx-swap-oob="true"' in resp.text
    assert 'id="chat-corpo-fechado"' in resp.text
    assert '"janela": "0"' in resp.text and '"parcial": "1"' in resp.text


def test_polling_continua_marcando_como_lida(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert resp.headers.get("HX-Trigger") == "chatLido"
    nao_lidas = db_conn_com_dados.execute("SELECT COUNT(*) FROM wapp_mensagens_recebidas WHERE lida_em IS NULL")
    assert nao_lidas.fetchone()[0] == 0


def test_painel_aponta_o_polling_para_as_bolhas(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'id="chat-rodape-bloco"' in resp.text
    assert 'hx-target="#chat-thread"\n     hx-swap="innerHTML"></div>' in resp.text
    assert '"janela": "1"' in resp.text and '"parcial": "1"' in resp.text


# Item 1.116 do painel Achados de Uso: a resposta digitada não some quando a janela de 24 h fecha.
def test_rodape_aberto_leva_o_texto_digitado_no_polling(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'id="form-chat-responder"' in resp.text
    assert 'hx-include="#chat-corpo-resposta"' in resp.text


def test_polling_com_janela_que_fechou_guarda_o_texto_digitado(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/conversa",
        data={"pessoa_id": 2, "parcial": "1", "janela": "1", "corpo": "Resposta digitada"},
    )
    assert 'id="chat-rodape-bloco" hx-swap-oob="true"' in resp.text
    assert (
        '<textarea id="chat-corpo-fechado" readonly rows="2" placeholder="Mensagem desabilitada">'
        "Resposta digitada</textarea>"
    ) in resp.text
    assert '"corpo": "Resposta digitada"' in resp.text
    assert 'hx-include="#chat-corpo-resposta"' not in resp.text


def test_polling_com_janela_que_fechou_sem_texto_segue_desabilitado(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert (
        '<textarea id="chat-corpo-fechado" disabled rows="2" placeholder="Mensagem desabilitada"></textarea>'
    ) in resp.text
    assert "readonly" not in resp.text


def test_nova_mensagem_aberta_pela_conversa_traz_o_texto_digitado(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem/abrir",
        data={"pessoa_id": 2, "numero": "+5511999999999", "corpo": "Resposta digitada"},
    )
    assert resp.status_code == 200
    assert 'name="corpo" rows="4" required>Resposta digitada</textarea>' in resp.text


# Item 1.118 do painel Achados de Uso: o texto guardado com a janela fechada volta quando a janela reabre.
def test_rodape_fechado_com_texto_leva_o_texto_no_polling(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/conversa",
        data={"pessoa_id": 2, "parcial": "1", "janela": "1", "corpo": "Resposta digitada"},
    )
    assert 'hx-include="#chat-corpo-guardado"' in resp.text
    assert '<input type="hidden" id="chat-corpo-guardado" name="corpo" value="Resposta digitada">' in resp.text


def test_texto_guardado_vai_escapado_no_campo(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/conversa",
        data={"pessoa_id": 2, "parcial": "1", "janela": "1", "corpo": 'Diga "oi" <b>'},
    )
    assert 'name="corpo" value="Diga &#34;oi&#34; &lt;b&gt;">' in resp.text


def test_polling_com_janela_que_reabriu_devolve_o_texto_guardado(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/conversa",
        data={"pessoa_id": 2, "parcial": "1", "janela": "0", "corpo": "Resposta digitada"},
    )
    assert 'id="chat-rodape-bloco" hx-swap-oob="true"' in resp.text
    assert (
        '<textarea id="chat-corpo-resposta" name="corpo" rows="2" required placeholder="Digite uma mensagem...">'
        "Resposta digitada</textarea>"
    ) in resp.text


def test_rodape_fechado_sem_texto_nao_leva_campo_no_polling(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = _polling(client_autenticado, "1")
    assert "chat-corpo-guardado" not in resp.text


def test_painel_aberto_comeca_com_a_caixa_vazia(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _recebida(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert (
        '<textarea id="chat-corpo-resposta" name="corpo" rows="2" required placeholder="Digite uma mensagem...">'
        "</textarea>"
    ) in resp.text
    assert "chat-corpo-guardado" not in resp.text
