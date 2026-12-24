import pytest


def _pessoa(conn, nome, cpf=None, email=None, telefone=None, nascimento=None) -> int:
    cur = conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone, data_nascimento) VALUES (?, ?, ?, ?, ?)",
        (nome, cpf, email, telefone, nascimento),
    )
    conn.commit()
    return cur.lastrowid


def test_mesmo_cpf_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    alvo = _pessoa(db_conn, "ANA LIMA", cpf="52998224725")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Outra", "cpf": "529.982.247-25"}, db_conn)

    assert [(a["id"], a["motivos"], a["forte"]) for a in achadas] == [(alvo, ["cpf"], True)]


def test_mesmo_email_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    alvo = _pessoa(db_conn, "ANA LIMA", email="ana@teste.com")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Outra", "email": "  ANA@Teste.com "}, db_conn)

    assert [(a["id"], a["motivos"], a["forte"]) for a in achadas] == [(alvo, ["email"], True)]


def test_nome_com_acento_e_espacos_e_mesma_nascimento_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    alvo = _pessoa(db_conn, "JOSÉ  DA SILVA", nascimento="1980-01-02")

    achadas = svc.procurar_possiveis_duplicadas(
        {"nome_completo": "  jose da   silva ", "data_nascimento": "1980-01-02"}, db_conn
    )

    assert [(a["id"], a["motivos"], a["forte"]) for a in achadas] == [(alvo, ["nome_nascimento"], True)]


def test_nome_igual_sem_nascimento_de_um_lado_e_medio(db_conn):
    import app.services.pessoas_duplicidade as svc

    sem_data = _pessoa(db_conn, "ANA LIMA")
    com_data = _pessoa(db_conn, "BIA REIS", nascimento="1990-05-05")

    do_cadastro_sem = svc.procurar_possiveis_duplicadas(
        {"nome_completo": "Ana Lima", "data_nascimento": "1990-05-05"}, db_conn
    )
    do_formulario_sem = svc.procurar_possiveis_duplicadas({"nome_completo": "Bia Reis"}, db_conn)

    assert [(a["id"], a["motivos"], a["forte"]) for a in do_cadastro_sem] == [(sem_data, ["nome"], False)]
    assert [(a["id"], a["motivos"], a["forte"]) for a in do_formulario_sem] == [(com_data, ["nome"], False)]


def test_nome_igual_com_nascimentos_diferentes_nao_e_candidato(db_conn):
    import app.services.pessoas_duplicidade as svc

    _pessoa(db_conn, "ANA LIMA", nascimento="1990-05-05")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Ana Lima", "data_nascimento": "2001-01-01"}, db_conn)

    assert achadas == []


def test_telefone_e_primeiro_nome_e_medio(db_conn):
    import app.services.pessoas_duplicidade as svc

    alvo = _pessoa(db_conn, "ANA LIMA", telefone="+5511999998888")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Ana Souza", "telefone": "(11) 99999-8888"}, db_conn)

    assert [(a["id"], a["motivos"], a["forte"]) for a in achadas] == [(alvo, ["telefone_nome"], False)]


def test_telefone_sem_nome_e_medio(db_conn):
    import app.services.pessoas_duplicidade as svc

    alvo = _pessoa(db_conn, "ANA LIMA", telefone="+5511999998888")

    achadas = svc.procurar_possiveis_duplicadas({"telefone": "(11) 99999-8888"}, db_conn)

    assert [(a["id"], a["motivos"], a["forte"]) for a in achadas] == [(alvo, ["telefone"], False)]


def test_telefone_igual_com_outro_primeiro_nome_nao_e_candidato(db_conn):
    import app.services.pessoas_duplicidade as svc

    _pessoa(db_conn, "ANA LIMA", telefone="+5511999998888")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Bruno Lima", "telefone": "(11) 99999-8888"}, db_conn)

    assert achadas == []


def test_cpf_incompleto_e_ignorado(db_conn):
    import app.services.pessoas_duplicidade as svc

    _pessoa(db_conn, "ANA LIMA", cpf="5299822472")

    assert svc.procurar_possiveis_duplicadas({"cpf": "529.982.247-2"}, db_conn) == []


