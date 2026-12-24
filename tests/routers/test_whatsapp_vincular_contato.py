def _recebida(db, wamid, de_numero, pessoa_id=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    db.commit()


def _entrar_como(client, conn, papel, email):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(conn, papel, email)
    client.cookies.set("qion_session", criar_cookie_sessao(uid))


def _telefone(db, pessoa_id):
    return db.execute("SELECT telefone FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()[0]


def test_conversa_nao_cadastrada_oferece_vincular_a_cadastro_existente(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert 'hx-post="/mensageria/chat/vincular-contato/abrir"' in resp.text
    assert "Vincular a cadastro existente" in resp.text


def test_formulario_de_vincular_busca_pessoas_para_o_numero(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/mensageria/chat/vincular-contato/abrir", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert 'id="vincular-busca"' in resp.text
    assert 'hx-post="/mensageria/chat/vincular-contato/buscar" hx-params="q,numero"' in resp.text
    assert 'hx-vals=\'{"numero": "+5511977776666"}\'' in resp.text


def test_busca_de_vincular_devolve_um_formulario_por_pessoa(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato/buscar", data={"numero": "+5511977776666", "q": "paciente"}
    )
    assert resp.status_code == 200
    assert 'name="pessoa_id" value="2"' in resp.text
    assert 'name="numero" value="+5511977776666"' in resp.text


def test_vincular_pessoa_sem_telefone_devolve_a_conversa_dela(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato", data={"numero": "+5511977776666", "pessoa_id": "2"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#chat-painel"
    assert "Paciente Teste" in resp.text
    assert "Vincular a cadastro existente" not in resp.text
    assert _telefone(db_conn_com_dados, 2) == "+5511977776666"


def test_vincular_pessoa_com_outro_numero_pergunta_antes_de_trocar(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '+5511900001111' WHERE id = 2")
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato", data={"numero": "+5511977776666", "pessoa_id": "2"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert "Trocar o número" in resp.text
    assert 'name="substituir" value="1"' in resp.text
    assert _telefone(db_conn_com_dados, 2) == "+5511900001111"


def test_vincular_confirmado_troca_o_numero(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '+5511900001111' WHERE id = 2")
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato",
        data={"numero": "+5511977776666", "pessoa_id": "2", "substituir": "1"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#chat-painel"
    assert _telefone(db_conn_com_dados, 2) == "+5511977776666"


def test_vincular_sem_pessoa_mostra_o_erro_no_modal(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/mensageria/chat/vincular-contato", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert "Selecione a pessoa do cadastro" in resp.text


def test_profissional_nao_vincula_contato(client_autenticado, db_conn_com_dados):
    _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "prof-326@teste.com")
    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato", data={"numero": "+5511977776666", "pessoa_id": "2"}
    )
    assert resp.status_code == 403
    assert _telefone(db_conn_com_dados, 2) is None


def test_vincular_cadastro_mesclado_e_recusado(client_autenticado, db_conn_com_dados):
    fica = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db_conn_com_dados.commit()
    antes = _telefone(db_conn_com_dados, 2)

    resp = client_autenticado.post(
        "/mensageria/chat/vincular-contato", data={"numero": "+5511977776666", "pessoa_id": "2"}
    )

    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert "foi mesclado com outro" in resp.text
    assert _telefone(db_conn_com_dados, 2) == antes
