import json
import logging

import pytest

from app.whatsapp import templates_sync
from app.whatsapp.exceptions import WappError
from tests.conftest import criar_usuario_com_papel

_CONFIG = {"wapp_token": "tok-teste", "wapp_waba_id": "waba-teste", "wapp_phone_id": "phone-teste"}


# Item 4.17: modelo com finalidade passa pelas conferências da vinculação a cada sincronização.
_CORPO_4 = [{"type": "BODY", "text": "{{1}} {{2}} {{3}} {{4}}"}]
_CODIGO_SEM_BOTAO = [{"type": "BODY", "text": "{{1}} é o seu código de verificação."}]


def _meta(meta_id, nome, idioma="pt_BR", status="APPROVED", components=None):
    return {
        "id": meta_id,
        "name": nome,
        "language": idioma,
        "category": "UTILITY",
        "status": status,
        "components": components or [],
    }


def _preparar(monkeypatch, conn, resposta):
    async def _listar(config):
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    conn.execute("DELETE FROM wapp_templates")
    conn.commit()
    monkeypatch.setattr(templates_sync.svc_wapp_config, "obter_ativa", lambda c: _CONFIG)
    monkeypatch.setattr(templates_sync.wapp_api, "listar_templates", _listar)


def _inserir(conn, meta_id, nome, idioma="pt_BR", finalidade=None, componentes=None):
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES (?, ?, ?, 'UTILITY', 'APPROVED', ?, ?)",
        (meta_id, nome, idioma, json.dumps(componentes or []), finalidade),
    )
    conn.commit()


def _linhas(conn):
    rows = conn.execute(
        "SELECT template_id_meta, nome, idioma, status, finalidade FROM wapp_templates ORDER BY nome, idioma"
    ).fetchall()
    return [tuple(r) for r in rows]


async def test_template_recriado_na_meta_atualiza_a_linha_e_mantem_a_finalidade(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("meta-novo", "tpl_conf", components=_CORPO_4)])
    _inserir(db_conn, "meta-antigo", "tpl_conf", finalidade="confirmacao_agendamento", componentes=_CORPO_4)
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("meta-novo", "tpl_conf", "pt_BR", "APPROVED", "confirmacao_agendamento")]


