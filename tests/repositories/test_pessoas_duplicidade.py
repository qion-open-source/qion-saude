from app.repositories import pessoas as repo


def _pessoa(conn, nome, cpf=None, email=None, telefone=None, nascimento=None, ativo=1) -> int:
    cur = conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone, data_nascimento, ativo) VALUES (?, ?, ?, ?, ?, ?)",
        (nome, cpf, email, telefone, nascimento, ativo),
    )
    conn.commit()
    return cur.lastrowid


def _ids(linhas) -> list[int]:
    return sorted(linha["id"] for linha in linhas)


def test_candidatas_por_cpf(db_conn):
    alvo = _pessoa(db_conn, "ANA LIMA", cpf="52998224725")
    _pessoa(db_conn, "BRUNO REIS", cpf="11144477735")

    linhas = repo.listar_candidatas_duplicidade("52998224725", None, None, [], None, db_conn)

    assert _ids(linhas) == [alvo]


def test_candidatas_por_email_sem_diferenca_de_caixa(db_conn):
    alvo = _pessoa(db_conn, "ANA LIMA", email="Ana@Teste.com")
    _pessoa(db_conn, "BRUNO REIS", email="bruno@teste.com")

    linhas = repo.listar_candidatas_duplicidade(None, "ana@teste.com", None, [], None, db_conn)

    assert _ids(linhas) == [alvo]


def test_candidatas_por_primeiro_nome(db_conn):
    alvo = _pessoa(db_conn, "JOSÉ DA SILVA")
    _pessoa(db_conn, "MARIA JOSÉ")

    linhas = repo.listar_candidatas_duplicidade(None, None, "jose", [], None, db_conn)

    assert _ids(linhas) == [alvo]


def test_candidatas_por_telefone_em_outra_variante(db_conn):
    alvo = _pessoa(db_conn, "ANA LIMA", telefone="+553184294661")
    _pessoa(db_conn, "BRUNO REIS", telefone="+5511999998888")

    linhas = repo.listar_candidatas_duplicidade(None, None, None, ["+5531984294661", "+553184294661"], None, db_conn)

    assert _ids(linhas) == [alvo]


def test_candidatas_ignora_a_propria_pessoa_e_inativas(db_conn):
    propria = _pessoa(db_conn, "ANA LIMA")
    _pessoa(db_conn, "ANA SOUZA", ativo=0)
    outra = _pessoa(db_conn, "ANA REIS")

    linhas = repo.listar_candidatas_duplicidade(None, None, "ana", [], propria, db_conn)

    assert _ids(linhas) == [outra]


def test_candidatas_traz_papeis_paciente_usuario_responsavel(db_conn):
    pessoa_id = _pessoa(db_conn, "ANA LIMA")
    filho_id = _pessoa(db_conn, "BRUNO LIMA")
    paciente_id = db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,)).lastrowid
    filho_paciente_id = db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (filho_id,)).lastrowid
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'a@t.com', 'x', 'colaborador')",
        (pessoa_id,),
    )
    db_conn.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade) VALUES (?, ?, 'mae')",
        (filho_paciente_id, pessoa_id),
    )
    db_conn.commit()

    linhas = repo.listar_candidatas_duplicidade(None, None, "ana", [], None, db_conn)

    assert len(linhas) == 1
    assert linhas[0]["paciente_id"] == paciente_id
    assert linhas[0]["usuario_papel"] == "colaborador"
    assert linhas[0]["responsavel"] == 1


# Item 19.173: desde o item 19.168 o vínculo desfeito fica na tabela, inativo; quem foi desvinculado não é responsável.
def test_candidatas_nao_marca_responsavel_com_o_vinculo_desfeito(db_conn):
    pessoa_id = _pessoa(db_conn, "ANA LIMA")
    filho_id = _pessoa(db_conn, "BRUNO LIMA")
    filho_paciente_id = db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (filho_id,)).lastrowid
    db_conn.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade, ativo) VALUES (?, ?, 'mae', 0)",
        (filho_paciente_id, pessoa_id),
    )
    db_conn.commit()

    linhas = repo.listar_candidatas_duplicidade(None, None, "ana", [], None, db_conn)

    assert len(linhas) == 1
    assert linhas[0]["responsavel"] == 0


def test_candidatas_sem_criterio_devolve_vazio(db_conn):
    _pessoa(db_conn, "ANA LIMA")

    assert repo.listar_candidatas_duplicidade(None, None, None, [], None, db_conn) == []
