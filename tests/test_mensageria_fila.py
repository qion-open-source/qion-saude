"""
Testes de integração para as rotas da fila de mensagens.
"""

import json


def _inserir_mensagem(conn, **kwargs):
    dados = {
        "usuario_id": 1,
        "numero_destino": "+5511999999999",
        "tipo": "texto",
        "corpo": "Mensagem de teste",
        "status": "pendente",
        "cancelado_em": None,
        "doc_arquivo_id": None,
        "template_nome": None,
        "template_params": "{}",
        "agendado_para": "2099-01-01T00:00:00",
        **kwargs,
    }
    cursor = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, numero_destino, tipo, corpo, status, cancelado_em,
             doc_arquivo_id, template_nome, template_params, agendado_para)
        VALUES (:usuario_id, :numero_destino, :tipo, :corpo, :status, :cancelado_em,
                :doc_arquivo_id, :template_nome, :template_params, :agendado_para)
        """,
        dados,
    )
    conn.commit()
    return cursor.lastrowid


def _seed_template_mensagem_livre(conn, componentes=None):
    comps = componentes or [{"type": "BODY", "text": "Olá {{1}}, {{2}} — {{3}} — {{4}}"}]
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED', ?, 'mensagem_livre')
        """,
        (json.dumps(comps),),
    )
    # D4 — mensagem_livre exige opt-in ativo (hard-block síncrono); pessoa_id=2
    # é "Paciente Teste" da fixture db_conn_com_dados, usada por estes testes.
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511999999999', 1, 'manual')"
    )
    conn.commit()


class TestFilaNovaMensagem:
    def test_criar_mensagem_livre_redireciona(self, client_autenticado, db_conn_com_dados):
        _seed_template_mensagem_livre(db_conn_com_dados)
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "corpo": "Mensagem de teste.",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 303

    def test_criar_mensagem_livre_monta_template_com_conteudo_na_variavel_2(
        self, client_autenticado, db_conn_com_dados
    ):
        _seed_template_mensagem_livre(db_conn_com_dados)
        client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "corpo": "Conteúdo digitado pelo operador",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        row = db_conn_com_dados.execute(
            "SELECT tipo, template_nome, template_params, finalidade FROM mensagem_fila ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row["tipo"] == "template"
        assert row["template_nome"] == "tpl_mensagem_livre"
        assert row["finalidade"] == "mensagem_livre"
        params = json.loads(row["template_params"])
        body = next(c for c in params["componentes"] if c["type"] == "body")
        assert body["parameters"][1]["text"] == "Conteúdo digitado pelo operador"

    def test_sem_optin_mensagem_livre_bloqueia_com_422(self, client_autenticado, db_conn_com_dados):
        # D4 — hard-block síncrono de opt-in também se aplica ao fluxo existente
        # de /mensageria/fila/nova (finalidade padrão mensagem_livre), não só ao chat.
        db_conn_com_dados.execute(
            """
            INSERT INTO wapp_templates
                (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
            VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                    '[{"type": "BODY", "text": "Ola {{1}}, {{2}} - {{3}} - {{4}}"}]', 'mensagem_livre')
            """
        )
        db_conn_com_dados.commit()
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "corpo": "Mensagem de teste.",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 422
        assert "consentimento" in resp.text

    def test_sem_template_mensagem_livre_configurado_bloqueia_com_422(self, client_autenticado):
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "corpo": "Mensagem de teste.",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 422

    def test_numero_destino_obrigatorio_retorna_422(self, client_autenticado, db_conn_com_dados):
        _seed_template_mensagem_livre(db_conn_com_dados)
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={"corpo": "Teste", "pessoa_id": "2"},
            follow_redirects=False,
        )
        assert resp.status_code == 422


