def _pessoa(db, nome, telefone):
    cur = db.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)", (nome, telefone))
    db.commit()
    return cur.lastrowid


def _telefone_do_paciente(db, telefone):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (telefone,))
    db.commit()


def test_conversa_mostra_as_outras_pessoas_com_o_mesmo_numero(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, "+5511977776666")
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", "+5511977776666")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "Este número também é de:" in resp.text
    assert f'hx-vals=\'{{"numero": "+5511977776666", "pessoa_id": {filho}}}\'' in resp.text
    assert "PEDRO TESTE" in resp.text


def test_conversa_sem_outra_pessoa_nao_mostra_o_aviso(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, "+5511977776666")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2, "numero": "+5511977776666"})
    assert resp.status_code == 200
    assert "Este número também é de:" not in resp.text


def test_detalhes_da_pessoa_avisam_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, "+5511977776666")
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", "+5511977776666")
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert "Este número também está em:" in resp.text
    assert f'href="/pessoas/{filho}"' in resp.text


def test_detalhes_do_paciente_avisam_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, "+5511977776666")
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", "+5511977776666")
    resp = client_autenticado.get("/pacientes/1")
    assert resp.status_code == 200
    assert "Este número também está em:" in resp.text
    assert f'href="/pessoas/{filho}"' in resp.text


def test_detalhes_sem_numero_compartilhado_nao_avisam(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, "+5511977776666")
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert "Este número também está em:" not in resp.text
