from app.repositories import mensageria as repo


def _pessoa(conn, telefone):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana', ?)", (telefone,))
    conn.commit()
    return cur.lastrowid


def _recebida(conn, wamid, de_numero, pessoa_id=None, lida_em=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, lida_em) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', ?)",
        (wamid, de_numero, pessoa_id, lida_em),
    )
    conn.commit()


def _lidas(conn):
    rows = conn.execute("SELECT wamid, lida_em FROM wapp_mensagens_recebidas").fetchall()
    return {r["wamid"]: r["lida_em"] is not None for r in rows}


def test_listar_conversas_conta_as_nao_lidas_de_cada_conversa(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w2", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w3", "+5511988887777", pessoa_id=pid, lida_em="2026-10-20 10:00:00")
    _recebida(db_conn, "w4", "+5511977776666")
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert {c["chave"]: dict(c).get("nao_lidas") for c in conversas} == {f"p:{pid}": 2, "n:+5511977776666": 1}


def test_marcar_lidas_de_uma_pessoa(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    outra = _pessoa(db_conn, "+5511900001111")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w2", "+5511900001111", pessoa_id=outra)
    assert repo.marcar_recebidas_lidas(pid, "+5511988887777", db_conn) == 1
    assert _lidas(db_conn) == {"w1": True, "w2": False}


def test_marcar_lidas_de_numero_nao_cadastrado_nao_toca_nas_de_pessoa(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511977776666")
    _recebida(db_conn, "w2", "+5511977776666", pessoa_id=pid)
    assert repo.marcar_recebidas_lidas(None, "+5511977776666", db_conn) == 1
    assert _lidas(db_conn) == {"w1": True, "w2": False}


def _envelhecer(conn, wamid, dias):
    conn.execute(
        "UPDATE wapp_mensagens_recebidas SET criado_em = datetime('now', ?) WHERE wamid = ?",
        (f"-{dias} days", wamid),
    )
    conn.commit()


def test_wamid_da_ultima_nao_lida_de_uma_pessoa(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w2", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w3", "+5511988887777", pessoa_id=pid, lida_em="2026-10-20 10:00:00")
    _recebida(db_conn, "w4", "+5511977776666")
    assert repo.buscar_wamid_ultima_nao_lida(pid, "+5511988887777", db_conn) == "w2"


def test_wamid_da_ultima_nao_lida_de_numero_nao_cadastrado(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511977776666")
    _recebida(db_conn, "w2", "+5511977776666", pessoa_id=pid)
    assert repo.buscar_wamid_ultima_nao_lida(None, "+5511977776666", db_conn) == "w1"


def test_wamid_ignora_recebida_com_mais_de_30_dias(db_conn):
    _recebida(db_conn, "w1", "+5511977776666")
    _envelhecer(db_conn, "w1", 31)
    assert repo.buscar_wamid_ultima_nao_lida(None, "+5511977776666", db_conn) is None


def _aviso(conn, wamid, de_numero, pessoa_id=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'system', 'Aviso', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    conn.commit()


# Item 3.65: o aviso do WhatsApp (system) não vai à Meta como lido; a última mensagem da pessoa vai.
def test_wamid_da_ultima_nao_lida_ignora_aviso_do_whatsapp(db_conn):
    pid = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid)
    _aviso(db_conn, "w2", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w3", "+5511977776666")
    _aviso(db_conn, "w4", "+5511977776666")
    assert repo.buscar_wamid_ultima_nao_lida(pid, "+5511988887777", db_conn) == "w1"
    assert repo.buscar_wamid_ultima_nao_lida(None, "+5511977776666", db_conn) == "w3"


def test_wamid_sem_nao_lidas_e_none(db_conn):
    _recebida(db_conn, "w1", "+5511977776666", lida_em="2026-10-20 10:00:00")
    assert repo.buscar_wamid_ultima_nao_lida(None, "+5511977776666", db_conn) is None