def test_fortes_vem_primeiro_e_limite_de_10(db_conn):
    import app.services.pessoas_duplicidade as svc

    for _ in range(11):
        _pessoa(db_conn, "ANA LIMA")
    forte = _pessoa(db_conn, "ZULEIDE REIS", email="ana@teste.com")

    achadas = svc.procurar_possiveis_duplicadas({"nome_completo": "Ana Lima", "email": "ana@teste.com"}, db_conn)

    assert len(achadas) == 10
    assert achadas[0]["id"] == forte
    assert [a["forte"] for a in achadas[1:]] == [False] * 9


def test_resultado_nao_expoe_cpf_email_telefone(db_conn):
    import app.services.pessoas_duplicidade as svc

    _pessoa(db_conn, "ANA LIMA", cpf="52998224725", email="ana@teste.com", telefone="+5511999998888")

    achadas = svc.procurar_possiveis_duplicadas({"cpf": "52998224725"}, db_conn)

    assert set(achadas[0]) == {
        "id",
        "nome_completo",
        "data_nascimento",
        "paciente_id",
        "usuario_papel",
        "responsavel",
        "motivos",
        "forte",
    }


# ── texto da busca x pessoa escolhida (item 3.7) ─────────────────────────────


def test_busca_com_nome_e_cpf_formatado_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("João Silva  —  123.456.789-00", "João Silva") is True


def test_busca_sem_acento_com_espacos_repetidos_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("joao   silva", "João Silva") is True


def test_busca_com_travessao_sem_cpf_ou_caixa_alta_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("João Silva — ", "João Silva") is True
    assert svc.busca_confere_com_pessoa("JOÃO SILVA", "João Silva") is True


def test_busca_vazia_ou_so_espacos_nao_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("", "João Silva") is False
    assert svc.busca_confere_com_pessoa("   ", "João Silva") is False


def test_busca_com_outro_nome_nao_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("Maria Souza", "João Silva") is False


def test_busca_com_parte_do_nome_nao_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("João", "João Silva") is False


def test_pessoa_sem_nome_nao_confere():
    import app.services.pessoas_duplicidade as svc

    assert svc.busca_confere_com_pessoa("João Silva", "") is False


def test_exigir_busca_sem_texto_sem_id_ou_pessoa_inexistente_nao_recusa(db_conn):
    import app.services.pessoas_duplicidade as svc

    ana = _pessoa(db_conn, "ANA LIMA")

    assert svc.exigir_busca_confere(None, ana, db_conn) is None
    assert svc.exigir_busca_confere("Bia Reis", None, db_conn) is None
    assert svc.exigir_busca_confere("Bia Reis", ana + 999, db_conn) is None


def test_exigir_busca_aceita_texto_que_comeca_pelo_nome(db_conn):
    import app.services.pessoas_duplicidade as svc

    jose = _pessoa(db_conn, "JOSÉ  DA SILVA", cpf="52998224725")

    assert svc.exigir_busca_confere("jose da silva  —  529.982.247-25", jose, db_conn) is None


@pytest.mark.parametrize("texto", ["Bia Reis", ""])
def test_exigir_busca_recusa_texto_de_outra_pessoa_ou_vazio(db_conn, texto):
    import app.services.pessoas_duplicidade as svc

    ana = _pessoa(db_conn, "ANA LIMA")

    with pytest.raises(ValueError) as erro:
        svc.exigir_busca_confere(texto, ana, db_conn)

    assert str(erro.value) == svc.MSG_BUSCA_NAO_CONFERE


# ── lista de possíveis duplicidades (item 3.6) ───────────────────────────────


def _pares(pares, *ids) -> list[tuple]:
    return [
        (p["a"]["id"], p["b"]["id"], p["motivos"], p["forte"])
        for p in pares
        if p["a"]["id"] in ids and p["b"]["id"] in ids
    ]


def _mesclado(conn, pessoa_id, destino_id) -> None:
    conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (destino_id, pessoa_id))
    conn.commit()


