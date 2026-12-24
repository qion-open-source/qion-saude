def _recebida(db, wamid, de_numero, perfil_nome=None, pessoa_id=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, perfil_nome) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', ?)",
        (wamid, de_numero, pessoa_id, perfil_nome),
    )
    db.commit()


def _entrar_como(client, conn, papel, email):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(conn, papel, email)
    client.cookies.set("qion_session", criar_cookie_sessao(uid))


def _pessoas_com_telefone(db, telefone):
    return db.execute("SELECT COUNT(*) FROM pessoas WHERE telefone = ?", (telefone,)).fetchone()[0]


def test_conversa_nao_cadastrada_mostra_o_nome_do_perfil_e_salvar_contato(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "~Maria Souza" in resp.text
    assert 'hx-post="/mensageria/chat/salvar-contato/abrir"' in resp.text
    assert 'hx-vals=\'{"numero": "+5511977776666"}\'' in resp.text
    assert 'href="/pacientes/novo?mensagem_recebida_id=' in resp.text


def test_lista_de_conversas_mostra_o_nome_do_perfil(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert "~Maria Souza" in resp.text
    assert "Não cadastrado" in resp.text


def test_conversa_de_pessoa_cadastrada_nao_mostra_salvar_contato(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '+5511977776666' WHERE id = 2")
    db_conn_com_dados.commit()
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza", pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "Salvar contato" not in resp.text
    assert "~Maria Souza" not in resp.text


def test_formulario_salvar_contato_vem_com_o_nome_do_perfil(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    resp = client_autenticado.post("/mensageria/chat/salvar-contato/abrir", data={"numero": "+5511977776666"})
    assert resp.status_code == 200
    assert 'id="form-salvar-contato"' in resp.text
    assert 'value="Maria Souza"' in resp.text
    assert 'name="numero" value="+5511977776666"' in resp.text


def test_salvar_contato_cria_a_pessoa_e_devolve_a_conversa_dela(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    resp = client_autenticado.post(
        "/mensageria/chat/salvar-contato", data={"numero": "+5511977776666", "nome": "Maria Souza"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#chat-painel"
    assert "MARIA SOUZA" in resp.text
    assert "Salvar contato" not in resp.text
    assert _pessoas_com_telefone(db_conn_com_dados, "+5511977776666") == 1


def test_salvar_contato_sem_nome_mostra_o_erro_no_modal(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    resp = client_autenticado.post("/mensageria/chat/salvar-contato", data={"numero": "+5511977776666", "nome": ""})
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert "Informe o nome do contato" in resp.text
    assert _pessoas_com_telefone(db_conn_com_dados, "+5511977776666") == 0


def test_profissional_nao_salva_contato(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666", "Maria Souza")
    _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "prof-318@teste.com")
    resp = client_autenticado.post(
        "/mensageria/chat/salvar-contato", data={"numero": "+5511977776666", "nome": "Maria Souza"}
    )
    assert resp.status_code == 403
    assert _pessoas_com_telefone(db_conn_com_dados, "+5511977776666") == 0


# Item 1.3 do painel Aprendizado Coevolutivo: o modal volta com o nome e o número enviados.
def test_salvar_contato_com_erro_devolve_o_nome_digitado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/mensageria/chat/salvar-contato", data={"numero": "123", "nome": "Maria Souza"})

    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert 'value="Maria Souza"' in resp.text
    assert 'name="numero" value="123"' in resp.text
