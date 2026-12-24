import json

from app.whatsapp import webhook_handler

# Formato do exemplo oficial da Meta ("Business-scoped user IDs"): sem wa_id e sem from quando o número é omitido.


def _body(mensagens, contatos) -> bytes:
    return json.dumps({"entry": [{"changes": [{"value": {"contacts": contatos, "messages": mensagens}}]}]}).encode()


def _msg_sem_numero(wamid: str, bsuid: str) -> dict:
    return {"from_user_id": bsuid, "id": wamid, "timestamp": "1760000000", "type": "text", "text": {"body": "Oi"}}


def _contato_sem_numero(nome: str, bsuid: str) -> dict:
    return {"profile": {"name": nome, "username": nome.lower()}, "user_id": bsuid}


def _gravada(conn, wamid: str):
    return conn.execute(
        "SELECT de_numero, pessoa_id, bsuid, perfil_nome FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)
    ).fetchone()


async def test_mensagem_sem_numero_grava_o_bsuid(db_conn):
    body = _body([_msg_sem_numero("w-325-1", "US.111")], [_contato_sem_numero("Ana", "US.111")])
    await webhook_handler.handle_post_webhook(body, "", db_conn)
    row = _gravada(db_conn, "w-325-1")
    assert row["bsuid"] == "US.111"
    assert row["de_numero"] == ""
    assert row["pessoa_id"] is None


async def test_mensagem_com_numero_tambem_grava_o_bsuid(db_conn):
    msg = {
        "from": "5511977776666",
        "from_user_id": "BR.222",
        "id": "w-325-2",
        "timestamp": "1760000000",
        "type": "text",
        "text": {"body": "Oi"},
    }
    contato = {"profile": {"name": "Maria"}, "wa_id": "5511977776666", "user_id": "BR.222"}
    await webhook_handler.handle_post_webhook(_body([msg], [contato]), "", db_conn)
    row = _gravada(db_conn, "w-325-2")
    assert row["bsuid"] == "BR.222"
    assert row["de_numero"] == "+5511977776666"


async def test_sem_from_user_id_usa_o_user_id_do_contato(db_conn):
    msg = {"id": "w-325-3", "timestamp": "1760000000", "type": "text", "text": {"body": "Oi"}}
    await webhook_handler.handle_post_webhook(_body([msg], [_contato_sem_numero("Ana", "US.333")]), "", db_conn)
    assert _gravada(db_conn, "w-325-3")["bsuid"] == "US.333"


async def test_duas_pessoas_sem_numero_cada_uma_com_seu_nome(db_conn):
    mensagens = [_msg_sem_numero("w-325-4", "US.444"), _msg_sem_numero("w-325-5", "US.555")]
    contatos = [_contato_sem_numero("Ana", "US.444"), _contato_sem_numero("Bruno", "US.555")]
    await webhook_handler.handle_post_webhook(_body(mensagens, contatos), "", db_conn)
    assert _gravada(db_conn, "w-325-4")["perfil_nome"] == "Ana"
    assert _gravada(db_conn, "w-325-5")["perfil_nome"] == "Bruno"


async def test_mensagem_sem_bsuid_grava_vazio(db_conn):
    msg = {"from": "5511977776666", "id": "w-325-6", "timestamp": "1760000000", "type": "text", "text": {"body": "Oi"}}
    await webhook_handler.handle_post_webhook(_body([msg], []), "", db_conn)
    assert _gravada(db_conn, "w-325-6")["bsuid"] is None


# ── Item 3.28: número compartilhado e avisos do WhatsApp (system) ───────────


def _pedido_respondido(wamid, bsuid, origem="contact_request"):
    return {
        "from_user_id": bsuid,
        "id": wamid,
        "timestamp": "1760000000",
        "type": "contacts",
        "contacts": [
            {
                "origin": origem,
                "name": {"formatted_name": "Ana"},
                "phones": [{"phone": "+55 11 97777-6666", "wa_id": "5511977776666", "type": "CELL"}],
            }
        ],
    }


def _aviso(wamid, tipo, **sistema):
    return {
        "id": wamid,
        "timestamp": "1760000000",
        "type": "system",
        "system": {"body": f"Aviso {tipo}", "type": tipo, **sistema},
    }


