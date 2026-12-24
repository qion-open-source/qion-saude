import json

from app.whatsapp import webhook_handler


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Dr Fulano')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    conn.commit()


def _enviada(conn, wamid, status="enviado"):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, status, wamid, enviado_em) "
        "VALUES (1, 'Oi', '+5511988887777', ?, ?, '2025-10-09 08:50:00')",
        (status, wamid),
    )
    conn.commit()
    return cur.lastrowid


def _body(*statuses):
    return json.dumps({"entry": [{"changes": [{"value": {"statuses": list(statuses)}}]}]}).encode()


def _status(wamid, status, timestamp="1760000000", errors=None):
    obj = {"id": wamid, "status": status, "timestamp": timestamp, "recipient_id": "5511988887777"}
    if errors:
        obj["errors"] = errors
    return obj


def _linha(conn, msg_id):
    return conn.execute(
        "SELECT status, entregue_em, lido_em, erro_mensagem FROM mensagem_fila WHERE id = ?", (msg_id,)
    ).fetchone()


async def test_entregue_grava_o_horario_da_meta(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    await webhook_handler.handle_post_webhook(_body(_status("w1", "delivered")), "", db_conn)
    assert tuple(_linha(db_conn, mid)) == ("enviado", "2025-10-09 08:53:20", None, None)


async def test_lida_sem_aviso_de_entrega_grava_entrega_e_leitura(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    await webhook_handler.handle_post_webhook(_body(_status("w1", "read")), "", db_conn)
    assert tuple(_linha(db_conn, mid)) == ("enviado", "2025-10-09 08:53:20", "2025-10-09 08:53:20", None)


async def test_entregue_depois_de_lida_nao_volta_atras(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    corpo = _body(_status("w1", "read", "1760000000"), _status("w1", "delivered", "1760000600"))
    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    assert tuple(_linha(db_conn, mid)) == ("enviado", "2025-10-09 08:53:20", "2025-10-09 08:53:20", None)


async def test_lida_depois_de_entregue_mantem_o_horario_da_entrega(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    corpo = _body(_status("w1", "delivered", "1760000000"), _status("w1", "read", "1760000600"))
    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    assert tuple(_linha(db_conn, mid)) == ("enviado", "2025-10-09 08:53:20", "2025-10-09 09:03:20", None)


async def test_falha_na_entrega_marca_falhou_com_o_erro_da_meta(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    erro = [{"code": 131026, "title": "Message undeliverable"}]
    await webhook_handler.handle_post_webhook(_body(_status("w1", "failed", errors=erro)), "", db_conn)
    assert tuple(_linha(db_conn, mid)) == (
        "falhou",
        None,
        None,
        "Falha de entrega na Meta: 131026 — Message undeliverable",
    )


async def test_falha_depois_de_entregue_nao_muda_o_status(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    corpo = _body(_status("w1", "delivered"), _status("w1", "failed", errors=[{"code": 131026, "title": "x"}]))
    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    assert _linha(db_conn, mid)["status"] == "enviado"


async def test_aviso_de_mensagem_cancelada_nao_grava_entrega(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1", status="cancelado")
    await webhook_handler.handle_post_webhook(_body(_status("w1", "delivered")), "", db_conn)
    assert _linha(db_conn, mid)["entregue_em"] is None


async def test_horario_invalido_usa_o_horario_atual(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    await webhook_handler.handle_post_webhook(_body(_status("w1", "delivered", timestamp="x")), "", db_conn)
    assert _linha(db_conn, mid)["entregue_em"] is not None


async def test_status_de_outro_numero_nao_muda_a_mensagem(db_conn, monkeypatch):
    monkeypatch.setattr(webhook_handler.svc_wapp_config, "obter_ativa", lambda conn: {"wapp_phone_id": "111"})
    _seed(db_conn)
    mid = _enviada(db_conn, "w1")
    value = {"metadata": {"phone_number_id": "222"}, "statuses": [_status("w1", "delivered")]}
    corpo = json.dumps({"entry": [{"changes": [{"value": value}]}]}).encode()
    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    assert tuple(_linha(db_conn, mid)) == ("enviado", None, None, None)


# ── item 1.36: aviso de entrega gravado em transação explícita ──────────────


async def test_aviso_de_entrega_grava_so_em_transacao_explicita(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w-tx")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    await webhook_handler.handle_post_webhook(_body(_status("w-tx", "delivered")), "", db_conn)

    db_conn.set_trace_callback(None)
    assert _linha(db_conn, mid)["entregue_em"] == "2025-10-09 08:53:20"
    acoes = [r["acao"] for r in db_conn.execute("SELECT acao FROM wapp_audit_log").fetchall()]
    assert acoes == ["mensagem_entregue"]
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 19.125: auditoria só quando o aviso muda a mensagem ────────────────


def _acoes(conn):
    return [r["acao"] for r in conn.execute("SELECT acao FROM wapp_audit_log ORDER BY id").fetchall()]


async def test_aviso_repetido_nao_grava_auditoria_de_novo(db_conn):
    _seed(db_conn)
    _enviada(db_conn, "w-125a")
    corpo = _body(_status("w-125a", "delivered"))

    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    await webhook_handler.handle_post_webhook(corpo, "", db_conn)

    assert _acoes(db_conn) == ["mensagem_entregue"]


async def test_leitura_repetida_grava_auditoria_uma_vez(db_conn):
    _seed(db_conn)
    _enviada(db_conn, "w-125b")
    corpo = _body(_status("w-125b", "delivered", "1760000000"), _status("w-125b", "read", "1760000600"))

    await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    await webhook_handler.handle_post_webhook(_body(_status("w-125b", "read", "1760000900")), "", db_conn)

    assert _acoes(db_conn) == ["mensagem_entregue", "mensagem_lida"]


async def test_entregue_depois_de_lida_nao_grava_auditoria_de_entrega(db_conn):
    _seed(db_conn)
    _enviada(db_conn, "w-125c")
    corpo = _body(_status("w-125c", "read", "1760000000"), _status("w-125c", "delivered", "1760000600"))

    await webhook_handler.handle_post_webhook(corpo, "", db_conn)

    assert _acoes(db_conn) == ["mensagem_lida"]


async def test_falha_depois_de_entregue_nao_grava_auditoria_de_falha(db_conn):
    _seed(db_conn)
    _enviada(db_conn, "w-125d")
    corpo = _body(_status("w-125d", "delivered"), _status("w-125d", "failed", errors=[{"code": 131026, "title": "x"}]))

    await webhook_handler.handle_post_webhook(corpo, "", db_conn)

    assert _acoes(db_conn) == ["mensagem_entregue"]


async def test_aviso_de_mensagem_cancelada_nao_grava_auditoria(db_conn):
    _seed(db_conn)
    _enviada(db_conn, "w-125e", status="cancelado")

    await webhook_handler.handle_post_webhook(_body(_status("w-125e", "delivered")), "", db_conn)

    assert _acoes(db_conn) == []


async def test_nova_entrega_depois_de_falha_na_mensagem_nao_repete_a_auditoria_do_aviso(db_conn, monkeypatch):
    _seed(db_conn)
    _enviada(db_conn, "w-125f")
    texto = {"id": "wamid-texto-125f", "from": "5511988887777", "type": "text", "text": {"body": "Oi"}}
    value = {"messages": [texto], "statuses": [_status("w-125f", "delivered")]}
    corpo = json.dumps({"entry": [{"changes": [{"value": value}]}]}).encode()

    def _falhar(*args, **kwargs):
        raise RuntimeError("falha simulada")

    with monkeypatch.context() as m:
        m.setattr("app.repositories.pessoas.buscar_id_por_numero", _falhar)
        primeira = await webhook_handler.handle_post_webhook(corpo, "", db_conn)
    segunda = await webhook_handler.handle_post_webhook(corpo, "", db_conn)

    assert primeira == {"ok": False, "erro": webhook_handler.ERRO_PROCESSAMENTO}
    assert segunda == {"ok": True}
    assert _acoes(db_conn) == ["mensagem_entregue"]


async def test_aviso_de_entrega_grava_o_bsuid_de_quem_recebeu(db_conn):
    _seed(db_conn)
    mid = _enviada(db_conn, "w-328")
    aviso = {**_status("w-328", "delivered"), "recipient_user_id": "BR.111"}
    await webhook_handler.handle_post_webhook(_body(aviso), "", db_conn)
    bsuid = db_conn.execute("SELECT bsuid_destino FROM mensagem_fila WHERE id = ?", (mid,)).fetchone()[0]
    assert bsuid == "BR.111"
