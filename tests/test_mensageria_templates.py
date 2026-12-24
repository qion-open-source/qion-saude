"""
Testes de integração para as rotas de templates WhatsApp.
"""

import json


def _inserir_template(conn, nome, status="APPROVED", componentes=None):
    comps = json.dumps(componentes or [])
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes)
        VALUES (?, ?, 'pt_BR', 'UTILITY', ?, ?)
        """,
        (nome, nome, status, comps),
    )
    conn.commit()


class TestTemplatesRoutes:
    def test_pagina_templates_retorna_200(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/templates/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    def test_buscar_templates_retorna_200(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]


class TestTemplatesParamsForm:
    def test_template_aprovado_com_variaveis_retorna_inputs(self, client_autenticado, db_conn_com_dados):
        _inserir_template(
            db_conn_com_dados,
            "lembrete_consulta",
            componentes=[{"type": "BODY", "text": "Olá {{1}}, sua consulta é em {{2}}."}],
        )
        resp = client_autenticado.get("/mensageria/templates/lembrete_consulta/params-form")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        assert 'name="param_body_1"' in resp.text
        assert 'name="param_body_2"' in resp.text
        assert 'name="template_idioma"' in resp.text

    def test_params_form_inclui_body_text(self, client_autenticado, db_conn_com_dados):
        _inserir_template(
            db_conn_com_dados,
            "tpl_body_text",
            componentes=[{"type": "BODY", "text": "Olá {{1}}, confirmado."}],
        )
        resp = client_autenticado.get("/mensageria/templates/tpl_body_text/params-form")
        assert resp.status_code == 200
        assert "tpl-body-text" in resp.text
        assert "Olá" in resp.text

    def test_template_aprovado_sem_variaveis_retorna_mensagem_informativa(self, client_autenticado, db_conn_com_dados):
        _inserir_template(
            db_conn_com_dados,
            "aviso_simples",
            componentes=[{"type": "BODY", "text": "Sua consulta foi confirmada."}],
        )
        resp = client_autenticado.get("/mensageria/templates/aviso_simples/params-form")
        assert resp.status_code == 200
        assert 'name="param_body_' not in resp.text
        assert 'name="template_idioma"' in resp.text

    def test_template_inexistente_retorna_404(self, client_autenticado):
        resp = client_autenticado.get("/mensageria/templates/nao_existe/params-form")
        assert resp.status_code == 404

    def test_template_nao_aprovado_retorna_404(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "pendente_tpl", status="PENDING")
        resp = client_autenticado.get("/mensageria/templates/pendente_tpl/params-form")
        assert resp.status_code == 404


_BODY_4_VARS = [{"type": "BODY", "text": "Olá {{1}}, {{2}} com {{3}} em {{4}}."}]
_BODY_2_VARS = [{"type": "BODY", "text": "Olá {{1}}, sua senha é {{2}}."}]
_BODY_1_VAR = [{"type": "BODY", "text": "Seu código de verificação é {{1}}."}]


class TestTemplatesFinalidade:
    def test_atualizar_finalidade_retorna_linha_html(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_finalidade", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_finalidade'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    def test_select_lista_as_8_finalidades_com_template(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_labels", componentes=_BODY_4_VARS)
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert "Envio de Confirmação do Agendamento" in resp.text
        assert "Envio de Lembrete de Atendimento" in resp.text
        assert "Envio de Documento sem Aceite" in resp.text
        assert "Envio de Documento com Aceite" in resp.text
        assert "Envio de Mensagem com Texto Livre" in resp.text
        assert "Envio de Nova Senha" in resp.text
        assert "Envio de Convite para Usuário" in resp.text
        assert "Recuperação de Senha" in resp.text
        assert "Envio de Resposta na Janela de 24 horas da Meta" not in resp.text

    def test_contrato_divergente_retorna_200_com_alerta_e_nao_grava(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_poucas_vars", componentes=_BODY_2_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_poucas_vars'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert 'hx-swap-oob="innerHTML"' in resp.text
        assert "alert-error" in resp.text
        assert "tpl_poucas_vars" in resp.text
        assert "2 variáveis" in resp.text
        assert "exige 4" in resp.text
        assert f'id="template-row-{row["id"]}"' in resp.text
        depois = db_conn_com_dados.execute(
            "SELECT finalidade FROM wapp_templates WHERE id = ?", (row["id"],)
        ).fetchone()
        assert depois["finalidade"] is None

    def test_contrato_divergente_com_accept_json_mantem_422(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_poucas_vars_json", componentes=_BODY_2_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_poucas_vars_json'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
            headers={"Accept": "application/json"},
        )
        assert resp.status_code == 422
        assert "exige 4" in resp.json()["erro"]

    def test_finalidade_sem_template_e_rejeitada(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_resposta", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_resposta'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "mensagem_resposta"},
        )
        assert resp.status_code == 200
        assert "alert-error" in resp.text

    def test_template_nao_aprovado_retorna_200_com_alerta_ao_vincular_finalidade(
        self, client_autenticado, db_conn_com_dados
    ):
        _inserir_template(db_conn_com_dados, "tpl_pendente_fin", status="PENDING", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_pendente_fin'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert "alert-error" in resp.text

    def test_template_nao_aprovado_com_accept_json_mantem_422(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_pendente_json", status="PENDING", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_pendente_json'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
            headers={"Accept": "application/json"},
        )
        assert resp.status_code == 422

    def test_template_inexistente_retorna_200_com_alerta_sem_linha(self, client_autenticado, db_conn_com_dados):
        resp = client_autenticado.post(
            "/mensageria/templates/999999/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert "alert-error" in resp.text
        assert 'id="template-row-999999"' not in resp.text

    def test_template_inexistente_com_accept_json_mantem_404(self, client_autenticado, db_conn_com_dados):
        resp = client_autenticado.post(
            "/mensageria/templates/999999/finalidade",
            data={"finalidade": "lembrete_consulta"},
            headers={"Accept": "application/json"},
        )
        assert resp.status_code == 404

    def test_sucesso_limpa_alerta_de_erro_anterior(self, client_autenticado, db_conn_com_dados):
        # Item 4.15: a finalidade enviar_nova_senha exige o botão "Copiar código" no modelo.
        botao = {"type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código"}
        comps = [*_BODY_1_VAR, {"type": "BUTTONS", "buttons": [botao]}]
        _inserir_template(db_conn_com_dados, "tpl_poucas_vars_2", componentes=comps)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_poucas_vars_2'").fetchone()
        resp_erro = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert "alert-error" in resp_erro.text

        resp_sucesso = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "enviar_nova_senha"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert resp_sucesso.status_code == 200
        assert "alert-error" not in resp_sucesso.text

    def test_desvincular_finalidade_retorna_200_sem_alerta(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_desvincular", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_desvincular'").fetchone()
        client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": ""},
        )
        assert resp.status_code == 200
        assert "alert-error" not in resp.text
        depois = db_conn_com_dados.execute(
            "SELECT finalidade FROM wapp_templates WHERE id = ?", (row["id"],)
        ).fetchone()
        assert depois["finalidade"] is None

    def test_conflito_de_finalidade_retorna_200_com_alerta_oob_e_linha_atual(
        self, client_autenticado, db_conn_com_dados
    ):
        _inserir_template(db_conn_com_dados, "tpl_ja_vinculado", componentes=_BODY_4_VARS)
        _inserir_template(db_conn_com_dados, "tpl_conflitante", componentes=_BODY_4_VARS)
        ja_vinculado = db_conn_com_dados.execute(
            "SELECT id FROM wapp_templates WHERE nome = 'tpl_ja_vinculado'"
        ).fetchone()
        conflitante = db_conn_com_dados.execute(
            "SELECT id FROM wapp_templates WHERE nome = 'tpl_conflitante'"
        ).fetchone()
        client_autenticado.post(
            f"/mensageria/templates/{ja_vinculado['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        resp = client_autenticado.post(
            f"/mensageria/templates/{conflitante['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert 'hx-swap-oob="innerHTML"' in resp.text
        assert "tpl_ja_vinculado" in resp.text
        assert "Já existe um modelo configurado" in resp.text
        # A linha retornada reflete o estado real do banco: finalidade não foi alterada
        assert f'id="template-row-{conflitante["id"]}"' in resp.text
        row_depois = db_conn_com_dados.execute(
            "SELECT finalidade FROM wapp_templates WHERE id = ?", (conflitante["id"],)
        ).fetchone()
        assert row_depois["finalidade"] is None

    def test_conflito_de_finalidade_com_accept_json_mantem_409(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_json_a", componentes=_BODY_4_VARS)
        _inserir_template(db_conn_com_dados, "tpl_json_b", componentes=_BODY_4_VARS)
        tpl_a = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_json_a'").fetchone()
        tpl_b = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_json_b'").fetchone()
        client_autenticado.post(
            f"/mensageria/templates/{tpl_a['id']}/finalidade",
            data={"finalidade": "confirmacao_agendamento"},
        )
        resp = client_autenticado.post(
            f"/mensageria/templates/{tpl_b['id']}/finalidade",
            data={"finalidade": "confirmacao_agendamento"},
            headers={"Accept": "application/json"},
        )
        assert resp.status_code == 409
        assert resp.json()["erro"]


class TestUiPreventivaVariaveis:
    def test_coluna_variaveis_exibe_contagem_do_body(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_hello_world", componentes=[{"type": "BODY", "text": "Hello World"}])
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert "<th>Variáveis</th>" in resp.text or "Variáveis" in resp.text

    def test_opcoes_incompativeis_vem_desabilitadas_com_sufixo(self, client_autenticado, db_conn_com_dados):
        # 0 variáveis: incompatível com todas as 8 finalidades (mínimo exigido é 1).
        _inserir_template(db_conn_com_dados, "tpl_zero_vars", componentes=[{"type": "BODY", "text": "Sem variáveis."}])
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert "disabled" in resp.text
        assert "(exige 4 variáveis)" in resp.text
        assert "(exige 3 variáveis)" in resp.text
        assert "(exige 1 variável)" in resp.text
        assert "Nenhuma finalidade compatível" in resp.text

    def test_opcao_nenhuma_permanece_sempre_habilitada(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_zero_vars_2", componentes=[{"type": "BODY", "text": "x"}])
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        # a opção "(nenhuma)" nunca recebe o atributo disabled
        idx = resp.text.index("(nenhuma)")
        trecho_opcao = resp.text[max(0, idx - 120) : idx]
        assert "disabled" not in trecho_opcao.split("<option")[-1]

    def test_finalidade_ja_vinculada_permanece_habilitada_mesmo_incompativel(
        self, client_autenticado, db_conn_com_dados
    ):
        _inserir_template(db_conn_com_dados, "tpl_4vars_vincula", componentes=_BODY_4_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_4vars_vincula'").fetchone()
        client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        # Simula resync do Meta que reduz o template para 2 variáveis, ficando
        # incompatível com a finalidade já vinculada (lembrete_consulta exige 4).
        db_conn_com_dados.execute(
            "UPDATE wapp_templates SET componentes = ? WHERE id = ?",
            (json.dumps(_BODY_2_VARS), row["id"]),
        )
        db_conn_com_dados.commit()
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        # A opção selecionada (lembrete_consulta) continua presente e habilitada
        # para permitir desvincular, mesmo com a contagem agora divergente.
        idx = resp.text.index('value="lembrete_consulta"')
        trecho_opcao = resp.text[idx : idx + 200]
        assert "selected" in trecho_opcao
        assert "disabled" not in trecho_opcao.split("</option>")[0]

    def test_template_com_contagem_compativel_nao_mostra_nota_de_incompatibilidade(
        self, client_autenticado, db_conn_com_dados
    ):
        _inserir_template(db_conn_com_dados, "tpl_compativel", componentes=_BODY_4_VARS)
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert "Nenhuma finalidade compatível" not in resp.text


class TestTemplatesRespostaListaInteira:
    # Item 3.54: resposta iniciada por <tr> perdia o alerta OOB no htmx 1.9.12 ("Salvando…" parado).
    def test_vincular_finalidade_devolve_lista_inteira(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_lista_a", componentes=_BODY_4_VARS)
        _inserir_template(db_conn_com_dados, "tpl_lista_b", componentes=_BODY_4_VARS)
        a = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_lista_a'").fetchone()
        b = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_lista_b'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{a['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("HX-Retarget") == "#templates-lista"
        assert resp.headers.get("HX-Reswap") == "innerHTML"
        assert not resp.text.lstrip().startswith("<tr")
        assert 'class="table-wrapper"' in resp.text
        assert f'id="template-row-{a["id"]}"' in resp.text
        assert f'id="template-row-{b["id"]}"' in resp.text
        assert '<div id="templates-alertas" hx-swap-oob="innerHTML">' in resp.text

    def test_vincular_finalidade_com_erro_devolve_lista_e_alerta(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_lista_erro", componentes=_BODY_2_VARS)
        row = db_conn_com_dados.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_lista_erro'").fetchone()
        resp = client_autenticado.post(
            f"/mensageria/templates/{row['id']}/finalidade",
            data={"finalidade": "lembrete_consulta"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("HX-Retarget") == "#templates-lista"
        assert resp.headers.get("HX-Reswap") == "innerHTML"
        assert not resp.text.lstrip().startswith("<tr")
        assert "alert-error" in resp.text
        assert f'id="template-row-{row["id"]}"' in resp.text

    def test_select_da_linha_aponta_para_a_lista(self, client_autenticado, db_conn_com_dados):
        _inserir_template(db_conn_com_dados, "tpl_lista_alvo", componentes=_BODY_4_VARS)
        resp = client_autenticado.get("/mensageria/templates/buscar")
        assert resp.status_code == 200
        assert 'hx-target="#templates-lista"' in resp.text
        assert 'hx-target="#template-row-' not in resp.text
