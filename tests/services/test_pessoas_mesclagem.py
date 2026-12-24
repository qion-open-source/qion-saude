import json

import pytest

from tests.conftest import criar_usuario_com_papel

_CPF_A = "52998224725"
_CPF_B = "11144477735"


def _pessoa(conn, nome, **campos) -> int:
    colunas = ["nome_completo", *campos]
    cur = conn.execute(
        f"INSERT INTO pessoas ({', '.join(colunas)}) VALUES ({', '.join('?' for _ in colunas)})",
        (nome, *campos.values()),
    )
    conn.commit()
    return cur.lastrowid


def _inserir(conn, tabela, **campos) -> int:
    cur = conn.execute(
        f"INSERT INTO {tabela} ({', '.join(campos)}) VALUES ({', '.join('?' for _ in campos)})",
        tuple(campos.values()),
    )
    conn.commit()
    return cur.lastrowid


def _usuario(conn, pessoa_id, email, papel="colaborador") -> int:
    return _inserir(conn, "usuarios", pessoa_id=pessoa_id, email=email, senha_hash="x", papel=papel)


def _paciente(conn, pessoa_id, **campos) -> int:
    return _inserir(conn, "pacientes", pessoa_id=pessoa_id, **campos)


def _agendamento(conn, paciente_id, usuario_id, dia="10") -> int:
    return _inserir(
        conn,
        "agendamentos",
        usuario_id=usuario_id,
        paciente_id=paciente_id,
        data_hora_inicio=f"2026-01-{dia} 09:00",
        data_hora_fim=f"2026-01-{dia} 10:00",
    )


def _vincular_pessoa(conn, pessoa_id, usuario_id) -> dict:
    categoria = conn.execute("SELECT id FROM categorias_financeiras LIMIT 1").fetchone()
    categoria_id = (
        categoria["id"] if categoria else _inserir(conn, "categorias_financeiras", nome="Teste", tipo="receita")
    )
    fila = _inserir(conn, "mensagem_fila", usuario_id=usuario_id, pessoa_id=pessoa_id, corpo="oi")
    return {
        "documentos": _inserir(
            conn,
            "documentos",
            usuario_id=usuario_id,
            pessoa_id=pessoa_id,
            titulo="Atestado",
            tipos_compativeis="[]",
            conteudo="<p>Texto emitido</p>",
            status="assinado",
            assinado=1,
            hash_assinatura="abc",
        ),
        "mensagem_fila": fila,
        "transacoes_financeiras": _inserir(
            conn,
            "transacoes_financeiras",
            tipo="receita",
            categoria_id=categoria_id,
            pessoa_id=pessoa_id,
            descricao="Consulta",
            valor=100,
            data_vencimento="2026-01-10",
        ),
        "wapp_optin": _inserir(
            conn, "wapp_optin", pessoa_id=pessoa_id, numero_telefone="+5511911110000", origem="manual"
        ),
        "wapp_mensagens_recebidas": _inserir(
            conn,
            "wapp_mensagens_recebidas",
            wamid=f"wamid-{pessoa_id}",
            de_numero="+5511911110000",
            pessoa_id=pessoa_id,
            tipo_mensagem="text",
            payload_raw="{}",
            timestamp_wapp="1",
        ),
        "wapp_audit_log": _inserir(conn, "wapp_audit_log", acao="teste", pessoa_id=pessoa_id),
        "convites_usuario": _inserir(
            conn,
            "convites_usuario",
            token=f"token-{pessoa_id}",
            email="convite@teste.com",
            criado_por=usuario_id,
            expira_em="2030-01-01",
            pessoa_id=pessoa_id,
        ),
    }


def _par(conn) -> tuple[int, int, int]:
    autor = criar_usuario_com_papel(conn, "profissional", "autor@teste.com")
    return _pessoa(conn, "ANA LIMA"), _pessoa(conn, "ANA LIMA SOUZA"), autor


# ---------- Lote 2: prévia e esquema ----------