def _numero_compartilhado(conn, wamid):
    return conn.execute(
        "SELECT numero_compartilhado, conteudo FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)
    ).fetchone()


async def test_numero_compartilhado_pelo_botao_fica_gravado(db_conn):
    body = _body([_pedido_respondido("w-328-1", "US.111")], [_contato_sem_numero("Ana", "US.111")])
    await webhook_handler.handle_post_webhook(body, "", db_conn)
    row = _numero_compartilhado(db_conn, "w-328-1")
    assert row["numero_compartilhado"] == "+5511977776666"
    assert row["conteudo"] == "Número compartilhado: +5511977776666"
    assert _gravada(db_conn, "w-328-1")["bsuid"] == "US.111"


async def test_cartao_de_contato_enviado_sem_pedido_nao_vira_numero_compartilhado(db_conn):
    body = _body([_pedido_respondido("w-328-2", "US.111", origem="other")], [_contato_sem_numero("Ana", "US.111")])
    await webhook_handler.handle_post_webhook(body, "", db_conn)
    assert _numero_compartilhado(db_conn, "w-328-2")["numero_compartilhado"] is None


def _seed_fila(conn):
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Atendente')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@t.com', 'x')")
    for status in ("pendente", "enviado"):
        conn.execute(
            "INSERT INTO mensagem_fila (usuario_id, corpo, bsuid_destino, finalidade, status) "
            "VALUES (1, 'Oi', 'US.111', 'mensagem_resposta', ?)",
            (status,),
        )
    conn.commit()


def _trocas(conn):
    return [
        json.loads(r["detalhe"])
        for r in conn.execute("SELECT detalhe FROM wapp_audit_log WHERE acao = 'bsuid_trocado' ORDER BY id")
    ]


async def test_troca_de_bsuid_passa_recebidas_pendentes_e_respostas_ao_novo_e_registra(db_conn):
    _seed_fila(db_conn)
    await webhook_handler.handle_post_webhook(
        _body([_msg_sem_numero("w-328-3", "US.111")], [_contato_sem_numero("Ana", "US.111")]), "", db_conn
    )
    aviso = _aviso("w-328-4", "user_changed_user_id", user_id="US.999", previous_user_id="US.111")
    await webhook_handler.handle_post_webhook(_body([aviso], []), "", db_conn)

    assert _gravada(db_conn, "w-328-3")["bsuid"] == "US.999"
    assert _gravada(db_conn, "w-328-4")["bsuid"] == "US.999"
    destinos = [r[0] for r in db_conn.execute("SELECT bsuid_destino FROM mensagem_fila ORDER BY id")]
    assert destinos == ["US.999", "US.999"]
    assert _trocas(db_conn) == [
        {
            "bsuid_anterior": "US.111",
            "bsuid_novo": "US.999",
            "recebidas": 1,
            "pendentes": 1,
            "respostas_sem_numero": 1,
        }
    ]


async def test_aviso_de_troca_repetido_nao_troca_nem_registra_de_novo(db_conn):
    aviso = _aviso("w-328-5", "user_changed_user_id", user_id="US.999", previous_user_id="US.111")
    await webhook_handler.handle_post_webhook(_body([aviso], []), "", db_conn)
    await webhook_handler.handle_post_webhook(_body([aviso], []), "", db_conn)
    assert len(_trocas(db_conn)) == 1


async def test_troca_de_numero_fica_so_como_aviso_na_conversa(db_conn):
    aviso = {
        **_aviso("w-328-6", "user_changed_number", wa_id="5511966665555", user_id="BR.222"),
        "from": "5511977776666",
    }
    await webhook_handler.handle_post_webhook(_body([aviso], []), "", db_conn)
    row = db_conn.execute(
        "SELECT de_numero, tipo_mensagem, conteudo, bsuid FROM wapp_mensagens_recebidas WHERE wamid = 'w-328-6'"
    ).fetchone()
    assert tuple(row) == ("+5511977776666", "system", "Aviso user_changed_number", "BR.222")
    assert _trocas(db_conn) == []
