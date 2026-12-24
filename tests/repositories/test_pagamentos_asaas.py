from app.repositories import pagamentos as repo
from tests.conftest import criar_usuario_com_papel


def _empresa(db, nome="Asaas"):
    return repo.criar_empresa({"nome": nome, "provedor": "asaas"}, db)


def _pj(db, usuario_id):
    return db.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'Clínica')",
        (usuario_id,),
    ).lastrowid


def _credencial(db, empresa_id, usuario_id, titular_tipo="pf", webhook="w1", pj=None):
    return repo.criar_credencial(
        {
            "empresa_id": empresa_id,
            "usuario_id": usuario_id,
            "titular_tipo": titular_tipo,
            "pessoa_juridica_id": pj,
            "api_key_cifrada": "cif-key",
            "webhook_token_cifrado": "cif-token",
            "webhook_id_publico": webhook,
        },
        db,
    )


def _lancamento(db, categoria="Teste Asaas"):
    categoria = db.execute(
        "INSERT INTO categorias_financeiras (nome, tipo) VALUES (?, 'receita')", (categoria,)
    ).lastrowid
    return db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', ?, 'Consulta', 100, '2026-12-10')",
        (categoria,),
    ).lastrowid


def test_empresas_ativas_listadas_por_nome(db_conn):
    zeta = _empresa(db_conn, "Zeta")
    alfa = _empresa(db_conn, "Alfa")
    beta = _empresa(db_conn, "Beta")
    repo.definir_empresa_ativa(beta, False, db_conn)
    repo.atualizar_empresa(alfa, {"nome": "Alfa", "cnpj": "11222333000181", "site": "https://alfa.example"}, db_conn)
    db_conn.commit()

    assert [e["id"] for e in repo.listar_empresas_ativas(db_conn)] == [alfa, zeta]
    empresa = repo.buscar_empresa(alfa, db_conn)
    assert (empresa["cnpj"], empresa["site"], empresa["provedor"], empresa["ativo"]) == (
        "11222333000181",
        "https://alfa.example",
        "asaas",
        1,
    )


def test_credencial_nasce_inativa_e_traz_a_empresa(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, _empresa(db_conn), adm)
    db_conn.commit()

    linha = repo.buscar_credencial(credencial, db_conn)
    assert (linha["ativo"], linha["ambiente"], linha["empresa_nome"], linha["provedor"]) == (
        0,
        "producao",
        "Asaas",
        "asaas",
    )
    assert repo.buscar_credencial_ativa(adm, "pf", db_conn) is None
    assert repo.buscar_credencial_por_webhook_id_publico("w1", db_conn)["id"] == credencial
    assert repo.buscar_credencial_por_webhook_id_publico("outro", db_conn) is None


