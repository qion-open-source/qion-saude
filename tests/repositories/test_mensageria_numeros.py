from app.repositories import mensageria as repo


def _recebida(conn, wamid, de_numero, pessoa_id=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    conn.commit()


def _pessoa(conn, telefone):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana', ?)", (telefone,))
    conn.commit()
    return cur.lastrowid


def test_janela_aberta_com_celular_sem_o_nono_digito(db_conn):
    _recebida(db_conn, "w1", "+551188887777")
    assert repo.existe_mensagem_recebida_na_janela("+5511988887777", db_conn) is True


def test_historico_inclui_recebida_de_celular_sem_o_nono_digito(db_conn):
    _recebida(db_conn, "w1", "+551188887777")
    historico = repo.buscar_historico_conversa(None, "+5511988887777", db_conn)
    assert [h["direcao"] for h in historico] == ["entrada"]


def test_vincular_recebidas_sem_pessoa_liga_as_do_mesmo_numero(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    outra = _pessoa(db_conn, "+5511900001111")
    _recebida(db_conn, "w1", "+5511988887777")
    _recebida(db_conn, "w2", "+551188887777")
    _recebida(db_conn, "w3", "+5511977776666")
    _recebida(db_conn, "w4", "+5511988887777", pessoa_id=outra)
    assert repo.vincular_recebidas_sem_pessoa(pid, "+5511988887777", db_conn) == 2
    linhas = db_conn.execute("SELECT wamid, pessoa_id FROM wapp_mensagens_recebidas ORDER BY wamid").fetchall()
    assert [tuple(r) for r in linhas] == [("w1", pid), ("w2", pid), ("w3", None), ("w4", outra)]


def _usuario(conn):
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('CLINICO')").lastrowid
    cur = conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'c@c.com', 'h')", (pessoa,))
    conn.commit()
    return cur.lastrowid


def _enviada(conn, usuario_id, corpo, numero, status="enviado", pessoa_id=None):
    conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, numero_destino, status) VALUES (?, ?, ?, ?, ?)",
        (usuario_id, pessoa_id, corpo, numero, status),
    )
    conn.commit()


def test_vincular_conversa_sem_pessoa_liga_enviadas_e_recebidas_do_mesmo_numero(db_conn):
    uid = _usuario(db_conn)
    pid = _pessoa(db_conn, "+5511988887777")
    outra = _pessoa(db_conn, "+5511900001111")
    _recebida(db_conn, "w1", "+551188887777")
    _enviada(db_conn, uid, "m1", "+551188887777")
    _enviada(db_conn, uid, "m2", "+5511988887777", status="falhou")
    _enviada(db_conn, uid, "m3", "+5511977776666")
    _enviada(db_conn, uid, "m4", "+5511988887777", pessoa_id=outra)
    assert repo.vincular_conversa_sem_pessoa(pid, "+5511988887777", db_conn) == 3
    linhas = db_conn.execute("SELECT corpo, pessoa_id FROM mensagem_fila ORDER BY corpo").fetchall()
    assert [tuple(r) for r in linhas] == [("m1", pid), ("m2", pid), ("m3", None), ("m4", outra)]


def test_vincular_conversa_sem_pessoa_nao_liga_enviada_ainda_na_fila(db_conn):
    uid = _usuario(db_conn)
    pid = _pessoa(db_conn, "+5511988887777")
    _enviada(db_conn, uid, "m1", "+5511988887777", status="pendente")
    _enviada(db_conn, uid, "m2", "+5511988887777", status="processando")
    assert repo.vincular_conversa_sem_pessoa(pid, "+5511988887777", db_conn) == 0
    linhas = db_conn.execute("SELECT corpo, pessoa_id FROM mensagem_fila ORDER BY corpo").fetchall()
    assert [tuple(r) for r in linhas] == [("m1", None), ("m2", None)]


def test_lista_tem_uma_conversa_so_depois_de_vincular(db_conn):
    uid = _usuario(db_conn)
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+551188887777")
    _enviada(db_conn, uid, "m1", "+551188887777")
    repo.vincular_conversa_sem_pessoa(pid, "+5511988887777", db_conn)
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert [c["chave"] for c in conversas] == [f"p:{pid}"]


def test_historico_da_pessoa_traz_a_enviada_antes_do_cadastro(db_conn):
    uid = _usuario(db_conn)
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+551188887777")
    _enviada(db_conn, uid, "m1", "+551188887777")
    repo.vincular_conversa_sem_pessoa(pid, "+5511988887777", db_conn)
    historico = repo.buscar_historico_conversa(pid, "+5511988887777", db_conn)
    assert sorted(h["direcao"] for h in historico) == ["entrada", "saida"]
