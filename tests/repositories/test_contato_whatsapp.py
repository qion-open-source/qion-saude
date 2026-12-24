from app.repositories import mensageria as repo
from app.repositories import pessoas as repo_pessoas


def _recebida(conn, wamid, de_numero, perfil_nome=None, pessoa_id=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, perfil_nome) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', ?)",
        (wamid, de_numero, pessoa_id, perfil_nome),
    )
    conn.commit()


def _pessoa(conn, telefone):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('ANA', ?)", (telefone,))
    conn.commit()
    return cur.lastrowid


def test_perfil_nome_e_o_mais_recente_com_e_sem_o_nono_digito(db_conn):
    _recebida(db_conn, "w1", "+5511988887777", "Nome Antigo")
    _recebida(db_conn, "w2", "+551188887777", "Nome Novo")
    _recebida(db_conn, "w3", "+5511988887777")
    assert repo.buscar_perfil_nome("+5511988887777", db_conn) == "Nome Novo"


def test_perfil_nome_vazio_quando_a_meta_nao_mandou(db_conn):
    _recebida(db_conn, "w1", "+5511988887777")
    assert repo.buscar_perfil_nome("+5511988887777", db_conn) is None


def test_lista_de_conversas_traz_o_perfil_do_numero_nao_cadastrado(db_conn):
    _recebida(db_conn, "w1", "+5511988887777", "Maria Souza")
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert [dict(c).get("perfil_nome") for c in conversas] == ["Maria Souza"]


def test_lista_de_conversas_sem_perfil_para_pessoa_cadastrada(db_conn):
    pessoa_id = _pessoa(db_conn, "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", "Maria Souza", pessoa_id=pessoa_id)
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert [dict(c).get("perfil_nome") for c in conversas] == [None]


def test_busca_pessoa_pelo_numero_com_e_sem_o_nono_digito(db_conn):
    pessoa_id = _pessoa(db_conn, "+5511988887777")
    assert repo_pessoas.buscar_id_por_numero("+551188887777", db_conn) == pessoa_id
    assert repo_pessoas.buscar_id_por_numero("5511988887777", db_conn) == pessoa_id
    assert repo_pessoas.buscar_id_por_numero("+5511900001111", db_conn) is None