def test_ativar_desliga_so_a_outra_do_mesmo_titular(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    colaborador = criar_usuario_com_papel(db_conn, "colaborador", "col@t.com")
    empresa = _empresa(db_conn)
    pf_1 = _credencial(db_conn, empresa, adm, webhook="w1")
    pf_2 = _credencial(db_conn, empresa, adm, webhook="w2")
    pj = _credencial(db_conn, empresa, adm, "pj", "w3", _pj(db_conn, adm))
    pf_outro = _credencial(db_conn, empresa, colaborador, webhook="w4")
    for credencial in (pf_1, pj, pf_outro):
        repo.ativar_credencial(credencial, db_conn)

    repo.ativar_credencial(pf_2, db_conn)
    db_conn.commit()

    ativas = {r["id"] for r in db_conn.execute("SELECT id FROM pagamento_credenciais WHERE ativo = 1")}
    assert ativas == {pf_2, pj, pf_outro}
    assert repo.buscar_credencial_ativa(adm, "pf", db_conn)["id"] == pf_2
    assert repo.buscar_credencial_ativa(adm, "pj", db_conn)["id"] == pj


def test_atualizar_desativar_e_listar_credenciais_do_usuario(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    pj = _credencial(db_conn, empresa, adm, "pj", "w2", _pj(db_conn, adm))
    pf = _credencial(db_conn, empresa, adm)
    repo.ativar_credencial(pf, db_conn)
    repo.gravar_webhook_credencial(pf, "cif-token-2", "wh_1", db_conn)
    repo.trocar_chave_credencial(pf, "nova", db_conn)
    repo.desativar_credencial(pf, db_conn)
    db_conn.commit()

    assert [c["id"] for c in repo.listar_credenciais_do_usuario(adm, db_conn)] == [pf, pj]
    linha = repo.buscar_credencial(pf, db_conn)
    campos = ("ativo", "api_key_cifrada", "webhook_token_cifrado", "gateway_webhook_id", "ambiente")
    assert tuple(linha[c] for c in campos) == (0, "nova", "cif-token-2", "wh_1", "producao")
    assert not hasattr(repo, "atualizar_credencial")


def test_cliente_do_gateway_por_pessoa_e_credencial(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    credencial_1 = _credencial(db_conn, empresa, adm, webhook="w1")
    credencial_2 = _credencial(db_conn, empresa, adm, webhook="w2")
    pessoa = db_conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (adm,)).fetchone()["pessoa_id"]
    assert repo.buscar_cliente_gateway(pessoa, credencial_1, db_conn) is None

    repo.gravar_cliente_gateway(pessoa, credencial_1, "cus_1", db_conn)
    repo.gravar_cliente_gateway(pessoa, credencial_2, "cus_2", db_conn)
    repo.gravar_cliente_gateway(pessoa, credencial_1, "cus_3", db_conn)
    db_conn.commit()

    assert repo.buscar_cliente_gateway(pessoa, credencial_1, db_conn) == "cus_3"
    assert repo.buscar_cliente_gateway(pessoa, credencial_2, db_conn) == "cus_2"


def test_evento_repetido_da_mesma_credencial_volta_none(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    credencial_1 = _credencial(db_conn, empresa, adm, webhook="w1")
    credencial_2 = _credencial(db_conn, empresa, adm, webhook="w2")

    primeiro = repo.registrar_webhook_evento_credencial(credencial_1, "evt_1", "pay_1", "cif", db_conn)
    repetido = repo.registrar_webhook_evento_credencial(credencial_1, "evt_1", "pay_1", "cif", db_conn)
    outra_conta = repo.registrar_webhook_evento_credencial(credencial_2, "evt_1", "pay_1", "cif", db_conn)
    db_conn.commit()

    assert repetido is None
    assert primeiro is not None and outra_conta not in (None, primeiro)
    linhas = db_conn.execute("SELECT gateway_nome, credencial_id, evento_id FROM pagamento_webhook_eventos ORDER BY id")
    assert [tuple(r) for r in linhas] == [("asaas", credencial_1, "evt_1"), ("asaas", credencial_2, "evt_1")]


def test_emissor_do_lancamento_e_envios_por_canal(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, _empresa(db_conn), adm)
    lancamento = _lancamento(db_conn)

    repo.definir_emissor_transacao(lancamento, credencial, db_conn)
    whatsapp = repo.registrar_cobranca_envio(
        lancamento, {"canal": "whatsapp", "status": "enfileirado", "mensagem_ref": "fila:7"}, db_conn
    )
    email = repo.registrar_cobranca_envio(
        lancamento, {"canal": "email", "status": "falhou", "detalhe": "Brevo recusou"}, db_conn
    )
    db_conn.commit()

    envios = [
        (e["id"], e["canal"], e["status"], e["detalhe"], e["mensagem_ref"])
        for e in repo.listar_cobranca_envios(lancamento, db_conn)
    ]
    assert envios == [
        (whatsapp, "whatsapp", "enfileirado", None, "fila:7"),
        (email, "email", "falhou", "Brevo recusou", None),
    ]
    emissor = db_conn.execute(
        "SELECT pagamento_credencial_id, emissor_tipo FROM transacoes_financeiras WHERE id = ?", (lancamento,)
    ).fetchone()
    assert tuple(emissor) == (credencial, "pf")


def test_emissor_do_lancamento_e_sempre_o_titular_da_credencial(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    da_pj = _credencial(db_conn, empresa, adm, titular_tipo="pj", webhook="w-pj", pj=_pj(db_conn, adm))
    lancamento = _lancamento(db_conn)

    repo.definir_emissor_transacao(lancamento, da_pj, db_conn)
    com_emissor = repo.buscar_gateway_transacao(lancamento, db_conn)
    repo.definir_emissor_transacao(lancamento, None, db_conn)
    sem_emissor = repo.buscar_gateway_transacao(lancamento, db_conn)

    assert (com_emissor["pagamento_credencial_id"], com_emissor["emissor_tipo"]) == (da_pj, "pj")
    assert (sem_emissor["pagamento_credencial_id"], sem_emissor["emissor_tipo"]) == (None, None)


def test_cobranca_em_aberto_da_credencial_e_a_mais_recente_ainda_pendente(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    credencial = _credencial(db_conn, empresa, adm)
    outra = _credencial(db_conn, empresa, adm, webhook="w2")
    sql = (
        "UPDATE transacoes_financeiras SET gateway_cobranca_id = ?, status = ?, pagamento_credencial_id = ? "
        "WHERE id = ?"
    )

    assert repo.buscar_cobranca_em_aberto_da_credencial(credencial, db_conn) is None
    for cobranca, status, dona in (
        ("pay_1", "pendente", credencial),
        ("pay_2", "pendente", credencial),
        ("pay_3", "cancelado", credencial),
        ("pay_4", "pendente", outra),
        (None, "pendente", credencial),
    ):
        db_conn.execute(sql, (cobranca, status, dona, _lancamento(db_conn, f"Categoria {cobranca}")))

    assert repo.buscar_cobranca_em_aberto_da_credencial(credencial, db_conn) == "pay_2"
    assert repo.buscar_cobranca_em_aberto_da_credencial(outra, db_conn) == "pay_4"


def test_atualizar_empresa_nao_religa_a_desativada(db_conn):
    empresa = _empresa(db_conn)
    db_conn.execute("UPDATE pagamento_empresas SET ativo = 0 WHERE id = ?", (empresa,))

    repo.atualizar_empresa(empresa, {"nome": "Asaas IP", "site": "https://asaas.example"}, db_conn)
    db_conn.commit()

    linha = repo.buscar_empresa(empresa, db_conn)
    assert (linha["nome"], linha["site"], linha["ativo"]) == ("Asaas IP", "https://asaas.example", 0)


def test_empresas_listadas_e_contadas_com_busca_sem_acento(db_conn):
    gestao = _empresa(db_conn, "Asaas Gestão")
    outra = _empresa(db_conn, "Outra")
    repo.atualizar_empresa(outra, {"nome": "Outra", "cnpj": "19540550000121"}, db_conn)
    repo.definir_empresa_ativa(outra, False, db_conn)
    db_conn.commit()

    assert [e["id"] for e in repo.listar_empresas(db_conn)] == [gestao, outra]
    assert [e["id"] for e in repo.listar_empresas(db_conn, busca="gestao")] == [gestao]
    assert [e["id"] for e in repo.listar_empresas(db_conn, busca="1954055")] == [outra]
    assert [e["id"] for e in repo.listar_empresas(db_conn, offset=1, limit=1)] == [outra]
    assert (repo.contar_empresas(db_conn), repo.contar_empresas(db_conn, busca="GESTÃO")) == (2, 1)


def test_credenciais_ativas_contadas_por_empresa(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    empresa = _empresa(db_conn)
    outra = _empresa(db_conn, "Outra")
    pf = _credencial(db_conn, empresa, adm, webhook="w1")
    _credencial(db_conn, empresa, adm, webhook="w2")
    repo.ativar_credencial(pf, db_conn)

    assert repo.contar_credenciais_ativas_da_empresa(empresa, db_conn) == 1
    assert repo.contar_credenciais_ativas_da_empresa(outra, db_conn) == 0
