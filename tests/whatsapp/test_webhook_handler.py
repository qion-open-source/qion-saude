import hashlib
import hmac
import json
import logging
import re
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.whatsapp import webhook_handler

# ── verificar_assinatura (W-01) ──────────────────────────────────────────────


def test_verificar_assinatura_sem_segredo_rejeita_fora_de_ambiente_de_teste(monkeypatch):
    """Regressão do achado W-01 (auditoria estática 360, 2026-07-22): sem segredo
    configurado, o webhook aceitava QUALQUER requisição não assinada em qualquer
    ambiente — agora só aceita sob QUION_TESTING=true."""
    monkeypatch.setattr(webhook_handler.settings, "testing", False)
    assert webhook_handler.verificar_assinatura(b"corpo", "assinatura-qualquer", {}) is False
    assert webhook_handler.verificar_assinatura(b"corpo", "", None) is False


def test_verificar_assinatura_sem_segredo_aceita_sob_quion_testing():
    # QUION_TESTING=true é setado por tests/conftest.py antes de qualquer import de app.*
    assert webhook_handler.settings.testing is True
    assert webhook_handler.verificar_assinatura(b"corpo", "qualquer", {}) is True


def test_verificar_assinatura_com_segredo_valida_hmac_correto():
    segredo = "segredo-teste"
    body = b'{"entry": []}'
    assinatura = "sha256=" + hmac.new(segredo.encode(), body, hashlib.sha256).hexdigest()
    config = {"wapp_webhook_secret": segredo}
    assert webhook_handler.verificar_assinatura(body, assinatura, config) is True


def test_verificar_assinatura_com_segredo_rejeita_hmac_incorreto():
    config = {"wapp_webhook_secret": "segredo-teste"}
    assert webhook_handler.verificar_assinatura(b'{"entry": []}', "sha256=invalida", config) is False


# ── handle_post_webhook — payload malformado (W-02) ──────────────────────────


async def test_handle_post_webhook_entry_nao_dict_nao_derruba(db_conn, monkeypatch):
    """Regressão do achado W-02: itens não-dict em entry/changes não podem levantar
    AttributeError e derrubar a requisição inteira."""
    monkeypatch.setattr(webhook_handler.settings, "testing", True)
    body = json.dumps({"entry": ["nao-e-um-dict", {"changes": "tambem-nao-e-lista-de-dict"}]}).encode()
    resultado = await webhook_handler.handle_post_webhook(body, "", db_conn)
    assert resultado == {"ok": True}


# ── número de quem escreve (W10) ─────────────────────────────────────────────


def _body_texto(wamid: str, de_numero: str) -> bytes:
    msg = {"id": wamid, "from": de_numero, "type": "text", "timestamp": "1760000000", "text": {"body": "Oi"}}
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()


async def test_mensagem_recebida_grava_o_numero_com_mais(db_conn):
    await webhook_handler.handle_post_webhook(_body_texto("wamid-w10-1", "5511977776666"), "", db_conn)
    row = db_conn.execute("SELECT de_numero FROM wapp_mensagens_recebidas WHERE wamid = 'wamid-w10-1'").fetchone()
    assert row["de_numero"] == "+5511977776666"


async def test_mensagem_de_celular_sem_o_nono_digito_acha_a_pessoa(db_conn):
    cur = db_conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Bia Paciente', '+5511988887777')")
    db_conn.commit()
    await webhook_handler.handle_post_webhook(_body_texto("wamid-w10-2", "551188887777"), "", db_conn)
    row = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'wamid-w10-2'").fetchone()
    assert row["pessoa_id"] == cur.lastrowid


async def test_mensagem_recebida_vai_para_o_cadastro_que_ficou(db_conn):
    inserir = "INSERT INTO pessoas (nome_completo, telefone) VALUES (?, '+5511988887777')"
    sai = db_conn.execute(inserir, ("Bia Sai",)).lastrowid
    fica = db_conn.execute(inserir, ("Bia Fica",)).lastrowid
    db_conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, sai))
    db_conn.commit()
    await webhook_handler.handle_post_webhook(_body_texto("wamid-315", "5511988887777"), "", db_conn)
    row = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'wamid-315'").fetchone()
    assert row["pessoa_id"] == fica


# ── tipos de mensagem fora do CHECK (item 3.5) ───────────────────────────────


def _body_mensagem(msg: dict) -> bytes:
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()


