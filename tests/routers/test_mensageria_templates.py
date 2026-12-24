from urllib.parse import unquote

from app.whatsapp.exceptions import WappError


def test_get_templates_retorna_html(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_templates_buscar_retorna_partial(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/buscar")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_post_sincronizar_templates_retorna_json(client_autenticado, monkeypatch):
    async def _fake_sincronizar(conn, desvinculados=None):
        return 0

    monkeypatch.setattr("app.whatsapp.templates_sync.sincronizar", _fake_sincronizar)
    resp = client_autenticado.post("/whatsapp/templates/sincronizar")
    assert resp.status_code == 200
    data = resp.json()
    assert "sincronizados" in data
    assert unquote(resp.headers["X-Toast-Success"]) == "Nenhum modelo novo para sincronizar."
    assert "X-Toast-Warning" not in resp.headers


def test_post_sincronizar_templates_toast_com_contagem(client_autenticado, monkeypatch):
    async def _fake_sincronizar(conn, desvinculados=None):
        return 3

    monkeypatch.setattr("app.whatsapp.templates_sync.sincronizar", _fake_sincronizar)
    resp = client_autenticado.post("/whatsapp/templates/sincronizar")
    assert resp.status_code == 200
    assert unquote(resp.headers["X-Toast-Success"]) == "3 modelo(s) sincronizado(s) da Meta."


def test_post_sincronizar_templates_dispara_evento_htmx(client_autenticado, monkeypatch):
    async def _fake_sincronizar(conn, desvinculados=None):
        return 2

    monkeypatch.setattr("app.whatsapp.templates_sync.sincronizar", _fake_sincronizar)
    resp = client_autenticado.post("/whatsapp/templates/sincronizar")
    assert resp.status_code == 200
    assert resp.headers.get("HX-Trigger") == "templatesSincronizados"


def test_post_sincronizar_templates_avisa_modelo_desvinculado(client_autenticado, monkeypatch):
    async def _fake_sincronizar(conn, desvinculados=None):
        if desvinculados is not None:
            desvinculados.append("tpl_doc (Envio de Documento sem Aceite)")
        return 1

    monkeypatch.setattr("app.whatsapp.templates_sync.sincronizar", _fake_sincronizar)
    resp = client_autenticado.post("/whatsapp/templates/sincronizar")
    assert resp.status_code == 200
    assert unquote(resp.headers["X-Toast-Success"]) == "1 modelo(s) sincronizado(s) da Meta."
    aviso = unquote(resp.headers.get("X-Toast-Warning", ""))
    assert "tpl_doc (Envio de Documento sem Aceite)" in aviso
    assert "vincule de novo" in aviso


def test_get_templates_lista_escuta_evento_de_sincronizacao(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/")
    assert resp.status_code == 200
    assert 'hx-trigger="load, templatesSincronizados from:body"' in resp.text


_CONFIG_EXCLUSAO = {"wapp_token": "tok-teste", "wapp_waba_id": "waba-teste", "wapp_phone_id": "phone-teste"}


def _inserir_tpl_exclusao(conn, nome, finalidade=None):
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', '[]', ?)",
        (f"meta-{nome}", nome, finalidade),
    )
    conn.commit()
    return conn.execute("SELECT id FROM wapp_templates WHERE nome = ?", (nome,)).fetchone()["id"]


def _existe_tpl(conn, tpl_id):
    return conn.execute("SELECT 1 FROM wapp_templates WHERE id = ?", (tpl_id,)).fetchone() is not None


def _simular_meta(monkeypatch, chamadas, erro=None):
    async def _excluir(nome, hsm_id, config):
        chamadas.append((nome, hsm_id, config["wapp_waba_id"]))
        if erro is not None:
            raise erro

    monkeypatch.setattr("app.services.whatsapp_config.obter_ativa", lambda conn: _CONFIG_EXCLUSAO)
    monkeypatch.setattr("app.whatsapp.api_client.excluir_template", _excluir)


def _entrar_como_colaborador(client, conn, email):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(conn, "colaborador", email)
    client.cookies.set("qion_session", criar_cookie_sessao(uid))


def test_lista_templates_admin_ve_excluir_so_sem_finalidade(client_autenticado, db_conn_com_dados):
    livre = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_livre")
    vinculado = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_vinculado", "mensagem_livre")
    resp = client_autenticado.get("/mensageria/templates/buscar")
    assert resp.status_code == 200
    assert f'data-excluir-url="/mensageria/templates/{livre}/excluir"' in resp.text
    assert f'data-excluir-url="/mensageria/templates/{vinculado}/excluir"' not in resp.text


def test_lista_templates_colaborador_nao_ve_excluir(client_autenticado, db_conn_com_dados):
    _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_colab")
    _entrar_como_colaborador(client_autenticado, db_conn_com_dados, "colab-tpl-lista@teste.com")
    resp = client_autenticado.get("/mensageria/templates/buscar")
    assert resp.status_code == 200
    assert 'data-action="open-excluir-template"' not in resp.text


def test_pagina_templates_tem_modal_e_script_de_exclusao(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/")
    assert resp.status_code == 200
    assert 'id="modal-excluir-template"' in resp.text
    assert "/static/js/pages/mensageria-templates.js" in resp.text


def test_excluir_template_apaga_na_meta_e_no_qion_com_auditoria(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_ok")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert chamadas == [("tpl_exc_ok", "meta-tpl_exc_ok", "waba-teste")]
    assert "excluído na Meta e no QiON" in resp.text
    assert f'id="template-row-{tpl_id}"' not in resp.text
    assert not _existe_tpl(db_conn_com_dados, tpl_id)
    log = db_conn_com_dados.execute(
        "SELECT acao, usuario_id FROM log_auditoria WHERE entidade = 'wapp_templates' AND entidade_id = ?",
        (tpl_id,),
    ).fetchone()
    assert (log["acao"], log["usuario_id"]) == ("DELETE", 1)


def test_excluir_template_com_finalidade_nao_chama_a_meta(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_fin", "lembrete_consulta")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert chamadas == []
    assert "vinculado a uma finalidade" in resp.text
    assert _existe_tpl(db_conn_com_dados, tpl_id)


def test_excluir_template_com_mensagem_pendente_nao_chama_a_meta(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_pend")
    db_conn_com_dados.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, tipo, template_nome, status) "
        "VALUES (1, 'teste', 'template', 'tpl_exc_pend', 'pendente')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert chamadas == []
    assert "mensagens pendentes" in resp.text
    assert _existe_tpl(db_conn_com_dados, tpl_id)


def test_excluir_template_recusado_pela_meta_mantem_a_linha(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas, WappError("100: falha simulada"))
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_erro")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert len(chamadas) == 1
    assert "A Meta recusou a exclusão" in resp.text
    assert f'id="template-row-{tpl_id}"' in resp.text
    assert _existe_tpl(db_conn_com_dados, tpl_id)


def test_excluir_template_colaborador_recebe_403(client_autenticado, db_conn_com_dados):
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_403")
    _entrar_como_colaborador(client_autenticado, db_conn_com_dados, "colab-tpl-exc@teste.com")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 403
    assert _existe_tpl(db_conn_com_dados, tpl_id)


# Item 3.54: excluir também devolve a lista inteira para #templates-lista.
def test_excluir_template_recusado_devolve_lista_e_alerta(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas, WappError("100: falha simulada"))
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_lista_erro")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#templates-lista"
    assert resp.headers.get("HX-Reswap") == "innerHTML"
    assert not resp.text.lstrip().startswith("<tr")
    assert "A Meta recusou a exclusão" in resp.text
    assert f'id="template-row-{tpl_id}"' in resp.text


def test_excluir_template_ok_devolve_lista_sem_a_linha(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    fica = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_lista_fica")
    tpl_id = _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_lista_sai")
    resp = client_autenticado.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert resp.headers.get("HX-Retarget") == "#templates-lista"
    assert resp.headers.get("HX-Reswap") == "innerHTML"
    assert "excluído na Meta e no QiON" in resp.text
    assert f'id="template-row-{fica}"' in resp.text
    assert f'id="template-row-{tpl_id}"' not in resp.text


def test_botao_excluir_aponta_para_a_lista(client_autenticado, db_conn_com_dados):
    _inserir_tpl_exclusao(db_conn_com_dados, "tpl_exc_lista_alvo")
    resp = client_autenticado.get("/mensageria/templates/buscar")
    assert resp.status_code == 200
    assert 'data-alvo="#templates-lista"' in resp.text
    assert 'data-alvo="#template-row-' not in resp.text


# Item 3.53: as telas chamam os modelos da Meta de "Modelos", não de "Templates".
def test_telas_chamam_de_modelos(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/")
    assert resp.status_code == 200
    assert "Modelos WhatsApp" in resp.text
    assert "Templates WhatsApp" not in resp.text
    assert "Excluir modelo" in resp.text
    fila = client_autenticado.get("/mensageria/fila/")
    assert fila.status_code == 200
    assert '<a href="/mensageria/templates/" class="btn btn-ghost">Modelos</a>' in fila.text


# Item 3.55: os textos restantes das telas de modelos e do WhatsApp também dizem "modelo".
def test_textos_restantes_chamam_de_modelos(client_autenticado):
    resp = client_autenticado.get("/mensageria/templates/buscar")
    assert resp.status_code == 200
    assert "Nenhum modelo sincronizado" in resp.text
    assert "importar os modelos" in resp.text
    assert "template" not in resp.text.lower()
    wapp = client_autenticado.get("/whatsapp")
    assert wapp.status_code == 200
    assert "Sincronizar modelos" in wapp.text
    assert "Sincronizar templates" not in wapp.text


# ── item 1.30: o que foi conferido antes da chamada à Meta é conferido de novo na transação ──


def _excluir_com_outro_pedido_na_meta(client, conn, monkeypatch, sql):
    import app.whatsapp.api_client as api_client

    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    tpl_id = _inserir_tpl_exclusao(conn, "tpl_exc_meio")
    simulado = api_client.excluir_template

    async def excluir_e_outro_pedido(nome, hsm_id, config):
        await simulado(nome, hsm_id, config)
        conn.execute(sql)
        conn.commit()

    monkeypatch.setattr(api_client, "excluir_template", excluir_e_outro_pedido)
    resp = client.post(f"/mensageria/templates/{tpl_id}/excluir")
    assert resp.status_code == 200
    assert chamadas == [("tpl_exc_meio", "meta-tpl_exc_meio", "waba-teste")]
    assert "foi apagado no WhatsApp" in resp.text
    assert _existe_tpl(conn, tpl_id)
    total = conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'wapp_templates' AND entidade_id = ?", (tpl_id,)
    ).fetchone()[0]
    assert total == 0


def test_excluir_template_com_mensagem_na_fila_durante_a_meta_mantem_a_linha(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    sql = (
        "INSERT INTO mensagem_fila (usuario_id, corpo, tipo, template_nome, status) "
        "VALUES (1, 'teste', 'template', 'tpl_exc_meio', 'pendente')"
    )
    _excluir_com_outro_pedido_na_meta(client_autenticado, db_conn_com_dados, monkeypatch, sql)


def test_excluir_template_com_finalidade_vinculada_durante_a_meta_mantem_a_linha(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    sql = "UPDATE wapp_templates SET finalidade = 'mensagem_livre' WHERE nome = 'tpl_exc_meio'"
    _excluir_com_outro_pedido_na_meta(client_autenticado, db_conn_com_dados, monkeypatch, sql)
