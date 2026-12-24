def test_get_mensagens_recebidas_retorna_html(client_autenticado):
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_mensagens_recebidas_tem_botao_limpar_filtros(client_autenticado):
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert 'data-clear="#recebidas-data-inicio, #recebidas-data-fim"' in resp.text
    assert 'aria-label="Limpar filtros"' in resp.text


def test_get_mensagens_recebidas_labels_tem_for_e_ids_unicos(client_autenticado):
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert 'for="recebidas-data-inicio"' in resp.text
    assert 'for="recebidas-data-fim"' in resp.text
    assert resp.text.count('id="recebidas-data-inicio"') == 1
    assert resp.text.count('id="recebidas-data-fim"') == 1


def test_get_mensagens_recebidas_buscar_retorna_partial(client_autenticado):
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_mensagens_recebidas_filtro_data(client_autenticado):
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar?data_inicio=2025-01-01&data_fim=2025-12-31")
    assert resp.status_code == 200


def _inserir_mensagem_recebida(conn, wamid, de_numero, criado_em=None):
    if criado_em:
        conn.execute(
            "INSERT INTO wapp_mensagens_recebidas "
            "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado, criado_em) "
            "VALUES (?, ?, 'text', 'Oi', '{}', '0', 0, ?)",
            (wamid, de_numero, criado_em),
        )
    else:
        conn.execute(
            "INSERT INTO wapp_mensagens_recebidas "
            "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
            "VALUES (?, ?, 'text', 'Oi', '{}', '0', 0)",
            (wamid, de_numero),
        )
    conn.commit()


def test_responder_visivel_dentro_da_janela(client_autenticado, db_conn_com_dados):
    _inserir_mensagem_recebida(db_conn_com_dados, "wamid-janela-a", "5511999999999")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert resp.status_code == 200
    assert "mensagem_recebida_id=" in resp.text
    assert ">Responder<" in resp.text


def test_responder_oculto_fora_da_janela(client_autenticado, db_conn_com_dados):
    _inserir_mensagem_recebida(db_conn_com_dados, "wamid-janela-b", "5511999999998", criado_em="2020-01-01 00:00:00")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert resp.status_code == 200
    assert ">Responder<" not in resp.text


def _inserir_sem_numero_ou_aviso(conn, wamid, de_numero, tipo):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado, bsuid) "
        "VALUES (?, ?, ?, 'Oi', '{}', '0', 1, 'US.111')",
        (wamid, de_numero, tipo),
    )
    conn.commit()


# Item 3.66: quem escreveu sem número recebe a resposta pela conversa no Chat.
def test_sem_numero_na_janela_leva_ao_chat(client_autenticado, db_conn_com_dados):
    _inserir_sem_numero_ou_aviso(db_conn_com_dados, "wamid-sem-numero", "", "text")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert resp.status_code == 200
    assert ">Abrir o Chat<" in resp.text
    assert "ainda não é possível responder" not in resp.text


# Item 3.65: o aviso do WhatsApp não mostra "Responder" e diz por quê.
def test_aviso_do_whatsapp_nao_mostra_responder(client_autenticado, db_conn_com_dados):
    _inserir_sem_numero_ou_aviso(db_conn_com_dados, "wamid-aviso", "5511999999995", "system")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/")
    assert resp.status_code == 200
    assert ">Responder<" not in resp.text
    assert "Aviso do WhatsApp: não é mensagem da pessoa" in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_mensagens_recebidas_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _inserir_mensagem_recebida(db_conn_com_dados, "wamid-ps-1", "5511999999997")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_mensagens_recebidas_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _inserir_mensagem_recebida(db_conn_com_dados, "wamid-ps-2", "5511999999996")
    resp = client_autenticado.get("/mensageria/mensagens-recebidas/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text
