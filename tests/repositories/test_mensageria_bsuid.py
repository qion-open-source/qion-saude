from datetime import UTC, datetime, timedelta

from app.repositories import mensageria as repo


def _ha_dias(dias, minutos=0):
    return (datetime.now(UTC) - timedelta(days=dias) + timedelta(minutes=minutos)).strftime("%Y-%m-%d %H:%M:%S")


def _recebida(conn, wamid, de_numero, bsuid=None, perfil_nome=None, criado_em=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, "
        "timestamp_wapp, bsuid, perfil_nome, criado_em) VALUES (?, ?, 'text', ?, '{}', '0', ?, ?, ?)",
        (wamid, de_numero, f"Oi de {wamid}", bsuid, perfil_nome, criado_em or _ha_dias(1)),
    )
    conn.commit()


def _por_chave(conn):
    return {c["chave"]: dict(c) for c in repo.listar_conversas(None, 0, 10, conn)}


def test_duas_pessoas_sem_numero_ficam_em_duas_conversas(db_conn):
    _recebida(db_conn, "w1", "", "US.111", "Ana", _ha_dias(1))
    _recebida(db_conn, "w2", "", "US.222", "Bruno", _ha_dias(1, 5))
    _recebida(db_conn, "w3", "", "US.111", "Ana", _ha_dias(1, 10))
    conversas = _por_chave(db_conn)
    assert set(conversas) == {"u:US.111", "u:US.222"}
    assert conversas["u:US.111"]["perfil_nome"] == "Ana"
    assert conversas["u:US.111"]["nao_lidas"] == 2
    assert conversas["u:US.111"].get("bsuid") == "US.111"
    assert conversas["u:US.222"]["perfil_nome"] == "Bruno"
    assert conversas["u:US.222"]["nao_lidas"] == 1
    assert repo.contar_conversas(None, db_conn) == 2


def test_com_numero_a_conversa_continua_pelo_numero_mesmo_com_bsuid(db_conn):
    _recebida(db_conn, "w1", "+5511977776666", "BR.333", "Maria")
    conversas = _por_chave(db_conn)
    assert set(conversas) == {"n:+5511977776666"}
    assert conversas["n:+5511977776666"].get("bsuid") is None
    assert conversas["n:+5511977776666"]["perfil_nome"] == "Maria"


def test_historico_sem_numero_traz_so_as_mensagens_do_bsuid(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(1))
    _recebida(db_conn, "w2", "", "US.222", criado_em=_ha_dias(1, 5))
    _recebida(db_conn, "w3", "", "US.111", criado_em=_ha_dias(1, 10))
    _recebida(db_conn, "w4", "+5511977776666", "US.111", criado_em=_ha_dias(1, 15))
    historico = repo.buscar_historico_sem_numero("US.111", db_conn)
    assert [h["corpo"] for h in historico] == ["Oi de w3", "Oi de w1"]
    assert {h["direcao"] for h in historico} == {"entrada"}


def test_perfil_nome_sem_numero_e_o_mais_recente_do_bsuid(db_conn):
    _recebida(db_conn, "w1", "", "US.111", "Ana")
    _recebida(db_conn, "w2", "", "US.222", "Bruno")
    _recebida(db_conn, "w3", "", "US.111", "Ana Paula")
    assert repo.buscar_perfil_nome_sem_numero("US.111", db_conn) == "Ana Paula"
    assert repo.buscar_perfil_nome_sem_numero("US.999", db_conn) is None


def test_marcar_lidas_sem_numero_nao_toca_nas_de_outro_bsuid(db_conn):
    _recebida(db_conn, "w1", "", "US.111")
    _recebida(db_conn, "w2", "", "US.222")
    assert repo.marcar_recebidas_sem_numero_lidas("US.111", db_conn) == 1
    lidas = {
        r["wamid"]: r["lida_em"] is not None
        for r in db_conn.execute("SELECT wamid, lida_em FROM wapp_mensagens_recebidas")
    }
    assert lidas == {"w1": True, "w2": False}


def test_wamid_da_ultima_nao_lida_sem_numero_e_so_do_bsuid(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(0))
    _recebida(db_conn, "w2", "", "US.111", criado_em=_ha_dias(0))
    _recebida(db_conn, "w3", "", "US.222", criado_em=_ha_dias(0))
    _recebida(db_conn, "w4", "+5511977776666", "US.111", criado_em=_ha_dias(0))
    assert repo.buscar_wamid_ultima_nao_lida_sem_numero("US.111", db_conn) == "w2"


