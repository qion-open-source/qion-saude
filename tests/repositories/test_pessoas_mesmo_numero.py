from app.repositories import pessoas as repo


def _pessoa(conn, nome, telefone):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)", (nome, telefone))
    conn.commit()
    return cur.lastrowid


def _nomes(linhas):
    return [linha["nome_completo"] for linha in linhas]


def test_lista_as_outras_pessoas_com_o_mesmo_numero_em_qualquer_formato(db_conn):
    mae = _pessoa(db_conn, "ANA LIMA", "+5511988887777")
    _pessoa(db_conn, "PEDRO LIMA", "5511988887777")
    _pessoa(db_conn, "JOAO LIMA", "+551188887777")
    _pessoa(db_conn, "BRUNO DIAS", "+5511900001111")
    assert _nomes(repo.listar_outras_pessoas_com_numero("+5511988887777", mae, db_conn)) == ["PEDRO LIMA", "JOAO LIMA"]


def test_sem_pessoa_lista_todas_com_o_numero(db_conn):
    _pessoa(db_conn, "ANA LIMA", "+5511988887777")
    assert _nomes(repo.listar_outras_pessoas_com_numero("+5511988887777", None, db_conn)) == ["ANA LIMA"]


def test_sem_numero_devolve_lista_vazia(db_conn):
    _pessoa(db_conn, "ANA LIMA", None)
    assert repo.listar_outras_pessoas_com_numero("", None, db_conn) == []


def _mesclar(conn, sai, fica):
    conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, sai))
    conn.commit()


def test_busca_por_numero_devolve_o_cadastro_que_ficou(db_conn):
    sai = _pessoa(db_conn, "ANA SAI", "+5511988887777")
    fica = _pessoa(db_conn, "ANA FICA", "+5511988887777")
    _mesclar(db_conn, sai, fica)
    assert repo.buscar_id_por_numero("+5511988887777", db_conn) == fica


def test_busca_por_numero_ignora_numero_que_so_o_mesclado_tem(db_conn):
    sai = _pessoa(db_conn, "ANA SAI", "+5511988887777")
    fica = _pessoa(db_conn, "ANA FICA", None)
    _mesclar(db_conn, sai, fica)
    assert repo.buscar_id_por_numero("+5511988887777", db_conn) is None


def test_aviso_de_numero_nao_traz_o_mesclado(db_conn):
    sai = _pessoa(db_conn, "ANA SAI", "+5511988887777")
    fica = _pessoa(db_conn, "ANA FICA", "+5511988887777")
    _mesclar(db_conn, sai, fica)
    assert repo.listar_outras_pessoas_com_numero("+5511988887777", fica, db_conn) == []
    linhas = repo.anexar_outras_pessoas_com_numero([{"id": fica, "telefone": "+5511988887777"}], "id", db_conn)
    assert linhas[0]["outras_pessoas_numero"] == []