def test_bloqueia_o_mesmo_cadastro_dos_dois_lados(db_conn):
    import app.services.pessoas_mesclagem as svc

    pid = _pessoa(db_conn, "ANA")

    assert svc.prever_mesclagem(pid, pid, db_conn)["bloqueios"] == ["Escolha dois cadastros diferentes."]


def test_bloqueia_cadastro_inexistente(db_conn):
    import app.services.pessoas_mesclagem as svc

    pid = _pessoa(db_conn, "ANA")

    assert svc.prever_mesclagem(pid, 9999, db_conn)["bloqueios"] == ["Cadastro não encontrado."]


def test_bloqueia_cadastro_ja_mesclado(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, outra, _ = _par(db_conn)
    saiu = _pessoa(db_conn, "ANA VELHA")
    db_conn.execute("UPDATE pessoas SET mesclada_em_id = ?, ativo = 0 WHERE id = ?", (outra, saiu))
    db_conn.commit()

    for lados in ((mantida, saiu), (saiu, mantida)):
        assert svc.prever_mesclagem(*lados, db_conn)["bloqueios"] == ["Este cadastro já foi mesclado em outro."]


def test_bloqueia_quando_os_dois_tem_usuario(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, _ = _par(db_conn)
    _usuario(db_conn, mantida, "a@teste.com")
    _usuario(db_conn, absorvida, "b@teste.com")

    assert svc.prever_mesclagem(mantida, absorvida, db_conn)["bloqueios"] == [
        "Os dois cadastros têm acesso ao sistema. Não é possível mesclar."
    ]


def test_bloqueia_cpfs_diferentes(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida = _pessoa(db_conn, "ANA", cpf=_CPF_A)
    absorvida = _pessoa(db_conn, "ANA", cpf=_CPF_B)

    assert svc.prever_mesclagem(mantida, absorvida, db_conn)["bloqueios"] == [
        "Os dois cadastros têm CPFs diferentes: são pessoas diferentes."
    ]


def test_um_so_com_usuario_ou_com_cpf_nao_bloqueia(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida = _pessoa(db_conn, "ANA", cpf=_CPF_A)
    absorvida = _pessoa(db_conn, "ANA")
    _usuario(db_conn, absorvida, "b@teste.com")

    assert svc.prever_mesclagem(mantida, absorvida, db_conn)["bloqueios"] == []
    assert svc.prever_mesclagem(absorvida, mantida, db_conn)["bloqueios"] == []


def test_contagens_do_que_muda_de_dono(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    _paciente(db_conn, mantida)
    que_sai = _paciente(db_conn, absorvida)
    terceiro = _paciente(db_conn, _pessoa(db_conn, "FILHO"))
    ag = _agendamento(db_conn, que_sai, autor)
    _inserir(
        db_conn,
        "prontuarios",
        agendamento_id=ag,
        paciente_id=que_sai,
        usuario_id=autor,
        conteudo="evolução",
        data_atendimento="2026-01-10",
    )
    _vincular_pessoa(db_conn, absorvida, autor)
    _inserir(db_conn, "paciente_responsaveis", paciente_id=terceiro, pessoa_id=absorvida, grau_proximidade="mae")

    contagens = svc.prever_mesclagem(mantida, absorvida, db_conn)["contagens"]

    esperadas = {
        "pacientes": 1,
        "agendamentos": 1,
        "prontuarios": 1,
        "documentos": 1,
        "mensagem_fila": 1,
        "transacoes_financeiras": 1,
        "responsabilidades": 1,
        "wapp_optin": 1,
    }
    assert {chave: contagens[chave] for chave in esperadas} == esperadas
    assert contagens["paciente_anexos"] == 0


def _vinculos_do_esquema(conn, alvo) -> set[tuple[str, str]]:
    tabelas = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {
        (tabela, fk["from"])
        for tabela in tabelas
        for fk in conn.execute(f"PRAGMA foreign_key_list({tabela})")
        if fk["table"] == alvo
    }


def test_toda_tabela_ligada_a_pessoa_ou_paciente_esta_na_mesclagem(db_conn):
    import app.services.pessoas_mesclagem as svc

    aviso = "Tabela nova ligada a pessoa ou paciente precisa entrar na mesclagem (app/services/pessoas_mesclagem.py)."
    assert _vinculos_do_esquema(db_conn, "pessoas") == svc.VINCULOS_PESSOA | {("pessoas", "mesclada_em_id")}, aviso
    assert _vinculos_do_esquema(db_conn, "pacientes") == svc.VINCULOS_PACIENTE | {("pacientes", "mesclado_em_id")}, (
        aviso
    )


# ---------- Lote 3: mesclagem ----------

_TABELAS = (
    "pessoas",
    "pacientes",
    "usuarios",
    "paciente_responsaveis",
    "documentos",
    "mensagem_fila",
    "transacoes_financeiras",
    "wapp_optin",
    "wapp_mensagens_recebidas",
    "wapp_audit_log",
    "convites_usuario",
    "agendamentos",
    "prontuarios",
    "paciente_anexos",
    "log_auditoria",
)


def _foto(conn) -> dict:
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")] for t in _TABELAS}


def _linha(conn, tabela, id_) -> dict | None:
    row = conn.execute(f"SELECT * FROM {tabela} WHERE id = ?", (id_,)).fetchone()
    return dict(row) if row else None


def _anexo(conn, paciente_id) -> int:
    return _inserir(
        conn,
        "paciente_anexos",
        paciente_id=paciente_id,
        data_aquisicao="2026-01-10",
        nome_arquivo_original="foto.jpg",
        nome_arquivo_armazenado="x.jpg",
        caminho_arquivo="/dados/x.jpg",
        mime_type="image/jpeg",
        tamanho_bytes=10,
    )


def _prontuario(conn, paciente_id, agendamento_id, usuario_id) -> int:
    return _inserir(
        conn,
        "prontuarios",
        agendamento_id=agendamento_id,
        paciente_id=paciente_id,
        usuario_id=usuario_id,
        conteudo="evolução",
        data_atendimento="2026-01-10",
    )


def _responsavel(conn, paciente_id, pessoa_id, principal=0, ativo=1) -> int:
    return _inserir(
        conn,
        "paciente_responsaveis",
        paciente_id=paciente_id,
        pessoa_id=pessoa_id,
        grau_proximidade="mae",
        principal=principal,
        ativo=ativo,
    )


def _responsaveis(conn, paciente_id) -> list[tuple]:
    return [
        (r["pessoa_id"], r["principal"], r["ativo"])
        for r in conn.execute(
            "SELECT * FROM paciente_responsaveis WHERE paciente_id = ? ORDER BY pessoa_id", (paciente_id,)
        )
    ]


def _auditoria(conn, entidade, entidade_id) -> list[tuple]:
    return [
        (r["acao"], json.loads(r["dados_antes"] or "null"), json.loads(r["dados_depois"] or "null"))
        for r in conn.execute(
            "SELECT * FROM log_auditoria WHERE entidade = ? AND entidade_id = ? ORDER BY id", (entidade, entidade_id)
        )
    ]


def test_mesclar_move_todos_os_vinculos_de_pessoa(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    usuario = _usuario(db_conn, absorvida, "ana@teste.com")
    ids = _vincular_pessoa(db_conn, absorvida, autor)

    movidos = svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    for tabela, id_ in ids.items():
        assert _linha(db_conn, tabela, id_)["pessoa_id"] == mantida, tabela
    assert _linha(db_conn, "usuarios", usuario)["pessoa_id"] == mantida
    documento = _linha(db_conn, "documentos", ids["documentos"])
    assert (documento["conteudo"], documento["status"], documento["assinado"], documento["hash_assinatura"]) == (
        "<p>Texto emitido</p>",
        "assinado",
        1,
        "abc",
    )
    assert {chave: movidos[chave] for chave in ("usuarios", *ids)} == dict.fromkeys(("usuarios", *ids), 1)
    assert not db_conn.in_transaction


def test_so_a_absorvida_e_paciente_o_paciente_muda_de_pessoa(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    paciente = _paciente(db_conn, absorvida, codigo="P-9", observacoes="alergia")
    ag = _agendamento(db_conn, paciente, autor)

    movidos = svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    linha = _linha(db_conn, "pacientes", paciente)
    assert (linha["pessoa_id"], linha["ativo"], linha["mesclado_em_id"]) == (mantida, 1, None)
    assert (linha["codigo"], linha["observacoes"]) == ("P-9", "alergia")
    assert _linha(db_conn, "agendamentos", ag)["paciente_id"] == paciente
    assert movidos["pacientes"] == 1
    [(acao, antes, depois)] = _auditoria(db_conn, "pacientes", paciente)
    assert (acao, antes["pessoa_id"], depois["pessoa_id"]) == ("UPDATE", absorvida, mantida)


def test_dois_pacientes_sao_mesclados(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    fica = _paciente(db_conn, mantida, codigo="A-1", observacoes="usa aparelho", ativo=0)
    sai = _paciente(db_conn, absorvida, codigo="B-2", observacoes="alergia")
    ag = _agendamento(db_conn, sai, autor)
    ficha = _prontuario(db_conn, sai, ag, autor)
    anexo = _anexo(db_conn, sai)

    movidos = svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    for tabela, id_ in (("agendamentos", ag), ("prontuarios", ficha), ("paciente_anexos", anexo)):
        assert _linha(db_conn, tabela, id_)["paciente_id"] == fica, tabela
    que_fica = _linha(db_conn, "pacientes", fica)
    que_sai = _linha(db_conn, "pacientes", sai)
    assert que_fica["observacoes"] == "usa aparelho\nalergia\nCódigo anterior: B-2"
    assert (que_fica["ativo"], que_fica["codigo"], que_fica["pessoa_id"]) == (1, "A-1", mantida)
    assert (que_sai["ativo"], que_sai["mesclado_em_id"], que_sai["pessoa_id"]) == (0, fica, absorvida)
    assert (movidos["agendamentos"], movidos["prontuarios"], movidos["paciente_anexos"]) == (1, 1, 1)
    assert [a[0] for a in _auditoria(db_conn, "pacientes", fica)] == ["UPDATE"]
    [(acao, antes, depois)] = _auditoria(db_conn, "pacientes", sai)
    assert (acao, antes["codigo"], depois["mesclado_em_id"]) == ("SOFT_DELETE", "B-2", fica)


def test_dois_pacientes_inativos_continuam_inativos(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    fica = _paciente(db_conn, mantida, ativo=0)
    _paciente(db_conn, absorvida, ativo=0)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    linha = _linha(db_conn, "pacientes", fica)
    assert (linha["ativo"], linha["observacoes"]) == (0, None)


def test_responsavel_repetido_nao_duplica_e_mantem_a_principal(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    filho = _paciente(db_conn, _pessoa(db_conn, "FILHO"))
    existente = _responsavel(db_conn, filho, mantida, principal=0, ativo=0)
    saindo = _responsavel(db_conn, filho, absorvida, principal=1)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert _responsaveis(db_conn, filho) == [(mantida, 1, 1)]
    assert _linha(db_conn, "paciente_responsaveis", saindo) is None
    assert _linha(db_conn, "paciente_responsaveis", existente) is not None
    [(_, _, depois)] = [a for a in _auditoria(db_conn, "pessoas", absorvida) if a[0] == "SOFT_DELETE"]
    assert [r["id"] for r in json.loads(depois["removidos"])["paciente_responsaveis"]] == [saindo]


def test_responsavel_removido_nos_dois_nao_volta(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    filho = _paciente(db_conn, _pessoa(db_conn, "FILHO"))
    _responsavel(db_conn, filho, mantida, principal=1, ativo=0)
    _responsavel(db_conn, filho, absorvida, principal=1, ativo=0)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert [(pessoa, ativo) for pessoa, _, ativo in _responsaveis(db_conn, filho)] == [(mantida, 0)]


@pytest.mark.parametrize("qual_e_paciente", ["so_mantida", "so_absorvida", "as_duas"])
def test_responsavel_de_si_mesma_e_removida(db_conn, qual_e_paciente):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    if qual_e_paciente == "so_mantida":
        pac = _paciente(db_conn, mantida)
        _responsavel(db_conn, pac, absorvida, principal=1)
    elif qual_e_paciente == "so_absorvida":
        pac = _paciente(db_conn, absorvida)
        _responsavel(db_conn, pac, mantida, principal=1)
    else:
        pac = _paciente(db_conn, mantida)
        sai = _paciente(db_conn, absorvida)
        _responsavel(db_conn, pac, absorvida, principal=1)
        _responsavel(db_conn, sai, mantida, principal=1)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert db_conn.execute("SELECT COUNT(*) FROM paciente_responsaveis").fetchone()[0] == 0


def test_responsaveis_do_paciente_que_sai_passam_sem_segunda_principal(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    fica = _paciente(db_conn, mantida)
    sai = _paciente(db_conn, absorvida)
    mae = _pessoa(db_conn, "MAE")
    pai = _pessoa(db_conn, "PAI")
    avo = _pessoa(db_conn, "AVO")
    _responsavel(db_conn, fica, mae, principal=1)
    _responsavel(db_conn, fica, avo)
    _responsavel(db_conn, sai, pai, principal=1)
    _responsavel(db_conn, sai, avo)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert _responsaveis(db_conn, fica) == [(mae, 1, 1), (pai, 0, 1), (avo, 0, 1)]
    assert _responsaveis(db_conn, sai) == []


def test_principal_do_paciente_que_sai_continua_principal_sem_outra(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    fica = _paciente(db_conn, mantida)
    sai = _paciente(db_conn, absorvida)
    pai = _pessoa(db_conn, "PAI")
    _responsavel(db_conn, sai, pai, principal=1)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert _responsaveis(db_conn, fica) == [(pai, 1, 1)]


@pytest.mark.parametrize("mais_recente", ["mantida", "absorvida"])
def test_consentimento_do_mesmo_numero_fica_o_mais_recente(db_conn, mais_recente):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    linhas = {}
    # Mesmo número em dois formatos (com e sem "+"), como o consentimento já os trata.
    for lado, pessoa, numero in (("mantida", mantida, "+5511911110000"), ("absorvida", absorvida, "5511911110000")):
        recente = lado == mais_recente
        linhas[lado] = _inserir(
            db_conn,
            "wapp_optin",
            pessoa_id=pessoa,
            numero_telefone=numero,
            origem="manual",
            optin=0 if recente else 1,
            data_consentimento="2025-12-01 10:00:00" if recente else "2026-01-01 10:00:00",
            data_revogacao="2026-03-01 10:00:00" if recente else None,
            criado_em="2025-12-01 10:00:00",
        )

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    restantes = [(r["id"], r["pessoa_id"], r["optin"]) for r in db_conn.execute("SELECT * FROM wapp_optin")]
    assert restantes == [(linhas[mais_recente], mantida, 0)]


def test_consentimento_de_numeros_diferentes_os_dois_ficam(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    for pessoa, numero in ((mantida, "+5511911110000"), (absorvida, "+5511922220000")):
        _inserir(db_conn, "wapp_optin", pessoa_id=pessoa, numero_telefone=numero, origem="manual")

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert [r["pessoa_id"] for r in db_conn.execute("SELECT * FROM wapp_optin")] == [mantida, mantida]


def test_cpf_so_na_absorvida_passa_para_a_mantida(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA")
    absorvida = _pessoa(db_conn, "ANA", cpf=_CPF_A)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert _linha(db_conn, "pessoas", mantida)["cpf"] == _CPF_A
    assert _linha(db_conn, "pessoas", absorvida)["cpf"] is None


def test_escolhas_e_preenchimento_de_campos_vazios(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA", email="ana@teste.com", telefone="+5511911110000", logradouro="Rua A", numero="1")
    absorvida = _pessoa(
        db_conn,
        "ANA SOUZA",
        email="outra@teste.com",
        data_nascimento="1990-05-05",
        sexo="F",
        cidade="Santos",
        estado="SP",
        logomarca_foto="foto.png",
    )

    svc.mesclar_pessoas(mantida, absorvida, {"nome_completo": "absorvida", "endereco": "absorvida"}, autor, db_conn)

    linha = _linha(db_conn, "pessoas", mantida)
    assert linha["nome_completo"] == "ANA SOUZA"
    assert linha["email"] == "ana@teste.com"
    assert linha["telefone"] == "+5511911110000"
    assert (linha["data_nascimento"], linha["sexo"], linha["logomarca_foto"]) == ("1990-05-05", "F", "foto.png")
    assert (linha["logradouro"], linha["numero"], linha["cidade"], linha["estado"]) == (None, None, "Santos", "SP")


def test_endereco_vazio_na_mantida_vem_da_absorvida_apesar_do_pais_padrao(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA")
    absorvida = _pessoa(db_conn, "ANA", logradouro="Rua B", cidade="Santos")

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    linha = _linha(db_conn, "pessoas", mantida)
    assert (linha["logradouro"], linha["cidade"], linha["pais"]) == ("Rua B", "Santos", "Brasil")


def test_escolher_a_mantida_vazia_deixa_o_campo_vazio(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA")
    absorvida = _pessoa(db_conn, "ANA", email="outra@teste.com")

    svc.mesclar_pessoas(mantida, absorvida, {"email": "mantida"}, autor, db_conn)

    assert _linha(db_conn, "pessoas", mantida)["email"] is None


@pytest.mark.parametrize("escolhas", [{"cpf": "absorvida"}, {"email": "outra"}, {"cidade": "absorvida"}])
def test_escolha_invalida_nao_muda_nada(db_conn, escolhas):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    antes = _foto(db_conn)

    with pytest.raises(ValueError):
        svc.mesclar_pessoas(mantida, absorvida, escolhas, autor, db_conn)

    assert _foto(db_conn) == antes
    assert not db_conn.in_transaction


def test_absorvida_fica_inativa_marcada_e_auditada(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA")
    absorvida = _pessoa(db_conn, "ANA SOUZA", cpf=_CPF_A)
    documento = _vincular_pessoa(db_conn, absorvida, autor)["documentos"]

    svc.mesclar_pessoas(mantida, absorvida, {"nome_completo": "absorvida"}, autor, db_conn)

    linha = _linha(db_conn, "pessoas", absorvida)
    assert (linha["ativo"], linha["mesclada_em_id"]) == (0, mantida)
    [(acao, antes, depois)] = _auditoria(db_conn, "pessoas", mantida)
    assert (acao, antes["nome_completo"], depois["nome_completo"]) == ("UPDATE", "ANA", "ANA SOUZA")
    assert depois["cpf"] == _CPF_A
    [(acao, antes, depois)] = _auditoria(db_conn, "pessoas", absorvida)
    assert (acao, antes["cpf"], antes["nome_completo"]) == ("SOFT_DELETE", _CPF_A, "ANA SOUZA")
    assert (depois["ativo"], depois["mesclada_em_id"]) == (0, mantida)
    assert json.loads(depois["movidos"])["documentos.pessoa_id"] == [documento]


def test_bloqueio_na_mesclagem_nao_muda_nada(db_conn):
    import app.services.pessoas_mesclagem as svc

    autor = criar_usuario_com_papel(db_conn, "profissional", "autor@teste.com")
    mantida = _pessoa(db_conn, "ANA", cpf=_CPF_A)
    absorvida = _pessoa(db_conn, "ANA", cpf=_CPF_B)
    paciente = _paciente(db_conn, absorvida)
    _agendamento(db_conn, paciente, autor)
    _vincular_pessoa(db_conn, absorvida, autor)
    antes = _foto(db_conn)

    with pytest.raises(ValueError, match="CPFs diferentes"):
        svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert _foto(db_conn) == antes
    assert not db_conn.in_transaction


def test_mesclagem_apaga_as_marcas_de_nao_duplicidade_do_cadastro_que_sai(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    terceira = _pessoa(db_conn, "ANA TERCEIRA")
    marcas = {
        par: _inserir(db_conn, "pessoas_nao_duplicadas", pessoa_a_id=par[0], pessoa_b_id=par[1])
        for par in ((mantida, absorvida), (absorvida, terceira), (mantida, terceira))
    }

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    restantes = [(r["pessoa_a_id"], r["pessoa_b_id"]) for r in db_conn.execute("SELECT * FROM pessoas_nao_duplicadas")]
    assert restantes == [(mantida, terceira)]
    assert db_conn.execute("PRAGMA foreign_key_check").fetchall() == []
    [(_, _, depois)] = [a for a in _auditoria(db_conn, "pessoas", absorvida) if a[0] == "SOFT_DELETE"]
    apagadas = json.loads(depois["removidos"])["pessoas_nao_duplicadas"]
    assert sorted(r["id"] for r in apagadas) == sorted(
        marcas[par] for par in ((mantida, absorvida), (absorvida, terceira))
    )


def _cenario_completo(db_conn) -> tuple[int, int, int]:
    mantida, absorvida, autor = _par(db_conn)
    _usuario(db_conn, absorvida, "ana@teste.com")
    _vincular_pessoa(db_conn, absorvida, autor)
    _paciente(db_conn, mantida)
    sai = _paciente(db_conn, absorvida)
    _prontuario(db_conn, sai, _agendamento(db_conn, sai, autor), autor)
    _anexo(db_conn, sai)
    filho = _paciente(db_conn, _pessoa(db_conn, "FILHO"))
    _responsavel(db_conn, filho, absorvida, principal=1)
    _responsavel(db_conn, sai, _pessoa(db_conn, "MAE"), principal=1)
    return mantida, absorvida, autor


def test_falha_no_meio_nao_muda_nada(db_conn, monkeypatch):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _cenario_completo(db_conn)
    antes = _foto(db_conn)
    mesclar = svc.mesclar_pessoas

    def explodir(*args, **kwargs):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(svc.auditoria, "registrar", explodir)

    with pytest.raises(RuntimeError):
        mesclar(mantida, absorvida, {}, autor, db_conn)

    assert _foto(db_conn) == antes
    assert not db_conn.in_transaction


def test_mesclagem_completa_nao_deixa_vinculo_quebrado(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _cenario_completo(db_conn)

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    assert db_conn.execute("PRAGMA foreign_key_check").fetchall() == []
    for tabela, coluna in svc.VINCULOS_PESSOA - {("pacientes", "pessoa_id")}:
        sobrando = db_conn.execute(f"SELECT COUNT(*) FROM {tabela} WHERE {coluna} = ?", (absorvida,)).fetchone()[0]
        assert sobrando == 0, tabela


def test_recusar_cadastro_mesclado(db_conn):
    import app.services.pessoas_mesclagem as svc

    a = _pessoa(db_conn, "ANA LIMA")
    b = _pessoa(db_conn, "ANA LIMA SOUZA")
    paciente_a = _paciente(db_conn, a)
    paciente_b = _paciente(db_conn, b)
    db_conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (a, b))
    db_conn.execute("UPDATE pacientes SET mesclado_em_id = ? WHERE id = ?", (paciente_a, paciente_b))
    db_conn.commit()

    for campos in ({"pessoa_id": b}, {"paciente_id": paciente_b}):
        with pytest.raises(ValueError) as erro:
            svc.recusar_cadastro_mesclado(db_conn, **campos)
        assert str(erro.value) == svc.MSG_CADASTRO_MESCLADO
    for campos in ({"pessoa_id": a}, {"paciente_id": paciente_a}, {"pessoa_id": None, "paciente_id": None}):
        assert svc.recusar_cadastro_mesclado(db_conn, **campos) is None


def test_mesclagem_apaga_o_cliente_no_gateway_do_cadastro_que_sai(db_conn):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, autor = _par(db_conn)
    empresa = _inserir(db_conn, "pagamento_empresas", nome="Asaas", provedor="asaas")
    credencial = _inserir(
        db_conn,
        "pagamento_credenciais",
        empresa_id=empresa,
        usuario_id=autor,
        titular_tipo="pf",
        api_key_cifrada="k",
        webhook_id_publico="w1",
    )
    fica = _inserir(db_conn, "pessoa_gateway_clientes", pessoa_id=mantida, credencial_id=credencial, cliente_id="c1")
    sai = _inserir(db_conn, "pessoa_gateway_clientes", pessoa_id=absorvida, credencial_id=credencial, cliente_id="c2")

    svc.mesclar_pessoas(mantida, absorvida, {}, autor, db_conn)

    restantes = [(r["id"], r["pessoa_id"]) for r in db_conn.execute("SELECT * FROM pessoa_gateway_clientes")]
    assert restantes == [(fica, mantida)]
    [(_, _, depois)] = [a for a in _auditoria(db_conn, "pessoas", absorvida) if a[0] == "SOFT_DELETE"]
    assert [r["id"] for r in json.loads(depois["removidos"])["pessoa_gateway_clientes"]] == [sai]


# Item 25.23: a mesclagem não pede a senha atual; o próprio telefone só muda no perfil (itens 25.21 e 25.22).
def _cadastro_do_administrador(conn, lado_do_administrador) -> tuple[int, int, int]:
    proprio = _pessoa(conn, "ANA LIMA", telefone="+5511911110001")
    outra = _pessoa(conn, "ANA LIMA SOUZA", telefone="+5511922220002")
    administrador = _usuario(conn, proprio, "admin@teste.com", papel="administrador")
    mantida, absorvida = (proprio, outra) if lado_do_administrador == "mantida" else (outra, proprio)
    return mantida, absorvida, administrador


@pytest.mark.parametrize("lado_do_administrador", ["mantida", "absorvida"])
def test_administrador_nao_troca_o_proprio_telefone_na_mesclagem(db_conn, lado_do_administrador):
    import app.services.pessoas_mesclagem as svc
    from app.services.recusas import AcessoNegadoError

    mantida, absorvida, administrador = _cadastro_do_administrador(db_conn, lado_do_administrador)
    lado_da_outra = "absorvida" if lado_do_administrador == "mantida" else "mantida"
    antes = _foto(db_conn)

    with pytest.raises(AcessoNegadoError, match="seu perfil"):
        svc.mesclar_pessoas(mantida, absorvida, {"telefone": lado_da_outra}, administrador, db_conn)

    assert _foto(db_conn) == antes
    assert not db_conn.in_transaction


@pytest.mark.parametrize("lado_do_administrador", ["mantida", "absorvida"])
def test_administrador_mescla_o_proprio_cadastro_ficando_com_o_seu_telefone(db_conn, lado_do_administrador):
    import app.services.pessoas_mesclagem as svc

    mantida, absorvida, administrador = _cadastro_do_administrador(db_conn, lado_do_administrador)

    svc.mesclar_pessoas(mantida, absorvida, {"telefone": lado_do_administrador}, administrador, db_conn)

    assert _linha(db_conn, "pessoas", mantida)["telefone"] == "+5511911110001"
    assert _linha(db_conn, "usuarios", administrador)["pessoa_id"] == mantida
