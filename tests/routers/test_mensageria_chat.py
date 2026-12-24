"""Testes de router para /mensageria/chat/* — interface WhatsApp Web (Lote 3)."""

from app.sync.paths_frozen import pasta_quion


def _seed_template_mensagem_livre(db):
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} - {{3}} - {{4}}"}]', 'mensagem_livre')
        """
    )
    db.commit()


def _conceder_optin(db, pessoa_id=2, numero="+5511999999999"):
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 1, 'manual')",
        (pessoa_id, numero),
    )
    db.commit()


def _inserir_recebida(db, de_numero="5511999999999", pessoa_id=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0', 0)",
        (f"wamid-{de_numero}", de_numero, pessoa_id),
    )
    db.commit()


def _set_telefone_pessoa2(db, numero="+5511999999999"):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (numero,))
    db.commit()


def _inserir_saida(db, pessoa_id=2, numero="+5511999999999", status="enviado"):
    db.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, numero_destino, status, enviado_em) "
        "VALUES (1, ?, 'Mensagem enviada', ?, ?, CURRENT_TIMESTAMP)",
        (pessoa_id, numero, status),
    )
    db.commit()


# ── GET /chat ────────────────────────────────────────────────────────────────


def test_chat_index_sem_conversas_mostra_estado_vazio(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "Nenhuma conversa ainda" in resp.text


def test_chat_index_com_conversas_nao_preseleciona_nenhuma(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "Paciente Teste" in resp.text
    assert "Selecione uma conversa para visualizar o histórico de mensagens." in resp.text
    assert 'id="chat-thread"' not in resp.text


def test_chat_drawer_com_conversas_nao_preseleciona_nenhuma(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/drawer")
    assert resp.status_code == 200
    assert "Selecione uma conversa para visualizar o histórico de mensagens." in resp.text
    assert 'id="chat-thread"' not in resp.text


def test_chat_index_nao_carrega_mais_scripts_de_pagina_proprios(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "/static/js/pages/mensageria-chat.js" not in resp.text
    assert "/static/js/pages/mensageria-fila-form.js" not in resp.text
    assert "/static/js/modules/chat-painel.js" in resp.text


# ── D7 — atualização automática a cada 30s ──────────────────────────────────


def test_chat_index_lista_contatos_tem_auto_refresh(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert 'data-poll-visivel="30s"' in resp.text
    assert "[name='page_size']" in resp.text


def test_chat_busca_input_inclui_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert 'id="chat-contato-busca"' in resp.text
    assert "[name='page_size']" in resp.text


def test_chat_conversa_painel_tem_auto_refresh(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'data-poll-visivel="30s"' in resp.text
    assert 'hx-target="#chat-painel"' not in resp.text


def test_chat_conversa_painel_autorefresh_tem_marcador_proprio(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'id="chat-painel-autorefresh"' in resp.text


# ── GET /chat/buscar ─────────────────────────────────────────────────────────


def test_chat_buscar_retorna_partial(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_chat_buscar_filtra_por_nome(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511000000009")
    _inserir_recebida(db_conn_com_dados, "5511999999999", pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar", params={"q": "Paciente"})
    assert resp.status_code == 200
    assert resp.text.count('id="chat-item-') == 1
    assert "Paciente Teste" in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_chat_buscar_sem_page_size_usa_default_10_nesta_tela(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511999999995", pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert '<option value="10" selected>10</option>' in resp.text


def test_chat_buscar_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511999999994", pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_chat_buscar_select_tamanho_tem_primeiro_visivel(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert 'data-primeiro-visivel="1"' in resp.text
    assert "hx-vals='{\"page\": 1}'" not in resp.text


def test_chat_buscar_primeiro_visivel_com_offset_desalinhado(client_autenticado, db_conn_com_dados):
    # 13 conversas -- offset real do registro 6 (=5) nao e multiplo de 10 (novo page_size).
    # data-primeiro-visivel deve refletir o offset real (6), nao a pagina derivada (1 -> mostraria 1).
    for i in range(13):
        _inserir_recebida(db_conn_com_dados, de_numero=f"551100000{i:04d}")
    resp = client_autenticado.get("/mensageria/chat/buscar?page_size=10&primeiro_registro=6")
    assert resp.status_code == 200
    assert 'data-primeiro-visivel="6"' in resp.text


def test_chat_index_sem_cookie_usa_default_10(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511999999993", pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat")
    assert '<option value="10" selected>10</option>' in resp.text


def test_chat_drawer_sem_cookie_usa_default_10(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511999999992", pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/drawer")
    assert '<option value="10" selected>10</option>' in resp.text


# ── GET /chat/conversa ───────────────────────────────────────────────────────


def test_chat_conversa_pessoa_conhecida(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "Paciente Teste" in resp.text


def test_chat_conversa_numero_desconhecido(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, "5511000000001")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"numero": "+5511000000001"})
    assert resp.status_code == 200


def test_chat_conversa_sem_parametros_404(client_autenticado):
    resp = client_autenticado.post("/mensageria/chat/conversa")
    assert resp.status_code == 404


def test_chat_conversa_pessoa_sem_telefone_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 404


def test_chat_conversa_janela_aberta_habilita_rodape(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'id="form-chat-responder"' in resp.text
    assert 'id="chat-corpo-fechado"' not in resp.text


def test_chat_responder_form_inclui_page_size_no_hx_include(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert 'id="form-chat-responder"' in resp.text
    assert "[name='page_size']" in resp.text


def test_chat_conversa_janela_fechada_desabilita_rodape(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert 'id="form-chat-responder"' not in resp.text
    assert "Nova mensagem" in resp.text
    assert "fa-pen-to-square" in resp.text


# ── POST /chat/responder ─────────────────────────────────────────────────────


def test_chat_responder_dentro_da_janela_enfileira_e_retorna_bolha(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "2", "numero_destino": "+5511999999999", "corpo": "Olá!"},
    )
    assert resp.status_code == 200
    assert "chat-bubble" in resp.text
    assert "Olá!" in resp.text
    # JS distingue sucesso de alerta (ambos 200) via este header — Lote 6.
    assert resp.headers.get("HX-Trigger") == "chatMensagemEnviada"
    row = db_conn_com_dados.execute("SELECT finalidade, corpo FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    assert row["finalidade"] == "mensagem_resposta"
    assert row["corpo"] == "Olá!"


def test_chat_responder_preserva_page_size_selecionado_no_oob(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "2", "numero_destino": "+5511999999999", "corpo": "Olá!", "page_size": "20"},
    )
    assert resp.status_code == 200
    assert '<option value="20" selected>20</option>' in resp.text


def test_chat_responder_fora_da_janela_retorna_200_com_alerta(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "2", "numero_destino": "+5511999999999", "corpo": "Olá!"},
    )
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert "janela de 24 horas" in resp.text
    assert "HX-Trigger" not in resp.headers
    total = db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0]
    assert total == 0


# ── GET /chat/nova-mensagem ──────────────────────────────────────────────────


def test_chat_nova_mensagem_form_retorna_200(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/nova-mensagem")
    assert resp.status_code == 200
    assert 'id="form-msg"' in resp.text
    assert "data-validate-resp" in resp.text
    assert "data-resp-hint" in resp.text


def test_chat_nova_mensagem_form_msg_nao_propaga_hx_disabled_elt_para_campos_de_busca(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/nova-mensagem")
    assert resp.status_code == 200
    assert 'hx-disinherit="hx-disabled-elt"' in resp.text


def test_chat_nova_mensagem_form_inclui_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/nova-mensagem")
    assert resp.status_code == 200
    assert 'id="form-msg"' in resp.text
    assert "[name='page_size']" in resp.text


def test_chat_nova_mensagem_form_com_prefill_mostra_optin_widget(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/nova-mensagem/abrir", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "Paciente Teste" in resp.text
    assert "Consentimento do WhatsApp" in resp.text


# ── POST /chat/nova-mensagem ─────────────────────────────────────────────────


def test_chat_nova_mensagem_post_sem_template_bloqueia_200(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert "Nenhum modelo aprovado vinculado" in resp.text
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_chat_nova_mensagem_post_sem_optin_bloqueia_200(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert "consentimento" in resp.text
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_chat_nova_mensagem_post_erro_retarget_para_corpo_do_modal(client_autenticado, db_conn_com_dados):
    # ValueError do service (sem template) re-renderiza o modal DENTRO de
    # #modal-nova-mensagem-corpo — sem HX-Retarget o swap cairia no #chat-painel
    # atrás do overlay ainda aberto, onde o usuário nunca veria o erro.
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert resp.headers.get("HX-Reswap") == "innerHTML"
    assert "alert-error" in resp.text


def test_chat_nova_mensagem_post_completo_enfileira_e_retarget_painel(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    _conceder_optin(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Conteúdo do operador", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#chat-painel"
    assert resp.headers.get("HX-Reswap") == "innerHTML"
    assert 'id="chat-lista-contatos"' in resp.text
    row = db_conn_com_dados.execute("SELECT tipo, finalidade FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    assert row["tipo"] == "template"
    assert row["finalidade"] == "mensagem_livre"


def test_chat_nova_mensagem_post_preserva_page_size_selecionado_no_oob(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    _conceder_optin(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={
            "numero_destino": "+5511999999999",
            "corpo": "Conteúdo do operador",
            "pessoa_id": "2",
            "page_size": "20",
        },
    )
    assert resp.status_code == 200
    assert '<option value="20" selected>20</option>' in resp.text


# ── GET /chat/drawer ─────────────────────────────────────────────────────────


def test_chat_drawer_retorna_partial_sem_chrome_de_pagina(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/drawer")
    assert resp.status_code == 200
    assert "<html" not in resp.text
    assert "chat-drawer-header" in resp.text


# ── Minimizar em vez de Voltar (achados 3, 6) ───────────────────────────────


def test_chat_index_tem_botao_minimizar_em_vez_de_voltar(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert 'id="btn-chat-minimizar"' in resp.text
    assert "fa-down-left-and-up-right-to-center" in resp.text
    assert "← Voltar" not in resp.text


def test_chat_index_link_fila_tecnica_com_rotulo_correto(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert '<a href="/mensageria/fila" class="btn btn-ghost chat-fila-link">Fila técnica</a>' in resp.text


# ── mensageria.css global (achado 3) ────────────────────────────────────────


def test_base_html_carrega_mensageria_css_globalmente(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert "/static/css/mensageria.css" in resp.text


def test_chat_badge_de_status_usa_classe_status_colorida(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_saida(db_conn_com_dados, status="falhou")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert 'class="status-badge status-falhou"' in resp.text


# ── Bolha de status falhado (achado 4, D3) ──────────────────────────────────


def test_chat_bolha_de_mensagem_falhada_tem_classe_propria(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_saida(db_conn_com_dados, status="falhou")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "chat-bubble-falhou" in resp.text


def test_chat_bolha_de_mensagem_enviada_nao_tem_classe_falhou(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_saida(db_conn_com_dados, status="enviado")
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "chat-bubble-falhou" not in resp.text


# ── Acessibilidade de teclado no item de conversa (achado 5) ────────────────


def test_chat_item_de_conversa_e_operavel_por_teclado(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert 'role="button"' in resp.text
    assert 'tabindex="0"' in resp.text
    assert 'hx-trigger="click, teclaAtivar" data-tecla-ativar' in resp.text


# ── Tooltip do fechar + indicador de busca (achados 6, 7, D2) ───────────────


def test_chat_drawer_botao_fechar_tem_tooltip(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/drawer")
    assert resp.status_code == 200
    assert 'title="Fechar mensagens"' in resp.text


def test_chat_busca_tem_indicador_de_carregamento(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert 'hx-indicator="#chat-busca-indicador"' in resp.text
    assert 'id="chat-busca-indicador"' in resp.text
    assert 'class="htmx-indicator"' in resp.text


# ── Rodapé fechado sem redundância de texto (achado 8) ──────────────────────

# ── Paginação compacta da lista de conversas (achado 1, D1) ─────────────────


def test_chat_lista_usa_paginacao_compacta_sem_texto_mostrando(client_autenticado, db_conn_com_dados):
    for i in range(11):
        _inserir_recebida(db_conn_com_dados, de_numero=f"551190000{i:04d}")
    resp = client_autenticado.get("/mensageria/chat/buscar?page_size=10")
    assert resp.status_code == 200
    assert "chat-paginacao" in resp.text
    assert "1 / 2" in resp.text
    assert "Mostrando" not in resp.text


# ── Botão "Nova mensagem" de primeira classe no rodapé fechado (achado 2, D3) ─


def test_chat_rodape_fechado_botao_nova_mensagem_preserva_parametros(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "fa-pen-to-square" in resp.text
    assert 'hx-post="/mensageria/chat/nova-mensagem/abrir"' in resp.text
    assert '"pessoa_id": 2}' in resp.text


def test_chat_rodape_fechado_nao_repete_frase_da_janela_24h(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post("/mensageria/chat/conversa", data={"pessoa_id": 2})
    assert resp.status_code == 200
    assert "Fora da janela de atendimento de 24 horas." in resp.text
    assert "Fora da janela de 24 horas da Meta" not in resp.text
    assert 'placeholder="Mensagem desabilitada"' in resp.text


# ── itens 3.10 e 3.11 do painel WhatsApp ─────────────────────────────────────


def test_chat_responder_numero_sem_o_nono_digito_enfileira_como_veio(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, de_numero="+553184294661")
    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"numero_destino": "+553184294661", "corpo": "Bom dia!"},
    )
    assert resp.status_code == 200
    assert "inválido" not in resp.text
    row = db_conn_com_dados.execute("SELECT numero_destino, finalidade FROM mensagem_fila").fetchone()
    assert row is not None
    assert row["numero_destino"] == "+553184294661"
    assert row["finalidade"] == "mensagem_resposta"


def test_chat_nova_mensagem_numero_invalido_mostra_erro_sem_prefixo(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "123", "corpo": "Oi", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert "Número inválido" in resp.text
    assert "Value error" not in resp.text


def test_chat_nova_mensagem_sem_pessoa_pede_a_pessoa(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Oi"},
    )
    assert resp.status_code == 200
    assert "Selecione a pessoa" in resp.text
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_chat_nova_mensagem_com_optin_de_telefone_formatado_enfileira(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    _set_telefone_pessoa2(db_conn_com_dados, "(31) 98429-4661")
    client_autenticado.post(
        "/pessoas/2/optin", data={"numero": "(31) 98429-4661", "nome": "Paciente Teste", "inline": "1"}
    )
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "(31) 98429-4661", "corpo": "Teste de envio", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert "sem consentimento" not in resp.text
    row = db_conn_com_dados.execute("SELECT numero_destino FROM mensagem_fila").fetchone()
    assert row is not None
    assert row["numero_destino"] == "+5531984294661"


def test_chat_nova_mensagem_erro_mantem_a_pessoa_escolhida(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert 'id="pessoa-id" value="2"' in resp.text
    assert "Consentimento do WhatsApp" in resp.text


def test_chat_lista_mostra_rotulo_da_recebida_sem_texto(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-audio', '+5511977776666', 'audio', '{}', '0')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "[Áudio]" in resp.text


# ── mídia recebida (item 3.44) ───────────────────────────────────────────────

_NUMERO_MIDIA = "+5511977776666"


def _inserir_midia(db, wamid, tipo="audio", situacao="baixada", mime="audio/ogg", nome=None, caminho="x.ogg", **extra):
    relativo = f"uploads_wapp/2026-11/{caminho}" if caminho and not caminho.startswith("..") else caminho
    if situacao == "baixada" and caminho and not caminho.startswith(".."):
        arquivo = pasta_quion() / relativo
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_bytes(b"0123456789")
    cur = db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, "
        "midia_id, midia_mime, midia_nome, midia_situacao, midia_caminho) "
        "VALUES (?, ?, ?, ?, '{}', '0', 'id-meta', ?, ?, ?, ?)",
        (wamid, _NUMERO_MIDIA, tipo, extra.get("legenda"), mime, nome, situacao, relativo if caminho else None),
    )
    db.commit()
    return cur.lastrowid


def _conversa_midia(client):
    return client.post("/mensageria/chat/conversa", data={"numero": _NUMERO_MIDIA})


def test_chat_midia_baixada_abre_na_pagina_com_cabecalhos_seguros(client_autenticado, db_conn_com_dados):
    rid = _inserir_midia(db_conn_com_dados, "w-m1")
    resp = client_autenticado.get(f"/mensageria/chat/midia/{rid}")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/ogg"
    assert resp.headers["content-disposition"].startswith("inline")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["cache-control"] == "private, no-store"
    assert resp.content == b"0123456789"


def test_chat_midia_com_baixar_vai_como_anexo_com_o_nome(client_autenticado, db_conn_com_dados):
    rid = _inserir_midia(
        db_conn_com_dados, "w-m2", tipo="document", mime="application/pdf", nome="exame.pdf", caminho="d.pdf"
    )
    resp = client_autenticado.get(f"/mensageria/chat/midia/{rid}", params={"baixar": "1"})
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment")
    assert "exame.pdf" in resp.headers["content-disposition"]


def test_chat_midia_aceita_range_com_206(client_autenticado, db_conn_com_dados):
    rid = _inserir_midia(db_conn_com_dados, "w-m3")
    resp = client_autenticado.get(f"/mensageria/chat/midia/{rid}", headers={"Range": "bytes=0-1"})
    assert resp.status_code == 206
    assert resp.content == b"01"


def test_chat_midia_de_tipo_fora_da_lista_segura_sempre_vai_como_download(client_autenticado, db_conn_com_dados):
    rid = _inserir_midia(db_conn_com_dados, "w-m4", tipo="document", mime="text/html", caminho="pagina.bin")
    resp = client_autenticado.get(f"/mensageria/chat/midia/{rid}")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/octet-stream"
    assert resp.headers["content-disposition"].startswith("attachment")


def test_chat_midia_pendente_inexistente_ou_sem_arquivo_responde_404(client_autenticado, db_conn_com_dados):
    pendente = _inserir_midia(db_conn_com_dados, "w-m5", situacao="pendente", caminho=None)
    sem_arquivo = _inserir_midia(db_conn_com_dados, "w-m6")
    (pasta_quion() / "uploads_wapp" / "2026-11" / "x.ogg").unlink()
    assert client_autenticado.get(f"/mensageria/chat/midia/{pendente}").status_code == 404
    assert client_autenticado.get("/mensageria/chat/midia/99999").status_code == 404
    assert client_autenticado.get(f"/mensageria/chat/midia/{sem_arquivo}").status_code == 404


def test_chat_midia_com_caminho_fora_da_pasta_de_midias_responde_404(client_autenticado, db_conn_com_dados):
    (pasta_quion() / "qion.db").write_bytes(b"segredo")
    rid = _inserir_midia(db_conn_com_dados, "w-m7", caminho="../qion.db")
    resp = client_autenticado.get(f"/mensageria/chat/midia/{rid}")
    assert resp.status_code == 404
    assert b"segredo" not in resp.content


def test_chat_midia_papel_profissional_recebe_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    rid = _inserir_midia(db_conn_com_dados, "w-m8")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-midia@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get(f"/mensageria/chat/midia/{rid}").status_code == 403


def test_chat_conversa_mostra_tocador_e_link_baixar_do_audio_baixado(client_autenticado, db_conn_com_dados):
    rid = _inserir_midia(db_conn_com_dados, "w-m9")
    html = _conversa_midia(client_autenticado).text
    assert "<audio" in html
    assert f"/mensageria/chat/midia/{rid}" in html
    assert f"/mensageria/chat/midia/{rid}?baixar=1" in html
    assert "[Áudio]" not in html


def test_chat_conversa_mostra_miniatura_da_imagem_com_legenda(client_autenticado, db_conn_com_dados):
    _inserir_midia(db_conn_com_dados, "w-m10", tipo="image", mime="image/jpeg", caminho="f.jpg", legenda="Olha a foto")
    html = _conversa_midia(client_autenticado).text
    assert "<img" in html
    assert 'target="_blank"' in html
    assert "Olha a foto" in html


def test_chat_conversa_mostra_o_nome_do_documento_no_link(client_autenticado, db_conn_com_dados):
    _inserir_midia(
        db_conn_com_dados, "w-m11", tipo="document", mime="application/pdf", nome="exame.pdf", caminho="d.pdf"
    )
    html = _conversa_midia(client_autenticado).text
    assert "exame.pdf" in html
    assert "<audio" not in html


def test_chat_conversa_pendente_e_expirada_mostram_o_aviso(client_autenticado, db_conn_com_dados):
    _inserir_midia(db_conn_com_dados, "w-m12", situacao="pendente", caminho=None)
    _inserir_midia(db_conn_com_dados, "w-m13", situacao="expirada", caminho=None)
    html = _conversa_midia(client_autenticado).text
    assert "Baixando o arquivo…" in html
    assert "Arquivo indisponível: o WhatsApp só guarda por 7 dias" in html
    assert "[Áudio]" in html
    assert "<audio" not in html


def test_form_chat_campo_de_profissional_nao_se_chama_q(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/nova-mensagem")
    assert resp.status_code == 200
    assert 'name="q_profissional"' in resp.text
    assert resp.text.count('name="q"') == 1


def test_chat_responder_com_cadastro_mesclado_e_recusado(client_autenticado, db_conn_com_dados):
    _set_telefone_pessoa2(db_conn_com_dados)
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    fica = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db_conn_com_dados.commit()
    antes = db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0]

    resp = client_autenticado.post(
        "/mensageria/chat/responder",
        data={"pessoa_id": "2", "numero_destino": "+5511999999999", "corpo": "Olá!"},
    )

    assert resp.status_code == 200
    assert "foi mesclado com outro" in resp.text
    assert resp.headers.get("HX-Trigger") is None
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == antes


# Item 3.47 do painel Achados de Uso: abrir a conversa pela lista não leva a busca nem o page_size.
def test_item_da_lista_nao_herda_o_include_da_busca(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert resp.text.count('id="chat-item-') == 1
    assert resp.text.count('hx-include="unset"') == 1


def test_lista_do_chat_segue_com_a_busca_e_o_page_size(client_autenticado, db_conn_com_dados):
    _inserir_recebida(db_conn_com_dados, pessoa_id=2)
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "hx-include=\"#chat-contato-busca, [name='page_size']\"" in resp.text