def test_wamid_sem_numero_ignora_recebida_com_mais_de_30_dias(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(31))
    assert repo.buscar_wamid_ultima_nao_lida_sem_numero("US.111", db_conn) is None


# ── Item 3.28: envio pelo BSUID, janela de 24 h, troca de BSUID e número compartilhado ──


def _usuario(conn):
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Atendente')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@t.com', 'x')")
    conn.commit()


def _resposta_pelo_bsuid(conn, bsuid, corpo="Resposta", status="enviado", enviado_em=None):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, bsuid_destino, finalidade, status, enviado_em) "
        "VALUES (1, ?, NULL, ?, 'mensagem_resposta', ?, ?)",
        (corpo, bsuid, status, enviado_em or _ha_dias(0)),
    )
    conn.commit()
    return cur.lastrowid


def _aviso(conn, wamid, de_numero, bsuid, criado_em=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, "
        "timestamp_wapp, bsuid, criado_em) VALUES (?, ?, 'system', 'Aviso', '{}', '0', ?, ?)",
        (wamid, de_numero, bsuid, criado_em or _ha_dias(0)),
    )
    conn.commit()


def test_enfileirar_grava_o_bsuid_de_destino_e_o_pedido_do_numero(db_conn):
    _usuario(db_conn)
    msg_id = repo.enfileirar(
        {"corpo": "Oi", "numero_destino": None, "bsuid_destino": "US.111", "pede_numero": True}, 1, db_conn
    )
    row = db_conn.execute("SELECT bsuid_destino, pede_numero FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()
    assert (row["bsuid_destino"], row["pede_numero"]) == ("US.111", 1)


def test_janela_pelo_bsuid_abre_so_com_mensagem_da_pessoa_nas_ultimas_24_horas(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(0))
    _recebida(db_conn, "w2", "", "US.222", criado_em=_ha_dias(2))
    _aviso(db_conn, "w3", "", "US.333")
    assert repo.existe_mensagem_recebida_na_janela_bsuid("US.111", db_conn) is True
    assert repo.existe_mensagem_recebida_na_janela_bsuid("US.222", db_conn) is False
    assert repo.existe_mensagem_recebida_na_janela_bsuid("US.333", db_conn) is False
    assert repo.existe_mensagem_recebida_na_janela_bsuid("", db_conn) is False


def test_aviso_do_whatsapp_nao_abre_a_janela_pelo_numero(db_conn):
    _aviso(db_conn, "w1", "+5511977776666", "US.111")
    assert repo.existe_mensagem_recebida_na_janela("+5511977776666", db_conn) is False


# ── Item 3.64: a janela pelo BSUID é só da conversa sem número ──────────────


def test_janela_pelo_bsuid_nao_abre_com_mensagem_de_quem_tem_numero(db_conn):
    _recebida(db_conn, "w1", "+5511977776666", "BR.444", criado_em=_ha_dias(0))
    assert repo.existe_mensagem_recebida_na_janela_bsuid("BR.444", db_conn) is False


# ── Item 3.65: o aviso do WhatsApp (system) não é mensagem da pessoa ────────


def test_wamid_sem_numero_ignora_aviso_do_whatsapp(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(0, -10))
    _aviso(db_conn, "w2", "", "US.111")
    assert repo.buscar_wamid_ultima_nao_lida_sem_numero("US.111", db_conn) == "w1"


def test_lista_de_recebidas_nao_abre_resposta_para_aviso_do_whatsapp(db_conn):
    _aviso(db_conn, "w1", "+5511977776666", "BR.222")
    linhas = repo.listar_mensagens_recebidas_paginada(None, None, 0, 10, db_conn)
    assert [(r["wamid"], r["dentro_da_janela"]) for r in linhas] == [("w1", 0)]


def test_aviso_do_whatsapp_conta_como_nao_lida(db_conn):
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(0, -10))
    _aviso(db_conn, "w2", "", "US.111")
    assert repo.contar_recebidas_nao_lidas(db_conn) == 2


def _envio_pelo_numero(conn, numero, bsuid):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, bsuid_destino, finalidade, status, enviado_em) "
        "VALUES (1, 'Oi', ?, ?, 'mensagem_resposta', 'enviado', ?)",
        (numero, bsuid, _ha_dias(0)),
    )
    conn.commit()
    return cur.lastrowid


