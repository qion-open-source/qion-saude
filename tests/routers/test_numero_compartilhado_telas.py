from datetime import date, timedelta

_AVISO = "Este número também está em:"
_NUMERO = "+5511977776666"


def _pessoa(db, nome, telefone):
    cur = db.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)", (nome, telefone))
    db.commit()
    return cur.lastrowid


def _telefone_do_paciente(db, telefone):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (telefone,))
    db.commit()


def _responsavel(db, pessoa_id):
    db.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade, principal) "
        "VALUES (1, ?, 'mae', 1)",
        (pessoa_id,),
    )
    db.commit()


def _agendamento(db):
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, 'atendimento', '2026-12-21T09:00:00', '2026-12-21T09:30:00', 'agendado')"
    )
    db.commit()
    return db.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()[0]


def _virar_profissional(db):
    db.execute("UPDATE usuarios SET papel = 'profissional' WHERE id = 1")
    db.commit()


def test_lista_de_pessoas_avisa_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    resp = client_autenticado.get("/pessoas/buscar")
    assert resp.status_code == 200
    assert _AVISO in resp.text
    assert f'<a href="/pessoas/{filho}">PEDRO TESTE</a>' in resp.text
    assert '<a href="/pessoas/2">Paciente Teste</a>' in resp.text


def test_lista_de_pacientes_avisa_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    resp = client_autenticado.get("/pacientes/")
    assert resp.status_code == 200
    assert _AVISO in resp.text
    assert f'<a href="/pessoas/{filho}">PEDRO TESTE</a>' in resp.text


def test_listas_sem_numero_compartilhado_nao_avisam(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    _pessoa(db_conn_com_dados, "PEDRO TESTE", "+5511900001111")
    assert _AVISO not in client_autenticado.get("/pessoas/").text
    assert _AVISO not in client_autenticado.get("/pacientes/buscar").text


def test_responsaveis_avisam_o_numero_compartilhado_com_outra_pessoa(client_autenticado, db_conn_com_dados):
    mae = _pessoa(db_conn_com_dados, "ANA TESTE", _NUMERO)
    tia = _pessoa(db_conn_com_dados, "BIA TESTE", _NUMERO)
    _responsavel(db_conn_com_dados, mae)
    resp = client_autenticado.get("/pacientes/1/responsaveis")
    assert resp.status_code == 200
    assert _AVISO in resp.text
    assert f'<a href="/pessoas/{tia}">BIA TESTE</a>' in resp.text


def test_responsaveis_nao_avisam_o_numero_do_proprio_paciente(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    _responsavel(db_conn_com_dados, _pessoa(db_conn_com_dados, "ANA TESTE", _NUMERO))
    resp = client_autenticado.get("/pacientes/1/responsaveis")
    assert resp.status_code == 200
    assert "ANA TESTE" in resp.text
    assert _AVISO not in resp.text


def test_perfil_clinico_avisa_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    resp = client_autenticado.get("/pacientes/1/perfil-clinico")
    assert resp.status_code == 200
    assert _AVISO in resp.text
    assert f'<a href="/pessoas/{filho}">PEDRO TESTE</a>' in resp.text


def test_detalhes_do_agendamento_avisam_o_numero_compartilhado(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    resp = client_autenticado.get(f"/atendimento/{_agendamento(db_conn_com_dados)}")
    assert resp.status_code == 200
    assert _AVISO in resp.text
    assert f'<a href="/pessoas/{filho}">PEDRO TESTE</a>' in resp.text


def test_profissional_nao_ve_o_aviso(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    _responsavel(db_conn_com_dados, _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO))
    _pessoa(db_conn_com_dados, "BIA TESTE", _NUMERO)
    agendamento_id = _agendamento(db_conn_com_dados)
    _virar_profissional(db_conn_com_dados)
    for url in ("/pacientes/1", "/pacientes/1/responsaveis", "/pacientes/1/perfil-clinico"):
        resp = client_autenticado.get(url)
        assert resp.status_code == 200, url
        assert _AVISO not in resp.text, url
    resp = client_autenticado.get(f"/atendimento/{agendamento_id}")
    assert resp.status_code == 200
    assert _AVISO not in resp.text


def test_listas_mostram_o_cpf_abaixo_do_nome_sem_coluna_propria(client_autenticado, db_conn_com_dados):
    _pessoa(db_conn_com_dados, "PEDRO TESTE", "+5511900001111")
    for url in ("/pessoas/buscar", "/pacientes/buscar"):
        html = client_autenticado.get(url).text
        assert "<th>CPF</th>" not in html, url
        assert '<small class="d-block text-muted text-sm">111.111.111-11</small>' in html, url
    assert '<small class="d-block text-muted text-sm">Sem CPF</small>' in client_autenticado.get("/pessoas/buscar").text


def test_listas_mostram_o_selo_que_abre_um_nome_por_linha(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    html = client_autenticado.get("/pacientes/buscar").text
    assert '<details class="numero-compartilhado">' in html
    assert '<summary class="badge badge-muted">+1 pessoa</summary>' in html
    tia = _pessoa(db_conn_com_dados, "BIA TESTE", _NUMERO)
    html = client_autenticado.get("/pacientes/buscar").text
    assert '<summary class="badge badge-muted">+2 pessoas</summary>' in html
    assert f'<li><a href="/pessoas/{filho}">PEDRO TESTE</a></li>' in html
    assert f'<li><a href="/pessoas/{tia}">BIA TESTE</a></li>' in html


def test_detalhes_mostram_a_lista_aberta_sem_selo(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    for url in ("/pessoas/2", "/pacientes/1", "/pacientes/1/perfil-clinico"):
        html = client_autenticado.get(url).text
        assert '<div class="numero-compartilhado">' in html, url
        assert f'<li><a href="/pessoas/{filho}">PEDRO TESTE</a></li>' in html, url
        assert "<summary" not in html, url


def _agendamento_daqui_a_uma_semana(db):
    dia = (date.today() + timedelta(days=7)).isoformat()
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, 'atendimento', ?, ?, 'agendado')",
        (f"{dia}T09:00:00", f"{dia}T09:30:00"),
    )
    db.commit()
    return db.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()[0]


def _consentimento(db, pessoa_id, numero):
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 1, 'manual')",
        (pessoa_id, numero),
    )
    db.commit()


def test_quadro_de_consentimento_do_atendimento_mostra_o_selo(client_autenticado, db_conn_com_dados):
    _telefone_do_paciente(db_conn_com_dados, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    html = client_autenticado.get(f"/atendimento/{_agendamento_daqui_a_uma_semana(db_conn_com_dados)}").text
    quadro = html.split('<div id="wapp-acoes">', 1)[1]
    assert "Conceder consentimento" in quadro
    assert '<summary class="badge badge-muted">+1 pessoa</summary>' in quadro
    assert f'<li><a href="/pessoas/{filho}">PEDRO TESTE</a></li>' in quadro


def test_lista_de_consentimentos_mostra_o_selo(client_autenticado, db_conn_com_dados):
    _consentimento(db_conn_com_dados, 2, _NUMERO)
    filho = _pessoa(db_conn_com_dados, "PEDRO TESTE", _NUMERO)
    for url in ("/mensageria/optin/", "/mensageria/optin/buscar"):
        html = client_autenticado.get(url).text
        assert '<summary class="badge badge-muted">+1 pessoa</summary>' in html, url
        assert f'<li><a href="/pessoas/{filho}">PEDRO TESTE</a></li>' in html, url
