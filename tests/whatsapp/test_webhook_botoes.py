import json
import sqlite3

from app.whatsapp import webhook_handler


def _body(messages: list[dict]) -> bytes:
    return json.dumps({"entry": [{"changes": [{"value": {"messages": messages}}]}]}).encode()


def _msg_botao(wamid: str, de_numero: str, context_id: str, texto: str = "Confirmar Presença") -> dict:
    return {
        "id": wamid,
        "from": de_numero,
        "type": "button",
        "timestamp": "1700000000",
        "button": {"payload": texto, "text": texto},
        "context": {"id": context_id},
    }


def _seed_pessoas(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr Fulano', '00000000000', 'dr@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Ana Paciente', '11111111111', 'pac@t.com', '+5511988887777')"
    )
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.commit()


def _criar_agendamento(conn, data_hora_inicio, status="agendado") -> int:
    from datetime import datetime, timedelta

    fim = (datetime.fromisoformat(data_hora_inicio) + timedelta(minutes=30)).isoformat()
    cur = conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, ?, ?, ?)",
        (data_hora_inicio, fim, status),
    )
    conn.commit()
    return cur.lastrowid


def _criar_mensagem_fila(conn, wamid, finalidade, template_params, doc_arquivo_id=None, pessoa_id=2) -> int:
    cur = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, template_nome, template_params,
             numero_destino, agendado_para, wamid, finalidade, doc_arquivo_id, status)
        VALUES (1, ?, '', 'template', 'tpl', ?, '+5511988887777', '2026-01-01T00:00:00', ?, ?, ?, 'enviado')
        """,
        (pessoa_id, json.dumps(template_params), wamid, finalidade, doc_arquivo_id),
    )
    conn.commit()
    return cur.lastrowid


async def test_botao_confirmar_presenca_antes_do_horario_transiciona_para_confirmado(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-1", "lembrete_consulta", {"agendamento_id": ag_id})

    body = _body([_msg_botao("wamid-click-1", "5511988887777", "wamid-original-1")])
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == {"ok": True}
    ag = db_conn.execute("SELECT status FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert ag["status"] == "confirmado"

    auditoria = db_conn.execute(
        "SELECT acao FROM wapp_audit_log WHERE mensagem_fila_id = "
        "(SELECT id FROM mensagem_fila WHERE wamid = 'wamid-original-1')"
    ).fetchall()
    assert not any(a["acao"] == "confirmacao_presenca_ignorada" for a in auditoria)


async def test_botao_confirmar_presenca_apos_horario_e_ignorado_com_auditoria(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2020-01-01T09:00:00")
    mid = _criar_mensagem_fila(db_conn, "wamid-original-2", "lembrete_consulta", {"agendamento_id": ag_id})

    body = _body([_msg_botao("wamid-click-2", "5511988887777", "wamid-original-2")])
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == {"ok": True}
    ag = db_conn.execute("SELECT status FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert ag["status"] == "agendado"

    auditoria = db_conn.execute("SELECT acao FROM wapp_audit_log WHERE mensagem_fila_id = ?", (mid,)).fetchall()
    assert any(a["acao"] == "confirmacao_presenca_ignorada" for a in auditoria)


async def test_botao_confirmar_presenca_agendamento_ja_confirmado_e_ignorado(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00", status="confirmado")
    mid = _criar_mensagem_fila(db_conn, "wamid-original-3", "lembrete_consulta", {"agendamento_id": ag_id})

    body = _body([_msg_botao("wamid-click-3", "5511988887777", "wamid-original-3")])
    await webhook_handler.handle_post_webhook(body, "", db_conn)

    auditoria = db_conn.execute("SELECT acao FROM wapp_audit_log WHERE mensagem_fila_id = ?", (mid,)).fetchall()
    assert any(a["acao"] == "confirmacao_presenca_ignorada" for a in auditoria)


async def test_botao_grava_clique_em_mensagens_recebidas(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-4", "lembrete_consulta", {"agendamento_id": ag_id})

    body = _body([_msg_botao("wamid-click-4", "5511988887777", "wamid-original-4", texto="Confirmar Presença")])
    await webhook_handler.handle_post_webhook(body, "", db_conn)

    row = db_conn.execute(
        "SELECT tipo_mensagem, conteudo FROM wapp_mensagens_recebidas WHERE wamid = 'wamid-click-4'"
    ).fetchone()
    assert row["tipo_mensagem"] == "button"
    assert row["conteudo"] == "Confirmar Presença"


async def test_botao_sem_context_nao_derruba_handler(db_conn):
    msg = {
        "id": "wamid-click-5",
        "from": "5511988887777",
        "type": "button",
        "timestamp": "1700000000",
        "button": {"payload": "x", "text": "x"},
    }
    resultado = await webhook_handler.handle_post_webhook(_body([msg]), "", db_conn)
    assert resultado == {"ok": True}


async def test_botao_wamid_original_desconhecido_nao_derruba_handler(db_conn):
    body = _body([_msg_botao("wamid-click-6", "5511988887777", "wamid-inexistente")])
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)
    assert resultado == {"ok": True}


class TestAceiteDocumento:
    def _seed_documento(self, conn) -> tuple[int, int]:
        conn.execute(
            "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
            "VALUES (1, 2, 'Termo', 'termo', 'conteudo', 'finalizado')"
        )
        doc_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO documentos_arquivos (documento_id, tipo, caminho) VALUES (?, 'impressao', '/tmp/doc.pdf')",
            (doc_id,),
        )
        arq_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit()
        return doc_id, arq_id

    async def test_botao_concordar_registra_aceite(self, db_conn):
        _seed_pessoas(db_conn)
        doc_id, arq_id = self._seed_documento(db_conn)
        _criar_mensagem_fila(db_conn, "wamid-doc-1", "envio_documento_aceite", {}, doc_arquivo_id=arq_id)

        body = _body([_msg_botao("wamid-click-doc-1", "5511988887777", "wamid-doc-1", texto="Concordar")])
        resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

        assert resultado == {"ok": True}
        aceite = db_conn.execute(
            "SELECT documento_id, wamid, numero FROM documento_aceites WHERE documento_id = ?", (doc_id,)
        ).fetchone()
        assert aceite is not None
        # wamid gravado é o da mensagem original (context.id) — idempotência
        # por (documento_id, wamid) cobre reentregas do mesmo evento pela Meta.
        assert aceite["wamid"] == "wamid-doc-1"
        assert aceite["numero"] == "5511988887777"

        auditoria = db_conn.execute(
            "SELECT acao FROM wapp_audit_log WHERE acao = 'aceite_documento_registrado'"
        ).fetchall()
        assert len(auditoria) == 1

    async def test_clique_duplicado_e_idempotente(self, db_conn):
        _seed_pessoas(db_conn)
        doc_id, arq_id = self._seed_documento(db_conn)
        _criar_mensagem_fila(db_conn, "wamid-doc-2", "envio_documento_aceite", {}, doc_arquivo_id=arq_id)

        body = _body([_msg_botao("wamid-click-doc-2", "5511988887777", "wamid-doc-2", texto="Concordar")])
        await webhook_handler.handle_post_webhook(body, "", db_conn)
        # Meta pode reenviar o mesmo webhook (at-least-once delivery) — o
        # segundo clique com o mesmo wamid.click não deve duplicar o aceite.
        await webhook_handler.handle_post_webhook(body, "", db_conn)

        total = db_conn.execute(
            "SELECT COUNT(*) AS n FROM documento_aceites WHERE documento_id = ?", (doc_id,)
        ).fetchone()["n"]
        assert total == 1

    async def test_falha_no_registro_do_aceite_desfaz_o_aceite(self, db_conn, monkeypatch):
        _seed_pessoas(db_conn)
        doc_id, arq_id = self._seed_documento(db_conn)
        _criar_mensagem_fila(db_conn, "wamid-doc-3", "envio_documento_aceite", {}, doc_arquivo_id=arq_id)

        def _falhar(acao, **kwargs):
            raise RuntimeError("falha simulada")

        monkeypatch.setattr(webhook_handler.audit_log, "registrar_na_transacao", _falhar)
        body = _body([_msg_botao("wamid-click-doc-3", "5511988887777", "wamid-doc-3", texto="Concordar")])

        assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {
            "ok": False,
            "erro": "processamento_incompleto",
        }
        total = db_conn.execute(
            "SELECT COUNT(*) AS n FROM documento_aceites WHERE documento_id = ?", (doc_id,)
        ).fetchone()["n"]
        assert total == 0


# ── item 1.36: clique de confirmação ignorado gravado em transação explícita ─


async def test_clique_de_confirmacao_ignorado_grava_so_em_transacao_explicita(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2000-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-tx", "lembrete_consulta", {"agendamento_id": ag_id})
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    body = _body([_msg_botao("wamid-click-tx", "5511988887777", "wamid-original-tx")])
    assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {"ok": True}

    db_conn.set_trace_callback(None)
    acoes = [r["acao"] for r in db_conn.execute("SELECT acao FROM wapp_audit_log").fetchall()]
    assert acoes == ["confirmacao_presenca_ignorada"]
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 19.124: falha no clique pede nova entrega à Meta ───────────────────

_ERRO_PROCESSAMENTO = {"ok": False, "erro": "processamento_incompleto"}


def _banco_ocupado(*args, **kwargs):
    raise sqlite3.OperationalError("database is locked")


def _recebida(conn, wamid):
    return conn.execute("SELECT processado FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()


def _ignoradas(conn):
    return conn.execute(
        "SELECT COUNT(*) AS n FROM wapp_audit_log WHERE acao = 'confirmacao_presenca_ignorada'"
    ).fetchone()["n"]


def _status_agendamento(conn, ag_id):
    return conn.execute("SELECT status FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()["status"]


async def test_falha_no_botao_responde_erro_para_a_meta_reenviar(db_conn, monkeypatch):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-124a", "lembrete_consulta", {"agendamento_id": ag_id})
    monkeypatch.setattr("app.services.atendimento.transicionar_status", _banco_ocupado)

    body = _body([_msg_botao("wamid-click-124a", "5511988887777", "wamid-original-124a")])
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == _ERRO_PROCESSAMENTO
    assert _status_agendamento(db_conn, ag_id) == "agendado"
    assert _recebida(db_conn, "wamid-click-124a")["processado"] == 0
    assert not db_conn.in_transaction


async def test_nova_entrega_depois_da_falha_trata_o_botao(db_conn, monkeypatch):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-124b", "lembrete_consulta", {"agendamento_id": ag_id})
    body = _body([_msg_botao("wamid-click-124b", "5511988887777", "wamid-original-124b")])
    with monkeypatch.context() as m:
        m.setattr("app.services.atendimento.transicionar_status", _banco_ocupado)
        await webhook_handler.handle_post_webhook(body, "", db_conn)

    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == {"ok": True}
    assert _status_agendamento(db_conn, ag_id) == "confirmado"
    assert _recebida(db_conn, "wamid-click-124b")["processado"] == 1
    assert _ignoradas(db_conn) == 0


async def test_nova_entrega_depois_do_sucesso_nao_trata_de_novo(db_conn):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-124c", "lembrete_consulta", {"agendamento_id": ag_id})
    body = _body([_msg_botao("wamid-click-124c", "5511988887777", "wamid-original-124c")])

    assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {"ok": True}
    assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {"ok": True}

    assert _status_agendamento(db_conn, ag_id) == "confirmado"
    assert _recebida(db_conn, "wamid-click-124c")["processado"] == 1
    assert _ignoradas(db_conn) == 0


async def test_falha_ao_gravar_responde_erro_e_deixa_o_botao_para_a_nova_entrega(db_conn, monkeypatch):
    _seed_pessoas(db_conn)
    ag_id = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-124d", "lembrete_consulta", {"agendamento_id": ag_id})
    body = _body([_msg_botao("wamid-click-124d", "5511988887777", "wamid-original-124d")])
    with monkeypatch.context() as m:
        m.setattr("app.repositories.pessoas.buscar_id_por_numero", _banco_ocupado)
        resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == _ERRO_PROCESSAMENTO
    assert _status_agendamento(db_conn, ag_id) == "agendado"
    assert _recebida(db_conn, "wamid-click-124d") is None

    assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {"ok": True}
    assert _status_agendamento(db_conn, ag_id) == "confirmado"
    assert _recebida(db_conn, "wamid-click-124d")["processado"] == 1


async def test_falha_num_botao_nao_impede_o_outro_e_a_nova_entrega_so_trata_o_que_faltou(db_conn, monkeypatch):
    from app.services import atendimento as svc_atendimento

    _seed_pessoas(db_conn)
    ag_1 = _criar_agendamento(db_conn, "2099-01-01T09:00:00")
    ag_2 = _criar_agendamento(db_conn, "2099-01-02T09:00:00")
    _criar_mensagem_fila(db_conn, "wamid-original-124e1", "lembrete_consulta", {"agendamento_id": ag_1})
    _criar_mensagem_fila(db_conn, "wamid-original-124e2", "lembrete_consulta", {"agendamento_id": ag_2})
    transicionar = svc_atendimento.transicionar_status

    def _falha_so_no_primeiro(agendamento_id, *args, **kwargs):
        if agendamento_id == ag_1:
            raise sqlite3.OperationalError("database is locked")
        return transicionar(agendamento_id, *args, **kwargs)

    body = _body(
        [
            _msg_botao("wamid-click-124e1", "5511988887777", "wamid-original-124e1"),
            _msg_botao("wamid-click-124e2", "5511988887777", "wamid-original-124e2"),
        ]
    )
    with monkeypatch.context() as m:
        m.setattr("app.services.atendimento.transicionar_status", _falha_so_no_primeiro)
        resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)

    assert resultado == _ERRO_PROCESSAMENTO
    assert _status_agendamento(db_conn, ag_1) == "agendado"
    assert _status_agendamento(db_conn, ag_2) == "confirmado"

    assert await webhook_handler.handle_post_webhook(body, "", db_conn) == {"ok": True}
    assert _status_agendamento(db_conn, ag_1) == "confirmado"
    assert _ignoradas(db_conn) == 0


async def test_mensagem_de_texto_fica_tratada_ao_ser_gravada(db_conn):
    msg = {
        "id": "wamid-texto-124f",
        "from": "5511988887777",
        "type": "text",
        "timestamp": "1700000000",
        "text": {"body": "Oi"},
    }

    assert await webhook_handler.handle_post_webhook(_body([msg]), "", db_conn) == {"ok": True}
    assert _recebida(db_conn, "wamid-texto-124f")["processado"] == 1


async def test_banco_travado_no_clique_responde_erro_e_nao_perde_o_clique(db_conn_wal, travar_banco):
    _seed_pessoas(db_conn_wal)
    ag_id = _criar_agendamento(db_conn_wal, "2099-01-01T09:00:00")
    _criar_mensagem_fila(db_conn_wal, "wamid-original-124g", "lembrete_consulta", {"agendamento_id": ag_id})
    travar_banco()

    body = _body([_msg_botao("wamid-click-124g", "5511988887777", "wamid-original-124g")])
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn_wal)

    assert resultado == _ERRO_PROCESSAMENTO
    assert _status_agendamento(db_conn_wal, ag_id) == "agendado"
    assert _recebida(db_conn_wal, "wamid-click-124g") is None
    assert not db_conn_wal.in_transaction


async def test_aceite_de_documento_grava_tambem_o_bsuid(db_conn):
    _seed_pessoas(db_conn)
    doc_id, arq_id = TestAceiteDocumento()._seed_documento(db_conn)
    _criar_mensagem_fila(db_conn, "wamid-doc-328", "envio_documento_aceite", {}, doc_arquivo_id=arq_id)
    clique = {**_msg_botao("wamid-click-328", "", "wamid-doc-328", texto="Concordar"), "from_user_id": "US.111"}
    del clique["from"]

    assert await webhook_handler.handle_post_webhook(_body([clique]), "", db_conn) == {"ok": True}

    aceite = db_conn.execute("SELECT numero, bsuid FROM documento_aceites WHERE documento_id = ?", (doc_id,)).fetchone()
    assert (aceite["numero"], aceite["bsuid"]) == ("", "US.111")
