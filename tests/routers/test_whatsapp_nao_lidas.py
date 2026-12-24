def _recebida(db, wamid, de_numero, pessoa_id=None):
    db.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero, pessoa_id),
    )
    db.commit()


def _nao_lidas(db):
    return db.execute("SELECT COUNT(*) FROM wapp_mensagens_recebidas WHERE lida_em IS NULL").fetchone()[0]


def _abrir(client):
    return client.post("/mensageria/chat/conversa", data={"numero": "+5511977776666"})


def test_abrir_a_conversa_marca_como_lidas_e_avisa_a_tela(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = _abrir(client_autenticado)
    assert resp.status_code == 200
    assert _nao_lidas(db_conn_com_dados) == 0
    assert resp.headers.get("HX-Trigger") == "chatLido"


def test_abrir_conversa_ja_lida_nao_avisa_a_tela(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    _abrir(client_autenticado)
    resp = _abrir(client_autenticado)
    assert resp.status_code == 200
    assert "HX-Trigger" not in resp.headers


def test_lista_de_conversas_destaca_as_nao_lidas(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    _recebida(db_conn_com_dados, "w2", "+5511977776666")
    resp = client_autenticado.get("/mensageria/chat/buscar")
    assert resp.status_code == 200
    assert "chat-item-nao-lida" in resp.text
    assert 'class="badge badge-success">2</span>' in resp.text


def test_painel_da_conversa_so_atualiza_sozinho_com_o_drawer_aberto(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = _abrir(client_autenticado)
    assert 'data-poll-visivel="30s" data-poll-so-drawer-aberto' in resp.text


def test_contador_global_mostra_o_total_de_nao_lidas(client_autenticado, db_conn_com_dados):
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    _recebida(db_conn_com_dados, "w2", "+5511966665555")
    resp = client_autenticado.get("/mensageria/chat/nao-lidas")
    assert resp.status_code == 200
    assert '<span class="badge badge-success sb-wapp-badge">2</span>' in resp.text


def test_contador_global_vazio_sem_nao_lidas(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat/nao-lidas")
    assert resp.status_code == 200
    assert "sb-wapp-badge" not in resp.text


def test_contador_global_bloqueado_para_profissional(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-wapp@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/mensageria/chat/nao-lidas")
    assert resp.status_code == 403


def test_botao_whatsapp_do_menu_busca_o_contador(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila")
    assert resp.status_code == 200
    assert 'hx-get="/mensageria/chat/nao-lidas"' in resp.text


_CONFIG_META = {"wapp_token": "tok-teste", "wapp_phone_id": "phone-teste"}


def _simular_meta(monkeypatch, chamadas, config=_CONFIG_META, erro=None):
    async def _marcar(wamid, cfg):
        chamadas.append((wamid, cfg))
        if erro:
            raise erro

    monkeypatch.setattr("app.services.whatsapp_config.obter_ativa", lambda conn: config)
    monkeypatch.setattr("app.whatsapp.api_client.marcar_como_lida", _marcar, raising=False)


def test_abrir_a_conversa_confirma_a_leitura_na_meta_pela_ultima_recebida(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    _recebida(db_conn_com_dados, "w2", "+5511977776666")
    resp = _abrir(client_autenticado)
    assert resp.status_code == 200
    assert chamadas == [("w2", _CONFIG_META)]


def test_abrir_de_novo_a_conversa_ja_lida_nao_chama_a_meta(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas)
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    _abrir(client_autenticado)
    _abrir(client_autenticado)
    assert chamadas == [("w1", _CONFIG_META)]


def test_falha_da_meta_nao_impede_abrir_a_conversa(client_autenticado, db_conn_com_dados, monkeypatch):
    from app.whatsapp.exceptions import WappError

    chamadas = []
    _simular_meta(monkeypatch, chamadas, erro=WappError("131009: falha simulada"))
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = _abrir(client_autenticado)
    assert resp.status_code == 200
    assert _nao_lidas(db_conn_com_dados) == 0
    assert resp.headers.get("HX-Trigger") == "chatLido"
    assert chamadas == [("w1", _CONFIG_META)]


def test_sem_whatsapp_configurado_nao_chama_a_meta(client_autenticado, db_conn_com_dados, monkeypatch):
    chamadas = []
    _simular_meta(monkeypatch, chamadas, config=None)
    _recebida(db_conn_com_dados, "w1", "+5511977776666")
    resp = _abrir(client_autenticado)
    assert resp.status_code == 200
    assert _nao_lidas(db_conn_com_dados) == 0
    assert chamadas == []
