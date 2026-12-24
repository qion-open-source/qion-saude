# Item 3.14 do painel WhatsApp: o widget de consentimento entra dentro de form#form-msg e não pode ter form próprio.


def _pessoa_com_telefone(db, nome="Paciente Teste", telefone="+5511999990000"):
    db.execute("UPDATE pessoas SET nome_completo = ?, telefone = ? WHERE id = 2", (nome, telefone))
    db.commit()


def _conceder(db, numero="+5511999990000"):
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, ?, 1, 'manual')",
        (numero,),
    )
    db.commit()


def test_widget_inline_com_consentimento_nao_tem_form(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _conceder(db_conn_com_dados)
    resp = client_autenticado.get("/pessoas/2/optin-widget?inline=true")
    assert resp.status_code == 200
    assert "Revogar" in resp.text
    assert "<form" not in resp.text


def test_widget_do_modal_sem_consentimento_nao_tem_form(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    resp = client_autenticado.get("/pessoas/2/optin-widget")
    assert resp.status_code == 200
    assert "Conceder" in resp.text
    assert "<form" not in resp.text


def test_revogar_tem_post_proprio_so_com_os_campos_do_widget(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _conceder(db_conn_com_dados)
    resp = client_autenticado.get("/pessoas/2/optin-widget?inline=true")
    assert 'hx-post="/pessoas/2/optout"' in resp.text
    assert 'hx-params="numero,nome,inline"' in resp.text
    assert '"inline": "1"' in resp.text


def test_nome_com_apostrofo_nao_quebra_o_hx_vals(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados, nome="Ana D'Avila")
    resp = client_autenticado.get("/pessoas/2/optin-widget?inline=true")
    assert '"nome": "Ana D\\u0027Avila"' in resp.text


def test_modal_nova_mensagem_aberto_pela_conversa_tem_um_form_so(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _conceder(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/nova-mensagem/abrir", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "Consentimento do WhatsApp" in resp.text
    assert resp.text.count("<form") == 1


def test_resposta_do_revogar_volta_sem_form(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _conceder(db_conn_com_dados)
    resp = client_autenticado.post(
        "/pessoas/2/optout", data={"numero": "+5511999990000", "nome": "Paciente Teste", "inline": "1"}
    )
    assert resp.status_code == 200
    assert "Conceder" in resp.text
    assert "<form" not in resp.text


def test_revogar_grava_a_revogacao(client_autenticado, db_conn_com_dados):
    _pessoa_com_telefone(db_conn_com_dados)
    _conceder(db_conn_com_dados)
    client_autenticado.post(
        "/pessoas/2/optout", data={"numero": "+5511999990000", "nome": "Paciente Teste", "inline": "1"}
    )
    resp = client_autenticado.get("/pessoas/2/optin-widget?inline=true")
    assert "Revogado" in resp.text