def _tipo_gravado(conn, wamid: str):
    return conn.execute("SELECT tipo_mensagem FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()


@pytest.mark.parametrize(
    ("tipo", "extra"),
    [
        ("reaction", {"reaction": {"message_id": "wamid-original", "emoji": "👍"}}),
        ("sticker", {"sticker": {"id": "1908647269898587", "mime_type": "image/webp", "animated": False}}),
        ("unsupported", {"unsupported": {"type": "edit"}}),
    ],
)
async def test_tipo_fora_do_check_e_gravado_como_unknown(db_conn, tipo, extra):
    wamid = f"wamid-35-{tipo}"
    msg = {"id": wamid, "from": "5511977776666", "type": tipo, "timestamp": "1760000000", **extra}
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    row = _tipo_gravado(db_conn, wamid)
    assert row is not None
    assert row["tipo_mensagem"] == "unknown"


async def test_tipo_do_check_continua_gravado_como_veio(db_conn):
    msg = {
        "id": "wamid-35-location",
        "from": "5511977776666",
        "type": "location",
        "timestamp": "1760000000",
        "location": {"latitude": -23.5, "longitude": -46.6},
    }
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    assert _tipo_gravado(db_conn, "wamid-35-location")["tipo_mensagem"] == "location"


def test_tipos_recebidos_sao_os_do_check_da_migration_009():
    migration = Path(webhook_handler.__file__).resolve().parents[1] / "migrations" / "009_wapp_mensagens_recebidas.sql"
    trecho = re.search(r"CHECK \(tipo_mensagem IN \((.*?)\)\)", migration.read_text(encoding="utf-8"), re.S)
    assert webhook_handler._TIPOS_RECEBIDOS == frozenset(re.findall(r"'(\w+)'", trecho.group(1)))


# ── conteúdo de mensagem sem texto (item 3.8) ────────────────────────────────


def _conteudo_gravado(conn, wamid: str):
    return conn.execute("SELECT conteudo FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()[0]


async def test_reacao_grava_o_emoji_como_conteudo(db_conn):
    msg = {
        "id": "wamid-38-reacao",
        "from": "5511977776666",
        "type": "reaction",
        "timestamp": "1760000000",
        "reaction": {"message_id": "wamid-original", "emoji": "👍"},
    }
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    assert _conteudo_gravado(db_conn, "wamid-38-reacao") == "👍"


async def test_resposta_de_botao_interativo_grava_o_titulo(db_conn):
    msg = {
        "id": "wamid-38-interativo",
        "from": "5511977776666",
        "type": "interactive",
        "timestamp": "1760000000",
        "interactive": {"type": "button_reply", "button_reply": {"id": "btn-1", "title": "Confirmar"}},
    }
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    assert _conteudo_gravado(db_conn, "wamid-38-interativo") == "Confirmar"


# ── nome do perfil do WhatsApp (item 3.18) ───────────────────────────────────


def _body_com_contato(wamid: str, de_numero: str, contacts) -> bytes:
    msg = {"id": wamid, "from": de_numero, "type": "text", "timestamp": "1760000000", "text": {"body": "Oi"}}
    return json.dumps({"entry": [{"changes": [{"value": {"contacts": contacts, "messages": [msg]}}]}]}).encode()


def _perfil_gravado(conn, wamid: str):
    return conn.execute("SELECT perfil_nome FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()[0]


async def test_mensagem_recebida_grava_o_nome_do_perfil(db_conn):
    contatos = [{"profile": {"name": "  Maria   Souza "}, "wa_id": "5511977776666"}]
    await webhook_handler.handle_post_webhook(_body_com_contato("wamid-318-1", "5511977776666", contatos), "", db_conn)
    assert _perfil_gravado(db_conn, "wamid-318-1") == "Maria Souza"


async def test_nome_do_perfil_vai_para_a_mensagem_do_mesmo_numero(db_conn):
    contatos = [
        {"profile": {"name": "Outra Pessoa"}, "wa_id": "5511955554444"},
        {"profile": {"name": "Maria Souza"}, "wa_id": "5511977776666"},
    ]
    await webhook_handler.handle_post_webhook(_body_com_contato("wamid-318-2", "5511977776666", contatos), "", db_conn)
    assert _perfil_gravado(db_conn, "wamid-318-2") == "Maria Souza"


async def test_nome_do_perfil_longo_fica_com_100_caracteres(db_conn):
    contatos = [{"profile": {"name": "A" * 150}, "wa_id": "5511977776666"}]
    await webhook_handler.handle_post_webhook(_body_com_contato("wamid-318-3", "5511977776666", contatos), "", db_conn)
    assert _perfil_gravado(db_conn, "wamid-318-3") == "A" * 100


async def test_contato_unico_com_wa_id_diferente_do_from_usa_o_nome(db_conn):
    contatos = [{"profile": {"name": "Maria Souza"}, "wa_id": "5511900001111"}]
    await webhook_handler.handle_post_webhook(_body_com_contato("wamid-318-6", "5511977776666", contatos), "", db_conn)
    assert _perfil_gravado(db_conn, "wamid-318-6") == "Maria Souza"


async def test_sem_nome_do_perfil_grava_vazio(db_conn):
    await webhook_handler.handle_post_webhook(_body_texto("wamid-318-4", "5511977776666"), "", db_conn)
    assert _perfil_gravado(db_conn, "wamid-318-4") is None


async def test_contacts_malformado_nao_derruba_e_grava_vazio(db_conn):
    contatos = ["nao-e-dict", {"profile": "nao-e-dict", "wa_id": "5511977776666"}, {"profile": {"name": "  "}}]
    resultado = await webhook_handler.handle_post_webhook(
        _body_com_contato("wamid-318-5", "5511977776666", contatos), "", db_conn
    )
    assert resultado == {"ok": True}
    assert _perfil_gravado(db_conn, "wamid-318-5") is None


# ── número de destino (item 4.10 do painel WhatsApp) ─────────────────────────


def _body_para_numero(wamid: str, phone_number_id: str | None) -> bytes:
    msg = {"id": wamid, "from": "5511977776666", "type": "text", "timestamp": "1760000000", "text": {"body": "Oi"}}
    value: dict = {"messages": [msg]}
    if phone_number_id is not None:
        value["metadata"] = {"display_phone_number": "5511900000000", "phone_number_id": phone_number_id}
    return json.dumps({"entry": [{"changes": [{"value": value}]}]}).encode()


def _recebida(conn, wamid: str):
    return conn.execute("SELECT 1 FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()


@pytest.fixture
def numero_da_instancia(monkeypatch):
    monkeypatch.setattr(webhook_handler.svc_wapp_config, "obter_ativa", lambda conn: {"wapp_phone_id": "111"})


async def test_mensagem_para_outro_numero_e_ignorada(db_conn, numero_da_instancia):
    resultado = await webhook_handler.handle_post_webhook(_body_para_numero("wamid-410-1", "222"), "", db_conn)
    assert resultado == {"ok": True}
    assert _recebida(db_conn, "wamid-410-1") is None


async def test_mensagem_para_o_numero_da_instancia_e_gravada(db_conn, numero_da_instancia):
    await webhook_handler.handle_post_webhook(_body_para_numero("wamid-410-2", "111"), "", db_conn)
    assert _recebida(db_conn, "wamid-410-2") is not None


async def test_mensagem_sem_metadata_continua_gravada(db_conn, numero_da_instancia):
    await webhook_handler.handle_post_webhook(_body_para_numero("wamid-410-3", None), "", db_conn)
    assert _recebida(db_conn, "wamid-410-3") is not None


async def test_sem_numero_configurado_grava_qualquer_destino(db_conn, monkeypatch):
    monkeypatch.setattr(webhook_handler.svc_wapp_config, "obter_ativa", lambda conn: None)
    await webhook_handler.handle_post_webhook(_body_para_numero("wamid-410-4", "222"), "", db_conn)
    assert _recebida(db_conn, "wamid-410-4") is not None


# ── mídia recebida (item 3.44) ───────────────────────────────────────────────


def _midia_gravada(conn, wamid: str):
    return conn.execute(
        "SELECT conteudo, tipo_mensagem, midia_id, midia_mime, midia_nome, midia_situacao "
        "FROM wapp_mensagens_recebidas WHERE wamid = ?",
        (wamid,),
    ).fetchone()


def _msg_midia(wamid: str, tipo: str, objeto: dict) -> dict:
    return {"id": wamid, "from": "5511977776666", "type": tipo, "timestamp": "1760000000", tipo: objeto}


async def test_audio_recebido_grava_o_id_da_midia_como_pendente(db_conn):
    objeto = {"id": "midia-1", "mime_type": "audio/ogg; codecs=opus", "sha256": "x", "voice": True}
    await webhook_handler.handle_post_webhook(_body_mensagem(_msg_midia("wamid-344-1", "audio", objeto)), "", db_conn)
    row = _midia_gravada(db_conn, "wamid-344-1")
    assert row["midia_id"] == "midia-1"
    assert row["midia_mime"] == "audio/ogg; codecs=opus"
    assert row["midia_situacao"] == "pendente"
    assert row["midia_nome"] is None


async def test_documento_recebido_grava_o_nome_do_arquivo_e_a_legenda(db_conn):
    objeto = {"id": "midia-2", "mime_type": "application/pdf", "filename": "exame.pdf", "caption": "Segue"}
    msg = _msg_midia("wamid-344-2", "document", objeto)
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    row = _midia_gravada(db_conn, "wamid-344-2")
    assert row["midia_nome"] == "exame.pdf"
    assert row["conteudo"] == "Segue"
    assert row["midia_situacao"] == "pendente"


async def test_imagem_sem_id_nao_fica_pendente(db_conn):
    msg = _msg_midia("wamid-344-3", "image", {"mime_type": "image/jpeg"})
    await webhook_handler.handle_post_webhook(_body_mensagem(msg), "", db_conn)
    row = _midia_gravada(db_conn, "wamid-344-3")
    assert row is not None
    assert row["midia_situacao"] is None
    assert row["midia_id"] is None


async def test_texto_nao_grava_midia(db_conn):
    await webhook_handler.handle_post_webhook(_body_texto("wamid-344-4", "5511977776666"), "", db_conn)
    row = _midia_gravada(db_conn, "wamid-344-4")
    assert row["midia_id"] is None
    assert row["midia_situacao"] is None


async def test_figurinha_continua_unknown_e_sem_midia(db_conn):
    objeto = {"id": "1908647269898587", "mime_type": "image/webp", "animated": False}
    await webhook_handler.handle_post_webhook(_body_mensagem(_msg_midia("wamid-344-5", "sticker", objeto)), "", db_conn)
    row = _midia_gravada(db_conn, "wamid-344-5")
    assert row["tipo_mensagem"] == "unknown"
    assert row["midia_id"] is None
    assert row["midia_situacao"] is None


# ── item 1.36: mensagem recebida gravada em transação explícita ─────────────


async def test_mensagem_recebida_grava_so_em_transacao_explicita(db_conn):
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    await webhook_handler.handle_post_webhook(_body_texto("wamid-tx-1", "5511977776666"), "", db_conn)

    db_conn.set_trace_callback(None)
    row = db_conn.execute("SELECT conteudo FROM wapp_mensagens_recebidas WHERE wamid = 'wamid-tx-1'").fetchone()
    assert row["conteudo"] == "Oi"
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 19.114: sem cifragem, o corpo do webhook não é gravado ─────────────

_MARCADOR_SEM_CIFRAGEM = "(não gravado: falha ao cifrar)"


def _recebida_com_payload(conn, wamid: str):
    return conn.execute(
        "SELECT conteudo, payload_raw, midia_id, midia_situacao FROM wapp_mensagens_recebidas WHERE wamid = ?",
        (wamid,),
    ).fetchone()


@pytest.fixture
def cifragem_falha(monkeypatch):
    def _falhar(payload):
        raise RuntimeError("segredo-do-erro-19114")

    monkeypatch.setattr(webhook_handler.lgpd, "cifrar", _falhar)


async def test_falha_ao_cifrar_grava_o_marcador_no_lugar_do_corpo(db_conn, cifragem_falha):
    resultado = await webhook_handler.handle_post_webhook(_body_texto("wamid-114-1", "5511977776666"), "", db_conn)
    row = _recebida_com_payload(db_conn, "wamid-114-1")
    assert resultado == {"ok": True}
    assert row["conteudo"] == "Oi"
    assert row["payload_raw"] == _MARCADOR_SEM_CIFRAGEM


async def test_falha_ao_cifrar_nao_perde_a_midia_recebida(db_conn, cifragem_falha):
    objeto = {"id": "midia-114", "mime_type": "audio/ogg; codecs=opus"}
    await webhook_handler.handle_post_webhook(_body_mensagem(_msg_midia("wamid-114-2", "audio", objeto)), "", db_conn)
    row = _recebida_com_payload(db_conn, "wamid-114-2")
    assert (row["midia_id"], row["midia_situacao"]) == ("midia-114", "pendente")
    assert row["payload_raw"] == _MARCADOR_SEM_CIFRAGEM


async def test_falha_ao_cifrar_registra_so_o_tipo_do_erro_no_log(db_conn, cifragem_falha, caplog):
    with caplog.at_level(logging.WARNING, logger="app.whatsapp.webhook_handler"):
        await webhook_handler.handle_post_webhook(_body_texto("wamid-114-3", "5511977776666"), "", db_conn)
    avisos = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.webhook_handler"]
    assert len(avisos) == 1
    assert "RuntimeError" in avisos[0]
    assert "segredo-do-erro-19114" not in avisos[0]
    assert "texto puro" not in avisos[0]


async def test_corpo_do_webhook_e_gravado_cifrado(db_conn, monkeypatch):
    monkeypatch.setattr(webhook_handler.settings, "wapp_fernet_key", Fernet.generate_key().decode())
    body = _body_texto("wamid-114-4", "5511977776666")
    await webhook_handler.handle_post_webhook(body, "", db_conn)
    gravado = _recebida_com_payload(db_conn, "wamid-114-4")["payload_raw"]
    assert "wamid-114-4" not in gravado
    assert webhook_handler.lgpd.decifrar(gravado.encode()) == body


def test_marcador_sem_cifragem_nao_abre_como_payload(monkeypatch):
    from app.whatsapp import midias

    monkeypatch.setattr(webhook_handler.settings, "wapp_fernet_key", Fernet.generate_key().decode())
    assert midias._abrir_payload(_MARCADOR_SEM_CIFRAGEM) is None
