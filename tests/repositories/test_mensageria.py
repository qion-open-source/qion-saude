import json

from app.repositories import mensageria as repo


def _seed(db) -> int:
    """Insere pessoa (id=1) e usuário (id=1) e retorna pessoa_id=1."""
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'u@u.com', 'x')")
    db.commit()
    return 1


def _enfileirar(db, pessoa_id: int = 1, status: str = "pendente", usuario_id: int = 1) -> int:
    mid = repo.enfileirar(
        {"pessoa_id": pessoa_id, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
        usuario_id,
        db,
    )
    db.commit()
    if status != "pendente":
        db.execute("UPDATE mensagem_fila SET status=? WHERE id=?", (status, mid))
        db.commit()
    return mid


# ── enfileirar ────────────────────────────────────────────────────────────────


def test_enfileirar_insere_com_status_pendente(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn)
    row = db_conn.execute("SELECT status FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    assert row["status"] == "pendente"


# ── buscar_mensagem_por_id ────────────────────────────────────────────────────


def test_buscar_mensagem_por_id_retorna_dados(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn)
    row = repo.buscar_mensagem_por_id(mid, db_conn)
    assert row is not None
    assert row["id"] == mid


def test_buscar_mensagem_por_id_retorna_none_inexistente(db_conn):
    assert repo.buscar_mensagem_por_id(9999, db_conn) is None


# ── buscar_mensagem_para_cancelar ─────────────────────────────────────────────


def test_buscar_mensagem_para_cancelar_pendente(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn, status="pendente")
    row = repo.buscar_mensagem_para_cancelar(mid, db_conn)
    assert row is not None
    assert row["status"] == "pendente"


def test_buscar_mensagem_para_cancelar_retorna_none_inexistente(db_conn):
    assert repo.buscar_mensagem_para_cancelar(9999, db_conn) is None


# ── cancelar_mensagem ─────────────────────────────────────────────────────────


def test_cancelar_mensagem_muda_status(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn)
    repo.cancelar_mensagem(mid, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT status FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    assert row["status"] == "cancelado"


# ── resumo_fila ───────────────────────────────────────────────────────────────


def test_resumo_fila_contagens_corretas(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    _enfileirar(db_conn, status="pendente")
    _enfileirar(db_conn, status="enviado")
    resumo = {row[0]: row[1] for row in repo.resumo_fila(db_conn)}
    assert resumo.get("pendente") == 2
    assert resumo.get("enviado") == 1


# ── contar_fila ───────────────────────────────────────────────────────────────


def test_contar_fila_sem_filtro(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn)
    _enfileirar(db_conn)
    _enfileirar(db_conn)
    assert repo.contar_fila(None, [], None, None, db_conn) == 3


def test_contar_fila_filtro_busca(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    # segundo insert sem pessoa — não bate no filtro de nome
    db_conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, tipo, numero_destino, status) "
        "VALUES (1,'x','texto','+5511000000000','pendente')"
    )
    db_conn.commit()
    count = repo.contar_fila("Pac", [], None, None, db_conn)
    assert count == 1


def test_contar_fila_filtro_status(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    _enfileirar(db_conn, status="enviado")
    _enfileirar(db_conn, status="falhou")
    assert repo.contar_fila(None, ["pendente"], None, None, db_conn) == 1


def test_contar_fila_status_tocado_sem_selecao_fica_vazio(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    assert repo.contar_fila(None, [], None, None, db_conn, status_tocado=True) == 0
    assert repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn, status_tocado=True) == []


def test_contar_fila_sem_tocar_ignora_ausencia_de_status(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    assert repo.contar_fila(None, [], None, None, db_conn, status_tocado=False) == 1


# ── listar_fila_paginada ──────────────────────────────────────────────────────


def test_listar_fila_paginada_retorna_dados(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    rows = repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] is not None
    assert row["status"] == "pendente"
    assert row["pessoa_nome"] == "Pac"
    assert row["numero_destino"] == "+5511999999999"


# ── contar_fila / listar_fila_paginada — filtro pessoa_id ─────────────────────


def test_contar_e_listar_fila_paginada_filtram_por_pessoa_id(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro', '22222222222', 'o@o.com')")
    db_conn.commit()
    _enfileirar(db_conn, pessoa_id=1)
    _enfileirar(db_conn, pessoa_id=2)
    assert repo.contar_fila(None, [], None, None, db_conn, pessoa_id=1) == 1
    rows = repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn, pessoa_id=1)
    assert len(rows) == 1
    assert rows[0]["pessoa_id"] == 1


def test_contar_e_listar_fila_paginada_sem_pessoa_id_nao_regride(db_conn):
    """Chamadores existentes (sem o novo parâmetro) continuam funcionando."""
    _seed(db_conn)
    _enfileirar(db_conn)
    _enfileirar(db_conn)
    assert repo.contar_fila(None, [], None, None, db_conn) == 2
    assert len(repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn)) == 2


# ── busca estendida (corpo/template_nome) e correção do Bug #1 (corpo no SELECT) ──


def test_listar_fila_paginada_retorna_corpo(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn)
    rows = repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["corpo"] == "Olá"


def test_contar_e_listar_fila_paginada_busca_por_corpo(db_conn):
    _seed(db_conn)
    mid = repo.enfileirar(
        {"pessoa_id": 1, "corpo": "Confirmação de consulta", "tipo": "texto", "numero_destino": "+5511999999999"},
        1,
        db_conn,
    )
    db_conn.commit()
    assert repo.contar_fila("CONFIRMACAO", [], None, None, db_conn) == 1
    rows = repo.listar_fila_paginada("confirmação", [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == mid


def test_contar_e_listar_fila_paginada_busca_por_template_nome(db_conn):
    _seed(db_conn)
    mid = repo.enfileirar(
        {
            "pessoa_id": 1,
            "corpo": "x",
            "tipo": "template",
            "template_nome": "confirmacao_agendamento",
            "numero_destino": "+5511999999999",
        },
        1,
        db_conn,
    )
    db_conn.commit()
    assert repo.contar_fila("confirmacao_agendamento", [], None, None, db_conn) == 1
    rows = repo.listar_fila_paginada("confirmacao_agendamento", [], None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == mid


# ── buscar_mensagem_por_id / contar_fila / listar_fila_paginada — profissional ──


def _seed_dois_profissionais(db):
    _seed(db)
    db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-111')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro Prof', '33333333333', 'op@op.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (2, 'op@op.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (2, 'CRM-222')")
    db.commit()


def test_buscar_mensagem_por_id_retorna_profissional(db_conn):
    _seed_dois_profissionais(db_conn)
    mid = _enfileirar(db_conn, usuario_id=2)
    row = repo.buscar_mensagem_por_id(mid, db_conn)
    assert row["profissional_nome"] == "Outro Prof"
    assert row["profissional_identidade"] == "CRM-222"


def test_contar_e_listar_fila_paginada_busca_profissional_por_nome(db_conn):
    _seed_dois_profissionais(db_conn)
    _enfileirar(db_conn, usuario_id=1)
    _enfileirar(db_conn, usuario_id=2)
    assert repo.contar_fila(None, [], None, None, db_conn, busca_profissional="Outro") == 1
    rows = repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn, busca_profissional="Outro")
    assert len(rows) == 1
    assert rows[0]["profissional_nome"] == "Outro Prof"


def test_contar_e_listar_fila_paginada_busca_profissional_por_identidade(db_conn):
    _seed_dois_profissionais(db_conn)
    _enfileirar(db_conn, usuario_id=1)
    _enfileirar(db_conn, usuario_id=2)
    assert repo.contar_fila(None, [], None, None, db_conn, busca_profissional="CRM-222") == 1
    rows = repo.listar_fila_paginada(None, [], None, None, 0, 10, db_conn, busca_profissional="CRM-222")
    assert len(rows) == 1
    assert rows[0]["profissional_identidade"] == "CRM-222"


# ── atualizar_agendamento ─────────────────────────────────────────────────────


def test_atualizar_agendamento_muda_data(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn)
    nova = "2030-01-15T10:00:00"
    repo.atualizar_agendamento(mid, nova, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    assert row["agendado_para"] == nova


# ── contar_optin_paginada / listar_optin_paginada (situacao_list — D3) ────────


def _criar_optin(db, pessoa_id: int, optin: int) -> None:
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, ?, 'manual')",
        (pessoa_id, f"+551199999{pessoa_id:04d}", optin),
    )
    db.commit()


def test_contar_optin_paginada_sem_filtro_mostra_tudo(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac2', '22222222222', 'p2@p.com')")
    db_conn.commit()
    _criar_optin(db_conn, 1, 1)
    _criar_optin(db_conn, 2, 0)
    assert repo.contar_optin_paginada(None, None, db_conn) == 2


def test_contar_optin_paginada_filtra_por_situacao_list(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac2', '22222222222', 'p2@p.com')")
    db_conn.commit()
    _criar_optin(db_conn, 1, 1)
    _criar_optin(db_conn, 2, 0)
    assert repo.contar_optin_paginada(None, ["ativo"], db_conn) == 1
    assert repo.contar_optin_paginada(None, ["revogado"], db_conn) == 1
    assert repo.contar_optin_paginada(None, ["ativo", "revogado"], db_conn) == 2


def test_contar_optin_paginada_situacao_tocado_sem_selecao_fica_vazio(db_conn):
    _seed(db_conn)
    _criar_optin(db_conn, 1, 1)
    assert repo.contar_optin_paginada(None, [], db_conn, situacao_tocado=True) == 0
    assert repo.listar_optin_paginada(None, [], 0, 10, db_conn, situacao_tocado=True) == []


# ── existe_mensagem_recebida_na_janela (§4.5) ──────────────────────────────────


def _inserir_recebida(conn, de_numero, criado_em=None, pessoa_id=None):
    if criado_em:
        conn.execute(
            "INSERT INTO wapp_mensagens_recebidas "
            "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, "
            "processado, criado_em) VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', 0, ?)",
            (f"wamid-{de_numero}-{criado_em}", de_numero, pessoa_id, criado_em),
        )
    else:
        conn.execute(
            "INSERT INTO wapp_mensagens_recebidas "
            "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
            "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', 0)",
            (f"wamid-{de_numero}", de_numero, pessoa_id),
        )
    conn.commit()


def test_existe_mensagem_recebida_na_janela_true_para_mensagem_recente(db_conn):
    _inserir_recebida(db_conn, "5511999999999")
    assert repo.existe_mensagem_recebida_na_janela("+5511999999999", db_conn) is True


def test_existe_mensagem_recebida_na_janela_false_para_mensagem_antiga(db_conn):
    _inserir_recebida(db_conn, "5511999999998", criado_em="2020-01-01 00:00:00")
    assert repo.existe_mensagem_recebida_na_janela("+5511999999998", db_conn) is False


def test_existe_mensagem_recebida_na_janela_false_sem_nenhuma_mensagem(db_conn):
    assert repo.existe_mensagem_recebida_na_janela("+5511900000000", db_conn) is False


def test_existe_mensagem_recebida_na_janela_normaliza_numero_com_e_sem_prefixo(db_conn):
    # de_numero salvo pelo webhook_handler vem sem '+' (formato Meta); a checagem
    # deve casar com numero_destino normalizado (com '+').
    _inserir_recebida(db_conn, "5511988887777")
    assert repo.existe_mensagem_recebida_na_janela("+5511988887777", db_conn) is True


# ── listar_conversas / contar_conversas (D1/E1) ────────────────────────────────


def test_listar_conversas_agrupa_enviadas_e_recebidas_por_pessoa(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    _inserir_recebida(db_conn, "5511999999999", pessoa_id=1)
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert len(conversas) == 1
    assert conversas[0]["pessoa_id"] == 1
    assert conversas[0]["pessoa_nome"] == "Pac"


def test_listar_conversas_agrupa_por_numero_quando_pessoa_desconhecida(db_conn):
    _inserir_recebida(db_conn, "5511000000001")
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert len(conversas) == 1
    assert conversas[0]["pessoa_id"] is None
    assert conversas[0]["numero"] == "5511000000001"


def test_listar_conversas_ordena_por_atividade_mais_recente(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac2', '22222222222', 'p2@p.com')")
    db_conn.commit()
    _enfileirar(db_conn, pessoa_id=1)
    db_conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, criado_em) "
        "VALUES (1, 2, 'recente', 'texto', '+5511888888888', 'enviado', '2030-01-01 00:00:00')"
    )
    db_conn.commit()
    conversas = repo.listar_conversas(None, 0, 10, db_conn)
    assert len(conversas) == 2
    assert conversas[0]["pessoa_id"] == 2


def test_listar_conversas_busca_por_nome_usa_normalize(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    conversas = repo.listar_conversas("pac", 0, 10, db_conn)
    assert len(conversas) == 1
    conversas_acento = repo.listar_conversas("pác", 0, 10, db_conn)
    assert len(conversas_acento) == 1


def test_contar_conversas_reflete_total_de_listar_conversas(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    _inserir_recebida(db_conn, "5511000000002")
    assert repo.contar_conversas(None, db_conn) == 2
    assert len(repo.listar_conversas(None, 0, 10, db_conn)) == 2


# ── buscar_historico_conversa (D1/E1) ──────────────────────────────────────────


def test_buscar_historico_conversa_intercala_enviadas_e_recebidas_por_pessoa(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, pessoa_id=1)
    _inserir_recebida(db_conn, "5511999999999")
    historico = repo.buscar_historico_conversa(1, "+5511999999999", db_conn)
    direcoes = {h["direcao"] for h in historico}
    assert direcoes == {"saida", "entrada"}


def test_buscar_historico_conversa_funciona_por_numero_puro(db_conn):
    _inserir_recebida(db_conn, "5511000000003")
    historico = repo.buscar_historico_conversa(None, "+5511000000003", db_conn)
    assert len(historico) == 1
    assert historico[0]["direcao"] == "entrada"


def test_buscar_historico_conversa_ordem_decrescente_e_respeita_limite(db_conn):
    _seed(db_conn)
    for i in range(3):
        db_conn.execute(
            "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, criado_em) "
            "VALUES (1, 1, ?, 'texto', '+5511999999999', 'enviado', ?)",
            (f"msg{i}", f"2030-01-0{i + 1} 00:00:00"),
        )
    db_conn.commit()
    historico = repo.buscar_historico_conversa(1, "+5511999999999", db_conn, limite=2)
    assert len(historico) == 2
    assert historico[0]["corpo"] == "msg2"
    assert historico[1]["corpo"] == "msg1"


# ── existe_envio_ativo_para_arquivo ─────────────────────────────────────────


def _criar_doc_arquivo(conn, usuario_id: int = 1, pessoa_id: int = 1) -> int:
    conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (?, ?, 'Termo', 'termo', 'x', 'finalizado')",
        (usuario_id, pessoa_id),
    )
    doc_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho) VALUES (?, 'impressao', '/x.pdf')",
        (doc_id,),
    )
    arquivo_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return arquivo_id


def test_existe_envio_ativo_para_arquivo_true_para_pendente(db_conn):
    _seed(db_conn)
    arquivo_id = _criar_doc_arquivo(db_conn)
    repo.enfileirar({"pessoa_id": 1, "doc_arquivo_id": arquivo_id, "numero_destino": "+5511999999999"}, 1, db_conn)
    db_conn.commit()
    assert repo.existe_envio_ativo_para_arquivo(arquivo_id, db_conn) is True


def test_existe_envio_ativo_para_arquivo_false_so_cancelado_ou_falhou(db_conn):
    _seed(db_conn)
    arquivo_id = _criar_doc_arquivo(db_conn)
    mid = repo.enfileirar(
        {"pessoa_id": 1, "doc_arquivo_id": arquivo_id, "numero_destino": "+5511999999999"}, 1, db_conn
    )
    db_conn.commit()
    db_conn.execute("UPDATE mensagem_fila SET status='cancelado' WHERE id=?", (mid,))
    db_conn.commit()
    assert repo.existe_envio_ativo_para_arquivo(arquivo_id, db_conn) is False


def test_existe_envio_ativo_para_arquivo_false_sem_nenhuma_mensagem(db_conn):
    assert repo.existe_envio_ativo_para_arquivo(99999, db_conn) is False


# ── listar_fila_wapp ─────────────────────────────────────────────────────────


def test_listar_fila_wapp_filtro_status(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    _enfileirar(db_conn, status="enviado")
    resultado = repo.listar_fila_wapp("pendente", None, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["status"] == "pendente"


def test_listar_fila_wapp_filtro_pessoa_id(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro', '22222222222', 'o@o.com')")
    db_conn.commit()
    _enfileirar(db_conn, pessoa_id=1)
    _enfileirar(db_conn, pessoa_id=2)
    resultado = repo.listar_fila_wapp(None, 1, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["pessoa_id"] == 1


def test_listar_fila_wapp_paginacao(db_conn):
    _seed(db_conn)
    for _ in range(3):
        _enfileirar(db_conn)
    pagina1 = repo.listar_fila_wapp(None, None, db_conn, offset=0, limit=2)
    pagina2 = repo.listar_fila_wapp(None, None, db_conn, offset=2, limit=2)
    assert len(pagina1) == 2
    assert len(pagina2) == 1


# ── contar_fila / listar_fila_paginada — filtro de período (COALESCE) ────────


def test_contar_e_listar_fila_paginada_filtro_periodo_usa_agendado_para_sem_enviado_em(db_conn):
    _seed(db_conn)
    mid_enviado = _enfileirar(db_conn)
    db_conn.execute("UPDATE mensagem_fila SET enviado_em = '2026-01-01T10:00:00' WHERE id=?", (mid_enviado,))
    mid_pendente = _enfileirar(db_conn)
    db_conn.execute("UPDATE mensagem_fila SET agendado_para = '2026-08-01T10:00:00' WHERE id=?", (mid_pendente,))
    db_conn.commit()
    assert repo.contar_fila(None, [], "2026-07-01", None, db_conn) == 1
    rows = repo.listar_fila_paginada(None, [], "2026-07-01", None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == mid_pendente


def test_contar_e_listar_fila_paginada_filtro_data_fim(db_conn):
    _seed(db_conn)
    mid_enviado = _enfileirar(db_conn)
    db_conn.execute("UPDATE mensagem_fila SET enviado_em = '2026-01-01T10:00:00' WHERE id=?", (mid_enviado,))
    mid_pendente = _enfileirar(db_conn)
    db_conn.execute("UPDATE mensagem_fila SET agendado_para = '2026-08-01T10:00:00' WHERE id=?", (mid_pendente,))
    db_conn.commit()
    assert repo.contar_fila(None, [], None, "2026-02-01", db_conn) == 1
    rows = repo.listar_fila_paginada(None, [], None, "2026-02-01", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == mid_enviado


# ── templates WhatsApp ───────────────────────────────────────────────────────


def _inserir_template(conn, nome, status="APPROVED", finalidade=None, componentes=None):
    comps = json.dumps(componentes or [])
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES (?, ?, 'pt_BR', 'UTILITY', ?, ?, ?)",
        (nome, nome, status, comps, finalidade),
    )
    conn.commit()
    return conn.execute("SELECT id FROM wapp_templates WHERE nome=?", (nome,)).fetchone()["id"]


def test_listar_templates_ordenado_por_nome(db_conn):
    _inserir_template(db_conn, "zebra")
    _inserir_template(db_conn, "alfa")
    resultado = repo.listar_templates(db_conn)
    nomes = [t["nome"] for t in resultado]
    assert nomes == sorted(nomes)


def test_buscar_template_por_finalidade_so_aprovado(db_conn):
    _inserir_template(db_conn, "lembrete_pendente", status="PENDING", finalidade="lembrete_consulta")
    assert repo.buscar_template_por_finalidade("lembrete_consulta", db_conn) is None


def test_buscar_template_por_finalidade_encontra_aprovado(db_conn):
    _inserir_template(db_conn, "confirmacao", status="APPROVED", finalidade="confirmacao_agendamento")
    row = repo.buscar_template_por_finalidade("confirmacao_agendamento", db_conn)
    assert row is not None
    assert row["nome"] == "confirmacao"


def test_listar_templates_aprovados_so_approved(db_conn):
    _inserir_template(db_conn, "aprovado1", status="APPROVED")
    _inserir_template(db_conn, "pendente1", status="PENDING")
    resultado = repo.listar_templates_aprovados(db_conn)
    nomes = [t["nome"] for t in resultado]
    assert "aprovado1" in nomes
    assert "pendente1" not in nomes


def test_buscar_template_aprovado_so_status_aprovado(db_conn):
    _inserir_template(db_conn, "modelo_x", status="PENDING")
    assert repo.buscar_template_aprovado("modelo_x", "pt_BR", db_conn) is None


def test_buscar_template_aprovado_encontra(db_conn):
    _inserir_template(db_conn, "modelo_y", status="APPROVED")
    row = repo.buscar_template_aprovado("modelo_y", "pt_BR", db_conn)
    assert row is not None
    assert row["nome"] == "modelo_y"


def _inserir_template_idioma(conn, nome, idioma):
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes) "
        "VALUES (?, ?, ?, 'UTILITY', 'APPROVED', '[]')",
        (f"{nome}-{idioma}", nome, idioma),
    )
    conn.commit()


def test_buscar_template_aprovado_usa_o_idioma_pedido(db_conn):
    _inserir_template_idioma(db_conn, "modelo_bi", "pt_BR")
    _inserir_template_idioma(db_conn, "modelo_bi", "en_US")
    assert repo.buscar_template_aprovado("modelo_bi", "en_US", db_conn)["idioma"] == "en_US"


def test_buscar_template_aprovado_sem_o_idioma_pedido_prefere_pt_br(db_conn):
    _inserir_template_idioma(db_conn, "modelo_bi", "en_US")
    _inserir_template_idioma(db_conn, "modelo_bi", "pt_BR")
    assert repo.buscar_template_aprovado("modelo_bi", "es_ES", db_conn)["idioma"] == "pt_BR"


def test_buscar_template_aprovado_sem_pt_br_usa_a_ordem_alfabetica(db_conn):
    _inserir_template_idioma(db_conn, "modelo_bi", "es_ES")
    _inserir_template_idioma(db_conn, "modelo_bi", "en_US")
    assert repo.buscar_template_aprovado("modelo_bi", "pt_BR", db_conn)["idioma"] == "en_US"


def test_buscar_template_por_id_encontra_independente_de_status(db_conn):
    tid = _inserir_template(db_conn, "modelo_z", status="REJECTED")
    row = repo.buscar_template_por_id(tid, db_conn)
    assert row is not None
    assert row["status"] == "REJECTED"


def test_buscar_template_por_id_inexistente_retorna_none(db_conn):
    assert repo.buscar_template_por_id(99999, db_conn) is None


def test_atualizar_finalidade_template_seta_valor(db_conn):
    tid = _inserir_template(db_conn, "modelo_w")
    repo.atualizar_finalidade_template(tid, "envio_documento", db_conn)
    db_conn.commit()
    row = repo.buscar_template_por_id(tid, db_conn)
    assert row["finalidade"] == "envio_documento"


def test_atualizar_finalidade_template_string_vazia_grava_none(db_conn):
    tid = _inserir_template(db_conn, "modelo_v", finalidade="mensagem_livre")
    repo.atualizar_finalidade_template(tid, "", db_conn)
    db_conn.commit()
    row = repo.buscar_template_por_id(tid, db_conn)
    assert row["finalidade"] is None


# ── opt-in/opt-out (lacunas) ─────────────────────────────────────────────────


def test_buscar_optin_por_pessoa_ordenado_desc(db_conn):
    _seed(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, criado_em) "
        "VALUES (1, '+5511111111111', 1, 'manual', '2026-01-01T00:00:00')"
    )
    db_conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, criado_em) "
        "VALUES (1, '+5511222222222', 1, 'manual', '2026-02-01T00:00:00')"
    )
    db_conn.commit()
    resultado = repo.buscar_optin_por_pessoa(1, db_conn)
    assert len(resultado) == 2
    assert resultado[0]["numero_telefone"] == "+5511222222222"


def test_buscar_optin_status_encontra_e_retorna_dict(db_conn):
    _seed(db_conn)
    _criar_optin(db_conn, 1, 1)
    resultado = repo.buscar_optin_status(1, "+5511999990001", db_conn)
    assert isinstance(resultado, dict)
    assert resultado["optin"] == 1


def test_buscar_optin_status_none_quando_inexistente(db_conn):
    assert repo.buscar_optin_status(999, "+5511000000000", db_conn) is None


def test_listar_optin_ordenado_por_nome(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Zebra', '22222222222', 'z@z.com')")
    db_conn.commit()
    _criar_optin(db_conn, 1, 1)
    _criar_optin(db_conn, 2, 1)
    resultado = repo.listar_optin(db_conn)
    nomes = [o["pessoa_nome"] for o in resultado]
    assert nomes == sorted(nomes)


def test_contar_e_listar_optin_paginada_filtro_busca_por_nome(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Zebra', '22222222222', 'z@z.com')")
    db_conn.commit()
    _criar_optin(db_conn, 1, 1)
    _criar_optin(db_conn, 2, 1)
    assert repo.contar_optin_paginada("Pac", None, db_conn) == 1
    resultado = repo.listar_optin_paginada("Pac", None, 0, 10, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "Pac"


def test_contar_e_listar_optin_paginada_filtro_busca_por_numero(db_conn):
    _seed(db_conn)
    _criar_optin(db_conn, 1, 1)
    numero = f"+551199999{1:04d}"
    assert repo.contar_optin_paginada(numero, None, db_conn) == 1
    resultado = repo.listar_optin_paginada(numero, None, 0, 10, db_conn)
    assert len(resultado) == 1


# ── audit log ────────────────────────────────────────────────────────────────


def _criar_audit_log(conn, acao="envio", pessoa_id=None, mensagem_fila_id=None, criado_em=None):
    if criado_em:
        conn.execute(
            "INSERT INTO wapp_audit_log (acao, pessoa_id, mensagem_fila_id, criado_em) VALUES (?, ?, ?, ?)",
            (acao, pessoa_id, mensagem_fila_id, criado_em),
        )
    else:
        conn.execute(
            "INSERT INTO wapp_audit_log (acao, pessoa_id, mensagem_fila_id) VALUES (?, ?, ?)",
            (acao, pessoa_id, mensagem_fila_id),
        )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_contar_e_listar_audit_log_sem_filtro(db_conn):
    _criar_audit_log(db_conn, acao="envio")
    _criar_audit_log(db_conn, acao="falha")
    assert repo.contar_audit_log(None, None, None, db_conn) == 2
    assert len(repo.listar_audit_log_paginado(None, None, None, 0, 10, db_conn)) == 2


def test_contar_e_listar_audit_log_filtro_acao(db_conn):
    _criar_audit_log(db_conn, acao="envio")
    _criar_audit_log(db_conn, acao="falha")
    assert repo.contar_audit_log("falha", None, None, db_conn) == 1
    resultado = repo.listar_audit_log_paginado("falha", None, None, 0, 10, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["acao"] == "falha"


def test_contar_e_listar_audit_log_filtro_data_inicio(db_conn):
    _criar_audit_log(db_conn, criado_em="2026-01-01T00:00:00")
    _criar_audit_log(db_conn, criado_em="2026-08-01T00:00:00")
    assert repo.contar_audit_log(None, "2026-07-01", None, db_conn) == 1


def test_contar_e_listar_audit_log_filtro_data_fim(db_conn):
    _criar_audit_log(db_conn, criado_em="2026-01-01T00:00:00")
    _criar_audit_log(db_conn, criado_em="2026-08-01T00:00:00")
    assert repo.contar_audit_log(None, None, "2026-07-01", db_conn) == 1


def test_contar_e_listar_audit_log_filtro_mensagem_fila_id(db_conn):
    _seed(db_conn)
    mid = _enfileirar(db_conn)
    _criar_audit_log(db_conn, mensagem_fila_id=mid)
    _criar_audit_log(db_conn, mensagem_fila_id=None)
    assert repo.contar_audit_log(None, None, None, db_conn, mensagem_fila_id=mid) == 1
    resultado = repo.listar_audit_log_paginado(None, None, None, 0, 10, db_conn, mensagem_fila_id=mid)
    assert len(resultado) == 1
    assert resultado[0]["mensagem_fila_id"] == mid


def test_listar_audit_log_paginado_paginacao_e_ordenacao(db_conn):
    _criar_audit_log(db_conn, criado_em="2026-01-01T00:00:00")
    _criar_audit_log(db_conn, criado_em="2026-02-01T00:00:00")
    _criar_audit_log(db_conn, criado_em="2026-03-01T00:00:00")
    pagina1 = repo.listar_audit_log_paginado(None, None, None, 0, 2, db_conn)
    pagina2 = repo.listar_audit_log_paginado(None, None, None, 2, 2, db_conn)
    assert len(pagina1) == 2
    assert len(pagina2) == 1
    datas = [r["criado_em"] for r in pagina1 + pagina2]
    assert datas == sorted(datas, reverse=True)


# ── mensagens recebidas (lacunas) ────────────────────────────────────────────


def _inserir_recebida_offset(conn, numero, offset_horas):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado, criado_em) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0', 0, datetime('now', ?))",
        (f"wamid-offset-{numero}-{offset_horas}", numero, f"{offset_horas} hours"),
    )
    conn.commit()


def test_contar_e_listar_mensagens_recebidas_sem_filtro(db_conn):
    _inserir_recebida(db_conn, "5511900000003")
    _inserir_recebida(db_conn, "5511900000004")
    assert repo.contar_mensagens_recebidas(None, None, db_conn) == 2
    assert len(repo.listar_mensagens_recebidas_paginada(None, None, 0, 10, db_conn)) == 2


def test_contar_e_listar_mensagens_recebidas_filtro_data_inicio(db_conn):
    _inserir_recebida(db_conn, "5511900000005", criado_em="2026-01-01T00:00:00")
    _inserir_recebida(db_conn, "5511900000006", criado_em="2026-08-01T00:00:00")
    assert repo.contar_mensagens_recebidas("2026-07-01", None, db_conn) == 1


def test_contar_e_listar_mensagens_recebidas_filtro_data_fim(db_conn):
    _inserir_recebida(db_conn, "5511900000007", criado_em="2026-01-01T00:00:00")
    _inserir_recebida(db_conn, "5511900000008", criado_em="2026-08-01T00:00:00")
    assert repo.contar_mensagens_recebidas(None, "2026-07-01", db_conn) == 1


def test_listar_mensagens_recebidas_paginada_paginacao(db_conn):
    for i in range(3):
        _inserir_recebida(db_conn, f"551190000001{i}", criado_em=f"2026-01-0{i + 1}T00:00:00")
    pagina1 = repo.listar_mensagens_recebidas_paginada(None, None, 0, 2, db_conn)
    pagina2 = repo.listar_mensagens_recebidas_paginada(None, None, 2, 2, db_conn)
    assert len(pagina1) == 2
    assert len(pagina2) == 1


def test_listar_mensagens_recebidas_paginada_dentro_da_janela(db_conn):
    _inserir_recebida_offset(db_conn, "5511900000101", -1)
    resultado = repo.listar_mensagens_recebidas_paginada(None, None, 0, 10, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["dentro_da_janela"] == 1


def test_listar_mensagens_recebidas_paginada_fora_da_janela(db_conn):
    _inserir_recebida_offset(db_conn, "5511900000102", -25)
    resultado = repo.listar_mensagens_recebidas_paginada(None, None, 0, 10, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["dentro_da_janela"] == 0


# ── painel (contar_por_status) ───────────────────────────────────────────────


def test_contar_por_status_sem_filtro_inclui_zerados(db_conn):
    _seed(db_conn)
    _enfileirar(db_conn, status="pendente")
    _enfileirar(db_conn, status="pendente")
    resultado = repo.contar_por_status(None, None, db_conn)
    assert resultado == {"pendente": 2, "processando": 0, "enviado": 0, "falhou": 0, "cancelado": 0}


def test_contar_por_status_filtro_periodo_usa_agendado_para(db_conn):
    _seed(db_conn)
    mid_dentro = _enfileirar(db_conn, status="pendente")
    db_conn.execute("UPDATE mensagem_fila SET agendado_para='2026-07-15T10:00:00' WHERE id=?", (mid_dentro,))
    mid_fora = _enfileirar(db_conn, status="pendente")
    db_conn.execute("UPDATE mensagem_fila SET agendado_para='2026-01-01T10:00:00' WHERE id=?", (mid_fora,))
    db_conn.commit()
    resultado = repo.contar_por_status("2026-07-01", "2026-07-31", db_conn)
    assert resultado["pendente"] == 1


# Dia 29/10/2026 de Brasília = de 2026-10-29 03:00:00 a 2026-10-30 02:59:59 em UTC.
_BORDA_29_10_UTC = [
    ("2026-10-29 02:59:59", False),
    ("2026-10-29 03:00:00", True),
    ("2026-10-30 01:10:00", True),
    ("2026-10-30 02:59:59", True),
    ("2026-10-30 03:00:00", False),
]


def test_filtro_periodo_audit_log_le_o_dia_de_brasilia_sobre_criado_em_utc(db_conn):
    for criado_em, _ in _BORDA_29_10_UTC:
        _criar_audit_log(db_conn, criado_em=criado_em)
    esperados = {c for c, dentro in _BORDA_29_10_UTC if dentro}
    assert repo.contar_audit_log(None, "2026-10-29", "2026-10-29", db_conn) == 3
    rows = repo.listar_audit_log_paginado(None, "2026-10-29", "2026-10-29", 0, 10, db_conn)
    assert {r["criado_em"] for r in rows} == esperados


def test_filtro_periodo_mensagens_recebidas_le_o_dia_de_brasilia_sobre_criado_em_utc(db_conn):
    for i, (criado_em, _) in enumerate(_BORDA_29_10_UTC):
        _inserir_recebida(db_conn, f"551190000009{i}", criado_em=criado_em)
    esperados = {c for c, dentro in _BORDA_29_10_UTC if dentro}
    assert repo.contar_mensagens_recebidas("2026-10-29", "2026-10-29", db_conn) == 3
    rows = repo.listar_mensagens_recebidas_paginada("2026-10-29", "2026-10-29", 0, 10, db_conn)
    assert {r["criado_em"] for r in rows} == esperados


def test_filtro_periodo_fila_le_enviado_em_utc_no_dia_de_brasilia(db_conn):
    _seed(db_conn)
    ids = {}
    for enviado_em in ("2026-10-29 02:00:00", "2026-10-30 01:10:00", "2026-10-30 02:59:59"):
        mid = _enfileirar(db_conn)
        db_conn.execute("UPDATE mensagem_fila SET enviado_em = ? WHERE id = ?", (enviado_em, mid))
        ids[enviado_em] = mid
    pendente = _enfileirar(db_conn)
    db_conn.execute("UPDATE mensagem_fila SET agendado_para = '2026-10-29T22:00:00' WHERE id = ?", (pendente,))
    db_conn.commit()
    esperados = {ids["2026-10-30 01:10:00"], ids["2026-10-30 02:59:59"], pendente}
    assert repo.contar_fila(None, [], "2026-10-29", "2026-10-29", db_conn) == 3
    rows = repo.listar_fila_paginada(None, [], "2026-10-29", "2026-10-29", 0, 10, db_conn)
    assert {r["id"] for r in rows} == esperados
