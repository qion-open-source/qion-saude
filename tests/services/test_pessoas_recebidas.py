from app.services import pessoas as svc

_DADOS = {"nome_completo": "Ana Beatriz", "data_nascimento": "1990-05-10", "sexo": "F"}


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.commit()


def _recebida(conn, wamid, de_numero):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero),
    )
    conn.commit()


def _pessoa_do_paciente(conn, paciente_id):
    return conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]


def _pessoa_da_recebida(conn, wamid):
    return conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()[0]


def test_cadastrar_paciente_com_telefone_liga_as_mensagens_ja_recebidas(db_conn):
    _seed(db_conn)
    _recebida(db_conn, "w1", "+5511988887777")
    paciente_id = svc.criar_paciente_completo({**_DADOS, "telefone": "11988887777"}, None, db_conn)
    assert _pessoa_da_recebida(db_conn, "w1") == _pessoa_do_paciente(db_conn, paciente_id)


def test_incluir_telefone_no_paciente_liga_as_mensagens_ja_recebidas(db_conn):
    _seed(db_conn)
    paciente_id = svc.criar_paciente_completo(dict(_DADOS), None, db_conn)
    _recebida(db_conn, "w1", "+5511988887777")
    svc.atualizar_dados_paciente(paciente_id, {**_DADOS, "telefone": "11988887777"}, None, db_conn)
    assert _pessoa_da_recebida(db_conn, "w1") == _pessoa_do_paciente(db_conn, paciente_id)


def test_cadastrar_pessoa_com_telefone_liga_as_mensagens_ja_recebidas(db_conn):
    _seed(db_conn)
    _recebida(db_conn, "w1", "+5511988887777")
    pessoa_id = svc.criar_pessoa_standalone({**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _pessoa_da_recebida(db_conn, "w1") == pessoa_id


def test_incluir_telefone_na_pessoa_liga_as_mensagens_ja_recebidas(db_conn):
    _seed(db_conn)
    pessoa_id = svc.criar_pessoa_standalone(dict(_DADOS), db_conn)
    _recebida(db_conn, "w1", "+5511988887777")
    svc.atualizar_pessoa_standalone(pessoa_id, {**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _pessoa_da_recebida(db_conn, "w1") == pessoa_id


def _enviada(conn, numero):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, status) VALUES (1, 'Oi', ?, 'enviado')",
        (numero,),
    )
    conn.commit()
    return cur.lastrowid


def _pessoa_da_enviada(conn, msg_id):
    return conn.execute("SELECT pessoa_id FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()[0]


def test_cadastrar_paciente_com_telefone_liga_a_resposta_ja_enviada(db_conn):
    _seed(db_conn)
    msg_id = _enviada(db_conn, "+551188887777")
    paciente_id = svc.criar_paciente_completo({**_DADOS, "telefone": "11988887777"}, None, db_conn)
    assert _pessoa_da_enviada(db_conn, msg_id) == _pessoa_do_paciente(db_conn, paciente_id)


def test_cadastrar_pessoa_com_telefone_liga_a_resposta_ja_enviada(db_conn):
    _seed(db_conn)
    msg_id = _enviada(db_conn, "+551188887777")
    pessoa_id = svc.criar_pessoa_standalone({**_DADOS, "telefone": "11988887777"}, db_conn)
    assert _pessoa_da_enviada(db_conn, msg_id) == pessoa_id