async def test_mesmo_nome_em_idiomas_diferentes_fica_em_linhas_distintas(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-pt", "tpl_x"), _meta("m-en", "tpl_x", "en_US")])
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [
        ("m-en", "tpl_x", "en_US", "APPROVED", None),
        ("m-pt", "tpl_x", "pt_BR", "APPROVED", None),
    ]


async def test_ausente_da_meta_sem_finalidade_sai_com_auditoria(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-novo", "tpl_novo")])
    _inserir(db_conn, "m-velho", "tpl_velho")
    velho_id = db_conn.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_velho'").fetchone()[0]
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-novo", "tpl_novo", "pt_BR", "APPROVED", None)]
    log = db_conn.execute(
        "SELECT acao, origem FROM log_auditoria WHERE entidade = 'wapp_templates' AND entidade_id = ?",
        (velho_id,),
    ).fetchone()
    assert tuple(log) == ("DELETE", "sistema")


async def test_ausente_da_meta_com_finalidade_fica(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-novo", "tpl_novo")])
    _inserir(db_conn, "m-vinc", "tpl_vinc", finalidade="lembrete_consulta", componentes=_CORPO_4)
    await templates_sync.sincronizar(db_conn)
    assert ("m-vinc", "tpl_vinc", "pt_BR", "APPROVED", "lembrete_consulta") in _linhas(db_conn)


async def test_listagem_vazia_nao_remove_nada(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [])
    _inserir(db_conn, "m-a", "tpl_a")
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-a", "tpl_a", "pt_BR", "APPROVED", None)]


async def test_erro_na_listagem_nao_remove_nada(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, WappError("100: falha simulada"))
    _inserir(db_conn, "m-a", "tpl_a")
    with pytest.raises(WappError):
        await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-a", "tpl_a", "pt_BR", "APPROVED", None)]


async def test_template_listado_que_falha_ao_gravar_nao_e_removido(monkeypatch, db_conn):
    _preparar(
        monkeypatch,
        db_conn,
        [_meta("m-falho", "tpl_falho", status="STATUS_DESCONHECIDO"), _meta("m-ok", "tpl_ok")],
    )
    _inserir(db_conn, "m-falho", "tpl_falho")
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [
        ("m-falho", "tpl_falho", "pt_BR", "APPROVED", None),
        ("m-ok", "tpl_ok", "pt_BR", "APPROVED", None),
    ]


async def test_template_em_exclusao_na_meta_sem_finalidade_sai(monkeypatch, db_conn):
    _preparar(
        monkeypatch,
        db_conn,
        [_meta("m-apagando", "tpl_apagando", status="PENDING_DELETION"), _meta("m-ok", "tpl_ok")],
    )
    _inserir(db_conn, "m-apagando", "tpl_apagando")
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-ok", "tpl_ok", "pt_BR", "APPROVED", None)]


async def test_template_ja_excluido_na_meta_sem_finalidade_sai(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-apagado", "tpl_apagado", status="DELETED"), _meta("m-ok", "tpl_ok")])
    _inserir(db_conn, "m-apagado", "tpl_apagado")
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-ok", "tpl_ok", "pt_BR", "APPROVED", None)]


async def test_template_em_exclusao_na_meta_com_finalidade_fica(monkeypatch, db_conn):
    _preparar(
        monkeypatch,
        db_conn,
        [_meta("m-vinc", "tpl_vinc", status="PENDING_DELETION"), _meta("m-ok", "tpl_ok")],
    )
    _inserir(db_conn, "m-vinc", "tpl_vinc", finalidade="lembrete_consulta", componentes=_CORPO_4)
    await templates_sync.sincronizar(db_conn)
    assert ("m-vinc", "tpl_vinc", "pt_BR", "APPROVED", "lembrete_consulta") in _linhas(db_conn)


async def test_template_em_recurso_ou_acima_do_limite_fica_rejeitado(monkeypatch, db_conn):
    _preparar(
        monkeypatch,
        db_conn,
        [_meta("m-rec", "tpl_recurso", status="IN_APPEAL"), _meta("m-lim", "tpl_limite", status="LIMIT_EXCEEDED")],
    )
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [
        ("m-lim", "tpl_limite", "pt_BR", "REJECTED", None),
        ("m-rec", "tpl_recurso", "pt_BR", "REJECTED", None),
    ]


async def test_template_arquivado_na_meta_fica_pausado(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-arq", "tpl_arquivado", status="ARCHIVED")])
    _inserir(db_conn, "m-arq", "tpl_arquivado")
    await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-arq", "tpl_arquivado", "pt_BR", "PAUSED", None)]


async def test_sincronizacao_grava_o_waba_da_configuracao_ativa(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-novo", "tpl_novo"), _meta("m-velho", "tpl_velho")])
    _inserir(db_conn, "m-velho", "tpl_velho")
    await templates_sync.sincronizar(db_conn)
    rows = db_conn.execute("SELECT nome, wapp_waba_id FROM wapp_templates ORDER BY nome").fetchall()
    assert [tuple(r) for r in rows] == [("tpl_novo", "waba-teste"), ("tpl_velho", "waba-teste")]


# ── item 4.17: modelo vinculado que deixou de atender à finalidade ───────────


async def test_modelo_vinculado_que_nao_atende_mais_a_finalidade_e_desvinculado(monkeypatch, db_conn, caplog):
    _preparar(monkeypatch, db_conn, [_meta("m-senha", "tpl_senha", components=_CODIGO_SEM_BOTAO)])
    _inserir(db_conn, "m-senha", "tpl_senha", finalidade="recuperar_senha", componentes=_CODIGO_SEM_BOTAO)
    tpl_id = db_conn.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_senha'").fetchone()[0]
    with caplog.at_level(logging.WARNING, logger="app.whatsapp.templates_sync"):
        await templates_sync.sincronizar(db_conn)
    assert _linhas(db_conn) == [("m-senha", "tpl_senha", "pt_BR", "APPROVED", None)]
    log = db_conn.execute(
        "SELECT acao, origem FROM log_auditoria WHERE entidade = 'wapp_templates' AND entidade_id = ?",
        (tpl_id,),
    ).fetchone()
    assert tuple(log) == ("UPDATE", "sistema")
    assert "tpl_senha" in caplog.text
    assert "Copiar código" in caplog.text


async def test_modelo_ausente_da_meta_que_nao_atende_mais_tambem_e_desvinculado(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-ok", "tpl_ok")])
    _inserir(db_conn, "m-antigo", "tpl_antigo", finalidade="enviar_nova_senha", componentes=_CODIGO_SEM_BOTAO)
    await templates_sync.sincronizar(db_conn)
    assert ("m-antigo", "tpl_antigo", "pt_BR", "APPROVED", None) in _linhas(db_conn)


async def test_desvinculado_na_sincronizacao_entra_na_lista_do_aviso(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-doc", "tpl_doc", components=_CORPO_4)])
    _inserir(db_conn, "m-doc", "tpl_doc", finalidade="envio_documento", componentes=_CORPO_4)
    desvinculados = []
    await templates_sync.sincronizar(db_conn, desvinculados)
    assert desvinculados == ["tpl_doc (Envio de Documento sem Aceite)"]
    assert _linhas(db_conn) == [("m-doc", "tpl_doc", "pt_BR", "APPROVED", None)]


# Item 4.18: o lembrete não preenche botão; o modelo vinculado com link de variável sai na sincronização.
async def test_lembrete_com_botao_de_link_com_variavel_e_desvinculado(monkeypatch, db_conn):
    botao = {"type": "URL", "text": "Abrir", "url": "https://q.example/a/{{1}}"}
    comps = [*_CORPO_4, {"type": "BUTTONS", "buttons": [botao]}]
    _preparar(monkeypatch, db_conn, [_meta("m-lem", "tpl_lembrete", components=comps)])
    _inserir(db_conn, "m-lem", "tpl_lembrete", finalidade="lembrete_consulta", componentes=comps)
    desvinculados = []
    await templates_sync.sincronizar(db_conn, desvinculados)
    assert desvinculados == ["tpl_lembrete (Envio de Lembrete de Atendimento)"]
    assert _linhas(db_conn) == [("m-lem", "tpl_lembrete", "pt_BR", "APPROVED", None)]


async def test_modelo_vinculado_que_atende_a_finalidade_continua_vinculado(monkeypatch, db_conn):
    doc = [{"type": "HEADER", "format": "DOCUMENT"}, *_CORPO_4]
    _preparar(monkeypatch, db_conn, [_meta("m-doc", "tpl_doc", components=doc)])
    _inserir(db_conn, "m-doc", "tpl_doc", finalidade="envio_documento", componentes=doc)
    desvinculados = []
    await templates_sync.sincronizar(db_conn, desvinculados)
    assert desvinculados == []
    assert _linhas(db_conn) == [("m-doc", "tpl_doc", "pt_BR", "APPROVED", "envio_documento")]


# ── item 4.20: pendentes da finalidade com o modelo desvinculado são canceladas ──


def _fila(conn, usuario_id, nome, finalidade, status="pendente"):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, tipo, template_nome, numero_destino, finalidade, status) "
        "VALUES (?, '', 'template', ?, '+5511999990000', ?, ?)",
        (usuario_id, nome, finalidade, status),
    )
    conn.commit()
    return cur.lastrowid


async def test_desvincular_cancela_as_pendentes_da_finalidade_com_o_modelo(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-doc", "tpl_doc", components=_CORPO_4)])
    _inserir(db_conn, "m-doc", "tpl_doc", finalidade="envio_documento", componentes=_CORPO_4)
    uid = criar_usuario_com_papel(db_conn, "administrador", "adm-420@teste.com")
    pendente = _fila(db_conn, uid, "tpl_doc", "envio_documento")
    saindo = _fila(db_conn, uid, "tpl_doc", "envio_documento", status="processando")
    outra_finalidade = _fila(db_conn, uid, "tpl_doc", "lembrete_consulta")
    outro_modelo = _fila(db_conn, uid, "tpl_outro", "envio_documento")
    desvinculados = []

    await templates_sync.sincronizar(db_conn, desvinculados)

    assert desvinculados == ["tpl_doc (Envio de Documento sem Aceite; 1 mensagem pendente cancelada)"]
    situacao = {r["id"]: r["status"] for r in db_conn.execute("SELECT id, status FROM mensagem_fila")}
    assert situacao == {
        pendente: "cancelado",
        saindo: "processando",
        outra_finalidade: "pendente",
        outro_modelo: "pendente",
    }
    cancelada = db_conn.execute(
        "SELECT cancelado_em, erro_mensagem FROM mensagem_fila WHERE id = ?", (pendente,)
    ).fetchone()
    assert cancelada["cancelado_em"]
    assert "'tpl_doc' foi desvinculado" in cancelada["erro_mensagem"]
    log = db_conn.execute(
        "SELECT acao, origem FROM log_auditoria WHERE entidade = 'mensagem_fila' AND entidade_id = ?",
        (pendente,),
    ).fetchone()
    assert tuple(log) == ("UPDATE", "sistema")
    historico = db_conn.execute(
        "SELECT acao, detalhe FROM wapp_audit_log WHERE mensagem_fila_id = ?", (pendente,)
    ).fetchone()
    assert historico["acao"] == "mensagem_cancelada"
    assert json.loads(historico["detalhe"]) == {"motivo": "modelo_desvinculado", "modelo": "tpl_doc"}


async def test_aviso_conta_as_pendentes_canceladas_no_plural(monkeypatch, db_conn, caplog):
    _preparar(monkeypatch, db_conn, [_meta("m-doc", "tpl_doc", components=_CORPO_4)])
    _inserir(db_conn, "m-doc", "tpl_doc", finalidade="envio_documento", componentes=_CORPO_4)
    uid = criar_usuario_com_papel(db_conn, "administrador", "adm-420b@teste.com")
    _fila(db_conn, uid, "tpl_doc", "envio_documento")
    _fila(db_conn, uid, "tpl_doc", "envio_documento")
    desvinculados = []

    with caplog.at_level(logging.WARNING, logger="app.whatsapp.templates_sync"):
        await templates_sync.sincronizar(db_conn, desvinculados)

    assert desvinculados == ["tpl_doc (Envio de Documento sem Aceite; 2 mensagens pendentes canceladas)"]
    assert "2 mensagem(ns) pendente(s) com o modelo tpl_doc cancelada(s)" in caplog.text


# ── item 1.36: sincronização gravada em transação explícita ─────────────────


async def test_sincronizar_grava_so_em_transacao_explicita(monkeypatch, db_conn):
    _preparar(monkeypatch, db_conn, [_meta("m-tx", "tpl_tx")])
    _inserir(db_conn, "m-sai", "tpl_sai")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert await templates_sync.sincronizar(db_conn) == 1

    db_conn.set_trace_callback(None)
    assert _linhas(db_conn) == [("m-tx", "tpl_tx", "pt_BR", "APPROVED", None)]
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


async def test_banco_travado_depois_de_apagar_na_meta_avisa_e_mantem_a_linha(
    monkeypatch, db_conn_wal, travar_banco, caplog
):
    _inserir(db_conn_wal, "m-trava", "tpl_trava")
    tpl_id = db_conn_wal.execute("SELECT id FROM wapp_templates WHERE nome = 'tpl_trava'").fetchone()[0]
    apagados = []

    async def _excluir_e_travar(nome, hsm_id, config):
        apagados.append((nome, hsm_id))
        travar_banco()

    monkeypatch.setattr(templates_sync.svc_wapp_config, "obter_ativa", lambda c: _CONFIG)
    monkeypatch.setattr(templates_sync.wapp_api, "excluir_template", _excluir_e_travar)

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match="foi apagado no WhatsApp.*estava ocupado"):
        await templates_sync.excluir_template(tpl_id, db_conn_wal, None)

    assert apagados == [("tpl_trava", "m-trava")]
    assert ("m-trava", "tpl_trava", "pt_BR", "APPROVED", None) in _linhas(db_conn_wal)
    assert "tpl_trava foi apagado na Meta e a exclusão não foi gravada" in caplog.text