def test_trocar_bsuid_passa_recebidas_pendentes_e_respostas_sem_numero_ao_novo(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "", "US.111")
    _recebida(db_conn, "w2", "+5511977776666", "US.111")
    _recebida(db_conn, "w3", "", "US.222")
    pendente = _resposta_pelo_bsuid(db_conn, "US.111", status="pendente")
    enviada = _resposta_pelo_bsuid(db_conn, "US.111")
    falhou = _resposta_pelo_bsuid(db_conn, "US.111", status="falhou")
    pelo_numero = _envio_pelo_numero(db_conn, "+5511977776666", "US.111")
    assert repo.trocar_bsuid("US.111", "US.999", db_conn) == (2, 1, 2)
    bsuids = {r["wamid"]: r["bsuid"] for r in db_conn.execute("SELECT wamid, bsuid FROM wapp_mensagens_recebidas")}
    assert bsuids == {"w1": "US.999", "w2": "US.999", "w3": "US.222"}
    destinos = {r["id"]: r["bsuid_destino"] for r in db_conn.execute("SELECT id, bsuid_destino FROM mensagem_fila")}
    assert destinos == {pendente: "US.999", enviada: "US.999", falhou: "US.999", pelo_numero: "US.111"}


def test_troca_de_bsuid_mantem_a_conversa_sem_numero_inteira(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "", "US.111", "Ana", _ha_dias(0, -10))
    _resposta_pelo_bsuid(db_conn, "US.111", "Resposta à Ana", enviado_em=_ha_dias(0, -5))
    repo.trocar_bsuid("US.111", "US.999", db_conn)
    assert set(_por_chave(db_conn)) == {"u:US.999"}
    historico = repo.buscar_historico_sem_numero("US.999", db_conn)
    assert [(h["direcao"], h["corpo"]) for h in historico] == [("saida", "Resposta à Ana"), ("entrada", "Oi de w1")]


def test_gravar_bsuid_de_destino_nao_troca_o_que_ja_esta_gravado(db_conn):
    _usuario(db_conn)
    msg_id = _resposta_pelo_bsuid(db_conn, None)
    repo.gravar_bsuid_destino(msg_id, "US.111", db_conn)
    repo.gravar_bsuid_destino(msg_id, "US.222", db_conn)
    row = db_conn.execute("SELECT bsuid_destino FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()
    assert row["bsuid_destino"] == "US.111"


def test_resposta_pelo_bsuid_fica_na_conversa_de_quem_escreveu(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "", "US.111", "Ana", _ha_dias(0, -10))
    _resposta_pelo_bsuid(db_conn, "US.111", "Resposta à Ana", enviado_em=_ha_dias(0, -5))
    conversas = _por_chave(db_conn)
    assert set(conversas) == {"u:US.111"}
    assert conversas["u:US.111"]["previa"] == "Resposta à Ana"
    assert conversas["u:US.111"]["bsuid"] == "US.111"
    assert conversas["u:US.111"]["perfil_nome"] == "Ana"
    assert repo.contar_conversas(None, db_conn) == 1


def test_historico_sem_numero_traz_a_resposta_enviada_pelo_bsuid(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "", "US.111", criado_em=_ha_dias(0, -10))
    _resposta_pelo_bsuid(db_conn, "US.111", "Resposta à Ana", enviado_em=_ha_dias(0, -5))
    _resposta_pelo_bsuid(db_conn, "US.222", "Resposta ao Bruno", enviado_em=_ha_dias(0, -4))
    historico = repo.buscar_historico_sem_numero("US.111", db_conn)
    assert [(h["direcao"], h["corpo"]) for h in historico] == [("saida", "Resposta à Ana"), ("entrada", "Oi de w1")]


def test_numero_compartilhado_e_o_mais_recente_do_bsuid(db_conn):
    _recebida(db_conn, "w1", "", "US.111")
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp, bsuid, "
        "numero_compartilhado) VALUES ('w2', '', 'contacts', '{}', '0', 'US.111', '+5511977776666')"
    )
    db_conn.commit()
    assert repo.buscar_numero_compartilhado("US.111", db_conn) == "+5511977776666"
    assert repo.buscar_numero_compartilhado("US.222", db_conn) is None
