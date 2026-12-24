from app.whatsapp import audit_log


def test_get_audit_log_retorna_html(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_audit_log_tem_botao_limpar_filtros(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/")
    assert 'data-clear="#audit-acao, #audit-data-inicio, #audit-data-fim"' in resp.text
    assert 'aria-label="Limpar filtros"' in resp.text


def test_get_audit_log_labels_tem_for_e_ids_unicos(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/")
    assert 'for="audit-acao"' in resp.text
    assert 'for="audit-data-inicio"' in resp.text
    assert 'for="audit-data-fim"' in resp.text
    assert resp.text.count('id="audit-acao"') == 1
    assert resp.text.count('id="audit-data-inicio"') == 1
    assert resp.text.count('id="audit-data-fim"') == 1


def test_get_audit_log_buscar_retorna_partial(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/buscar")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_audit_log_paginacao(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/buscar?page=1")
    assert resp.status_code == 200


def test_get_audit_log_filtro_acao(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/buscar?acao=mensagem_enviada")
    assert resp.status_code == 200


# ── Regressão: mensagem_fila_id vazio não deve gerar 422 ─────────────────────


def test_get_audit_log_buscar_mensagem_fila_id_vazio_200(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/buscar?mensagem_fila_id=&acao=&data_inicio=&data_fim=")
    assert resp.status_code == 200


def test_get_audit_log_index_mensagem_fila_id_vazio_200(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/?mensagem_fila_id=")
    assert resp.status_code == 200


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_audit_log_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO wapp_audit_log (acao, detalhe) VALUES ('mensagem_enviada', '{}')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/audit-log/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_audit_log_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO wapp_audit_log (acao, detalhe) VALUES ('mensagem_enviada', '{}')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/audit-log/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


# ── item 19.126: o filtro de ação lista todas as ações gravadas ─────────────


def test_filtro_de_acao_lista_todas_as_acoes_gravadas(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/")
    for acao in audit_log.ACOES:
        assert resp.text.count(f'<option value="{acao}"') == 1, acao


def test_filtro_de_acao_marca_a_acao_escolhida(client_autenticado):
    resp = client_autenticado.get("/mensageria/audit-log/?acao=dados_excluidos_lgpd")
    assert '<option value="dados_excluidos_lgpd" selected>' in resp.text