class TestFilaDetalhe:
    def test_detalhe_retorna_200(self, client_autenticado, db_conn_com_dados):
        msg_id = _inserir_mensagem(db_conn_com_dados)
        resp = client_autenticado.get(f"/mensageria/fila/{msg_id}/ver")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    def test_detalhe_exibe_cancelado_em(self, client_autenticado, db_conn_com_dados):
        msg_id = _inserir_mensagem(
            db_conn_com_dados,
            status="cancelado",
            cancelado_em="2026-01-01T10:00:00",
        )
        resp = client_autenticado.get(f"/mensageria/fila/{msg_id}/ver")
        assert resp.status_code == 200
        assert "Cancelado em" in resp.text


class TestFilaNovaApenas:
    def test_nova_form_mostra_finalidade_mensagem_livre_fixa(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/fila/nova")
        assert resp.status_code == 200
        assert "Envio de Mensagem com Texto Livre" in resp.text
        assert 'name="finalidade" value="mensagem_livre"' in resp.text

    def test_nova_form_sem_template_configurado_mostra_alerta_e_desabilita_envio(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/fila/nova")
        assert resp.status_code == 200
        assert "Nenhum modelo aprovado vinculado" in resp.text
        assert "disabled" in resp.text

    def test_nova_form_com_template_configurado_nao_mostra_alerta(self, client_autenticado, db_conn_com_dados):
        _seed_template_mensagem_livre(db_conn_com_dados)
        resp = client_autenticado.get("/mensageria/fila/nova")
        assert resp.status_code == 200
        assert "Nenhum modelo aprovado vinculado" not in resp.text

    def test_nova_form_com_mensagem_recebida_id_mostra_finalidade_resposta(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/fila/nova?mensagem_recebida_id=1")
        assert resp.status_code == 200
        assert "Envio de Resposta na Janela de 24 horas da Meta" in resp.text
        assert 'name="finalidade" value="mensagem_resposta"' in resp.text


class TestPreservacaoPagina:
    def test_ver_passa_ret_page_no_contexto(self, client_autenticado, db_conn_com_dados):
        msg_id = _inserir_mensagem(db_conn_com_dados)
        resp = client_autenticado.get(f"/mensageria/fila/{msg_id}/ver?ret_page=3")
        assert resp.status_code == 200
        assert "page=3" in resp.text

    def test_editar_post_redireciona_para_lista_com_ret_page(self, client_autenticado, db_conn_com_dados):
        msg_id = _inserir_mensagem(db_conn_com_dados)
        resp = client_autenticado.post(
            f"/mensageria/fila/{msg_id}/editar",
            data={"agendado_para": "2099-06-01T10:00", "ret_page": "2"},
            follow_redirects=False,
        )
        assert resp.status_code == 303
        location = resp.headers["location"]
        assert location.startswith("/mensageria/fila?")
        assert "page=2" in location
        assert f"_anchor=msg-row-{msg_id}" in location


class TestAuditLogFiltro:
    def test_filtro_por_mensagem_fila_id_retorna_200(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/audit-log/?mensagem_fila_id=999")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]


class TestOptinInline:
    def test_optin_widget_inline_sem_botoes_fechar(self, client_autenticado, db_conn_com_dados):
        db_conn_com_dados.execute(
            """
            INSERT INTO pessoas (nome_completo, data_nascimento, sexo, cpf, telefone)
            VALUES ('Teste Inline', '1990-01-01', 'M', NULL, '+5511999990000')
            """
        )
        db_conn_com_dados.commit()
        row = db_conn_com_dados.execute("SELECT id FROM pessoas WHERE nome_completo = 'Teste Inline'").fetchone()
        resp = client_autenticado.get(f"/pessoas/{row['id']}/optin-widget?inline=true")
        assert resp.status_code == 200
        assert "data-modal-close" not in resp.text

    def test_optin_widget_sem_inline_tem_botoes_fechar(self, client_autenticado, db_conn_com_dados):
        db_conn_com_dados.execute(
            """
            INSERT INTO pessoas (nome_completo, data_nascimento, sexo, cpf, telefone)
            VALUES ('Teste Modal', '1990-01-01', 'M', NULL, '+5511999990001')
            """
        )
        db_conn_com_dados.commit()
        row = db_conn_com_dados.execute("SELECT id FROM pessoas WHERE nome_completo = 'Teste Modal'").fetchone()
        resp = client_autenticado.get(f"/pessoas/{row['id']}/optin-widget")
        assert resp.status_code == 200
        assert 'data-modal-close="modal-optin"' in resp.text


class TestPrefillNovaForm:
    def test_nova_form_com_mensagem_recebida_passa_o_numero_dela(self, client_autenticado, db_conn_com_dados):
        db_conn_com_dados.execute(
            "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, "
            "timestamp_wapp) VALUES ('w-prefill', '+5511999999999', 'text', 'Oi', '{}', '0')"
        )
        db_conn_com_dados.commit()
        rid = db_conn_com_dados.execute("SELECT MAX(id) FROM wapp_mensagens_recebidas").fetchone()[0]
        resp = client_autenticado.get(f"/mensageria/fila/nova?mensagem_recebida_id={rid}")
        assert resp.status_code == 200
        assert "+5511999999999" in resp.text

    def test_nova_form_sem_prefill_retorna_200(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/fila/nova")
        assert resp.status_code == 200


class TestFusoHorario:
    def test_nova_form_possui_atributo_min(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/fila/nova")
        assert resp.status_code == 200
        assert 'min="' in resp.text


class TestPreviewMensagem:
    def test_detalhe_template_exibe_mensagem_preview_interpolado(self, client_autenticado, db_conn_com_dados):
        db_conn_com_dados.execute(
            """
            INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes)
            VALUES ('t1', 'tpl_preview', 'pt_BR', 'UTILITY', 'APPROVED',
                    '[{"type":"BODY","text":"Olá {{1}}, consulta em {{2}}."}]')
            """
        )
        db_conn_com_dados.commit()
        import json as _json

        params = _json.dumps(
            {
                "idioma": "pt_BR",
                "componentes": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": "Maria"},
                            {"type": "text", "text": "10/07"},
                        ],
                    }
                ],
            }
        )
        msg_id = _inserir_mensagem(
            db_conn_com_dados,
            tipo="template",
            corpo="",
            template_nome="tpl_preview",
            template_params=params,
        )
        resp = client_autenticado.get(f"/mensageria/fila/{msg_id}/ver")
        assert resp.status_code == 200
        assert "Maria" in resp.text
        assert "10/07" in resp.text
        assert "Olá" in resp.text


def _inserir_mensagem_recebida_recente(conn, numero="5511999999999"):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0', 0)",
        (f"wamid-{numero}-{conn.execute('SELECT COUNT(*) FROM wapp_mensagens_recebidas').fetchone()[0]}", numero),
    )
    conn.commit()


class TestCorpoObrigatorio:
    def test_mensagem_resposta_sem_corpo_retorna_422(self, client_autenticado, db_conn_com_dados):
        _inserir_mensagem_recebida_recente(db_conn_com_dados)
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "finalidade": "mensagem_resposta",
                "corpo": "",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 422

    def test_mensagem_resposta_dentro_da_janela_redireciona(self, client_autenticado, db_conn_com_dados):
        _inserir_mensagem_recebida_recente(db_conn_com_dados)
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "finalidade": "mensagem_resposta",
                "corpo": "Olá",
                "agendado_para": "",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 303

    def test_mensagem_resposta_fora_da_janela_retorna_422(self, client_autenticado):
        resp = client_autenticado.post(
            "/mensageria/fila/nova",
            data={
                "numero_destino": "+5511999999999",
                "finalidade": "mensagem_resposta",
                "corpo": "Olá",
                "pessoa_id": "2",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 422
        assert "janela de 24 horas" in resp.text