def test_lista_par_com_mesmo_email_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", email="  ANA@Teste.com ")
    b = _pessoa(db_conn, "BIA REIS", email="ana@teste.com")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == [(a, b, ["email"], True)]


def test_lista_par_com_mesmo_nome_e_nascimento_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "JOSÉ  DA SILVA", nascimento="1980-01-02")
    b = _pessoa(db_conn, "  jose da   silva ", nascimento="1980-01-02")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == [(a, b, ["nome_nascimento"], True)]


def test_lista_par_com_mesmo_nome_sem_nascimento_de_um_lado_e_medio(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA")
    b = _pessoa(db_conn, "Ana Lima", nascimento="1990-05-05")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == [(a, b, ["nome"], False)]


def test_lista_ignora_mesmo_nome_com_nascimentos_diferentes(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", nascimento="1990-05-05")
    b = _pessoa(db_conn, "ANA LIMA", nascimento="2001-01-01")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == []


def test_lista_telefone_em_formatos_diferentes_exige_o_mesmo_primeiro_nome(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", telefone="+5511999998888")
    b = _pessoa(db_conn, "ANA SOUZA", telefone="551199998888")
    outro = _pessoa(db_conn, "BRUNO LIMA", telefone="+5511999998888")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b, outro) == [(a, b, ["telefone_nome"], False)]


def test_lista_email_fora_do_padrao_no_cadastro_de_id_maior_e_forte(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", email="ana@teste.com")
    b = _pessoa(db_conn, "BIA REIS", email="  ANA@Teste.com ")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == [(a, b, ["email"], True)]


def test_lista_telefone_fora_do_padrao_no_cadastro_de_id_maior(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", telefone="+5511999998888")
    b = _pessoa(db_conn, "ANA SOUZA", telefone="(11) 99999-8888")

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == [(a, b, ["telefone_nome"], False)]


def test_lista_ignora_par_com_cpfs_diferentes(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA", cpf="52998224725", nascimento="1990-05-05")
    b = _pessoa(db_conn, "ANA LIMA", cpf="11144477735", nascimento="1990-05-05")
    sem_cpf = _pessoa(db_conn, "ANA LIMA", nascimento="1990-05-05")

    pares = _pares(svc.listar_pares_suspeitos(db_conn), a, b, sem_cpf)

    assert [(x, y) for x, y, *_ in pares] == [(a, sem_cpf), (b, sem_cpf)]


def test_lista_ignora_cadastro_mesclado(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA")
    b = _pessoa(db_conn, "ANA LIMA")
    _mesclado(db_conn, b, a)

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == []


def test_lista_ordena_fortes_primeiro_e_resumo_nao_leva_contato(db_conn):
    import app.services.pessoas_duplicidade as svc

    medio_a = _pessoa(db_conn, "ABEL REIS", cpf="52998224725", telefone="+5511911110000")
    medio_b = _pessoa(db_conn, "ABEL REIS")
    forte_a = _pessoa(db_conn, "ZELIA REIS", email="z@teste.com")
    forte_b = _pessoa(db_conn, "ZELIA R", email="z@teste.com")

    ids = (medio_a, medio_b, forte_a, forte_b)
    pares = [p for p in svc.listar_pares_suspeitos(db_conn) if p["a"]["id"] in ids]

    assert [(p["a"]["id"], p["b"]["id"]) for p in pares] == [(forte_a, forte_b), (medio_a, medio_b)]
    for par in pares:
        for lado in ("a", "b"):
            assert set(par[lado]) == {"id", "nome_completo", "data_nascimento", "paciente_id", "usuario_papel"}


def test_lista_busca_sem_acento_pelo_nome_de_qualquer_lado(db_conn):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "JOÃO PIRES", email="j@teste.com")
    b = _pessoa(db_conn, "JÔNATAS PIRES", email="j@teste.com")

    for termo in ("joao", "jonatas"):
        assert [(x, y) for x, y, *_ in _pares(svc.listar_pares_suspeitos(db_conn, termo), a, b)] == [(a, b)]
    assert svc.listar_pares_suspeitos(db_conn, "carlos") == []


def test_marcar_tira_o_par_da_lista_e_desfazer_devolve(db_conn):
    import app.services.pessoas_duplicidade as svc
    from tests.conftest import criar_usuario_com_papel

    autor = criar_usuario_com_papel(db_conn, "administrador", "adm@teste.com")
    a = _pessoa(db_conn, "ANA LIMA", cpf="52998224725", email="ana@teste.com")
    b = _pessoa(db_conn, "ANA LIMA")

    svc.marcar_nao_duplicidade(b, a, autor, db_conn)
    svc.marcar_nao_duplicidade(a, b, autor, db_conn)

    assert _pares(svc.listar_pares_suspeitos(db_conn), a, b) == []
    linhas = db_conn.execute("SELECT * FROM pessoas_nao_duplicadas").fetchall()
    assert [(r["pessoa_a_id"], r["pessoa_b_id"], r["usuario_id"]) for r in linhas] == [(a, b, autor)]
    [marcado] = svc.listar_nao_duplicidades(db_conn)
    assert (marcado["id"], marcado["a"]["id"], marcado["b"]["id"]) == (linhas[0]["id"], a, b)
    assert marcado["criado_em"]
    assert set(marcado["a"]) == {"id", "nome_completo", "data_nascimento", "paciente_id", "usuario_papel"}
    assert len(svc.listar_nao_duplicidades(db_conn, "ana")) == 1
    assert svc.listar_nao_duplicidades(db_conn, "carlos") == []
    assert not db_conn.in_transaction

    svc.desfazer_nao_duplicidade(marcado["id"], autor, db_conn)

    assert [(x, y) for x, y, *_ in _pares(svc.listar_pares_suspeitos(db_conn), a, b)] == [(a, b)]
    assert svc.listar_nao_duplicidades(db_conn) == []
    acoes = db_conn.execute(
        "SELECT acao FROM log_auditoria WHERE entidade = 'pessoas_nao_duplicadas' ORDER BY id"
    ).fetchall()
    assert [r["acao"] for r in acoes] == ["CREATE", "DELETE"]
    assert not db_conn.in_transaction


def test_marcas_mais_recentes_vem_primeiro(db_conn):
    import app.services.pessoas_duplicidade as svc

    a, b, c = (_pessoa(db_conn, "ANA LIMA") for _ in range(3))

    svc.marcar_nao_duplicidade(a, b, None, db_conn)
    svc.marcar_nao_duplicidade(a, c, None, db_conn)

    assert [m["b"]["id"] for m in svc.listar_nao_duplicidades(db_conn)] == [c, b]


@pytest.mark.parametrize("caso", ["mesmo", "inexistente", "mesclado"])
def test_marcar_recusa_sem_gravar(db_conn, caso):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "ANA LIMA")
    b = _pessoa(db_conn, "ANA LIMA")
    _mesclado(db_conn, b, a)
    outro = {"mesmo": a, "inexistente": 9999, "mesclado": b}[caso]
    marcar = svc.marcar_nao_duplicidade

    with pytest.raises(ValueError):
        marcar(a, outro, None, db_conn)

    assert db_conn.execute("SELECT COUNT(*) FROM pessoas_nao_duplicadas").fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM log_auditoria").fetchone()[0] == 0
    assert not db_conn.in_transaction


def test_desfazer_marca_inexistente_recusa(db_conn):
    import app.services.pessoas_duplicidade as svc

    desfazer = svc.desfazer_nao_duplicidade

    with pytest.raises(ValueError):
        desfazer(9999, None, db_conn)

    assert not db_conn.in_transaction


@pytest.mark.parametrize("texto", [None, "ANA LIMA"])
def test_exigir_busca_recusa_cadastro_mesclado(db_conn, texto):
    import app.services.pessoas_duplicidade as svc

    a = _pessoa(db_conn, "OUTRA")
    b = _pessoa(db_conn, "ANA LIMA")
    _mesclado(db_conn, b, a)

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.exigir_busca_confere(texto, b, db_conn)
