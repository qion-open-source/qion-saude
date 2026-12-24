import hashlib
import json
import re
import sqlite3
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from app.settings import settings
from app.sync.paths_frozen import pasta_quion
from app.whatsapp import api_client, lgpd
from app.whatsapp.exceptions import WappTokenExpired
from tests.services.concorrencia import banco_ocupado_na_gravacao

_COLUNAS_MIDIA = {
    "midia_id",
    "midia_mime",
    "midia_nome",
    "midia_tamanho",
    "midia_caminho",
    "midia_situacao",
    "midia_tentativas",
    "midia_proxima_em",
    "midia_erro",
}
_CONFIG = {"wapp_token": "tok-teste"}
_CONTEUDO = b"abc"
_SHA = hashlib.sha256(_CONTEUDO).hexdigest()


def test_migration_082_cria_as_colunas_da_midia(db_conn):
    colunas = {linha[1] for linha in db_conn.execute("PRAGMA table_info(wapp_mensagens_recebidas)").fetchall()}
    assert _COLUNAS_MIDIA <= colunas


def _inserir(
    conn,
    wamid,
    *,
    tipo="audio",
    situacao="pendente",
    idade="-1 minutes",
    payload_raw="{}",
    proxima_em=None,
    caminho=None,
    nome=None,
):
    cur = conn.execute(
        """
        INSERT INTO wapp_mensagens_recebidas
            (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp, criado_em,
             midia_id, midia_situacao, midia_proxima_em, midia_caminho, midia_nome)
        VALUES (?, '+5511977776666', ?, ?, '1760000000', datetime('now', ?), ?, ?, ?, ?, ?)
        """,
        (wamid, tipo, payload_raw, idade, f"id-{wamid}" if situacao else None, situacao, proxima_em, caminho, nome),
    )
    conn.commit()
    return cur.lastrowid


def _linha(conn, recebida_id):
    return conn.execute("SELECT * FROM wapp_mensagens_recebidas WHERE id = ?", (recebida_id,)).fetchone()


_TAMANHO = len(_CONTEUDO)


def _meta_responde(monkeypatch, *, sha=_SHA, conteudo=_CONTEUDO, file_size=_TAMANHO, mime="audio/ogg; codecs=opus"):
    info = {"url": "https://lookaside.fbsbx.com/x", "mime_type": mime, "sha256": sha, "file_size": file_size}
    obter = AsyncMock(return_value=info)
    baixar = AsyncMock(return_value=conteudo)
    monkeypatch.setattr(api_client, "obter_midia", obter)
    monkeypatch.setattr(api_client, "baixar_midia", baixar)
    return obter, baixar


async def test_baixar_pendentes_grava_o_arquivo_e_marca_como_baixada(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    _meta_responde(monkeypatch)
    rid = _inserir(db_conn, "w-ok")
    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 1
    linha = _linha(db_conn, rid)
    assert linha["midia_situacao"] == "baixada"
    assert re.fullmatch(r"uploads_wapp/\d{4}-\d{2}/[0-9a-f]{32}\.ogg", linha["midia_caminho"])
    assert (pasta_quion() / linha["midia_caminho"]).read_bytes() == _CONTEUDO
    assert linha["midia_tamanho"] == len(_CONTEUDO)
    assert linha["midia_mime"] == "audio/ogg"
    assert linha["midia_erro"] is None


async def test_sha256_diferente_nao_grava_arquivo_e_agenda_nova_tentativa(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    _meta_responde(monkeypatch, conteudo=b"<html>outra coisa</html>", file_size=24)
    rid = _inserir(db_conn, "w-sha")
    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0
    linha = _linha(db_conn, rid)
    assert linha["midia_situacao"] == "pendente"
    assert linha["midia_tentativas"] == 1
    assert linha["midia_erro"]
    assert linha["midia_caminho"] is None
    assert db_conn.execute("SELECT ? > datetime('now')", (linha["midia_proxima_em"],)).fetchone()[0] == 1
    assert not (pasta_quion() / "uploads_wapp").exists()


async def test_nova_tentativa_respeita_o_prazo(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    obter, _ = _meta_responde(monkeypatch)
    futuro = db_conn.execute("SELECT datetime('now', '+10 minutes')").fetchone()[0]
    _inserir(db_conn, "w-prazo", proxima_em=futuro)
    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0
    obter.assert_not_awaited()


async def test_arquivo_acima_do_limite_falha_sem_baixar(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    _, baixar = _meta_responde(monkeypatch, file_size=100 * 1024 * 1024 + 1)
    rid = _inserir(db_conn, "w-grande")
    await midias.baixar_pendentes(db_conn, _CONFIG)
    assert _linha(db_conn, rid)["midia_situacao"] == "falhou"
    baixar.assert_not_awaited()


def test_marcar_expiradas_vira_expirada_so_depois_de_7_dias(db_conn):
    import app.whatsapp.midias as midias

    velha = _inserir(db_conn, "w-velha", idade="-8 days")
    recente = _inserir(db_conn, "w-recente", idade="-6 days")
    assert midias.marcar_expiradas(db_conn) == 1
    assert _linha(db_conn, velha)["midia_situacao"] == "expirada"
    assert _linha(db_conn, recente)["midia_situacao"] == "pendente"


async def test_ciclo_expira_sem_chamar_a_meta(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    obter, _ = _meta_responde(monkeypatch)
    monkeypatch.setattr(midias.svc_wapp_config, "obter_ativa", lambda conn: _CONFIG)
    rid = _inserir(db_conn, "w-ciclo", idade="-8 days")
    await midias.executar_ciclo(db_conn)
    assert _linha(db_conn, rid)["midia_situacao"] == "expirada"
    obter.assert_not_awaited()


async def test_sem_configuracao_do_whatsapp_nao_chama_a_meta(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    obter, _ = _meta_responde(monkeypatch)
    rid = _inserir(db_conn, "w-semconfig")
    assert await midias.baixar_pendentes(db_conn, None) == 0
    obter.assert_not_awaited()
    assert _linha(db_conn, rid)["midia_tentativas"] == 0


async def test_token_expirado_conta_a_tentativa_e_encerra_o_ciclo(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    obter, _ = _meta_responde(monkeypatch)
    obter.side_effect = WappTokenExpired("token vencido")
    primeira = _inserir(db_conn, "w-tok-1", idade="-5 minutes")
    segunda = _inserir(db_conn, "w-tok-2", idade="-1 minutes")
    await midias.baixar_pendentes(db_conn, _CONFIG)
    assert obter.await_count == 1
    assert _linha(db_conn, primeira)["midia_tentativas"] == 1
    assert _linha(db_conn, segunda)["midia_tentativas"] == 0


def _payload(wamid, tipo, objeto):
    msg = {"id": wamid, "from": "5511977776666", "type": tipo, tipo: objeto}
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]})


@pytest.fixture
def chave_fernet(monkeypatch):
    monkeypatch.setattr(settings, "wapp_fernet_key", Fernet.generate_key().decode())


def _inserir_sem_situacao(conn, wamid, *, idade, payload_raw, tipo="audio"):
    cur = conn.execute(
        """
        INSERT INTO wapp_mensagens_recebidas
            (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp, criado_em)
        VALUES (?, '+5511977776666', ?, ?, '1760000000', datetime('now', ?))
        """,
        (wamid, tipo, payload_raw, idade),
    )
    conn.commit()
    return cur.lastrowid


def test_preencher_ids_recentes_le_o_payload_cifrado(db_conn, chave_fernet):
    import app.whatsapp.midias as midias

    objeto = {"id": "midia-rec", "mime_type": "audio/ogg; codecs=opus"}
    cifrado = lgpd.cifrar(_payload("w-rec-1", "audio", objeto).encode()).decode()
    rid = _inserir_sem_situacao(db_conn, "w-rec-1", idade="-2 days", payload_raw=cifrado)
    assert midias.preencher_ids_recentes(db_conn) == 1
    linha = _linha(db_conn, rid)
    assert linha["midia_id"] == "midia-rec"
    assert linha["midia_mime"] == "audio/ogg; codecs=opus"
    assert linha["midia_situacao"] == "pendente"


def test_preencher_ids_recentes_le_o_payload_em_texto_puro(db_conn, chave_fernet):
    import app.whatsapp.midias as midias

    objeto = {"id": "midia-doc", "mime_type": "application/pdf", "filename": "exame.pdf"}
    puro = _payload("w-rec-2", "document", objeto)
    rid = _inserir_sem_situacao(db_conn, "w-rec-2", idade="-2 days", payload_raw=puro, tipo="document")
    assert midias.preencher_ids_recentes(db_conn) == 1
    linha = _linha(db_conn, rid)
    assert linha["midia_id"] == "midia-doc"
    assert linha["midia_nome"] == "exame.pdf"
    assert linha["midia_situacao"] == "pendente"


def test_preencher_ids_recentes_ignora_a_de_8_dias(db_conn, chave_fernet):
    import app.whatsapp.midias as midias

    puro = _payload("w-rec-3", "audio", {"id": "midia-velha"})
    rid = _inserir_sem_situacao(db_conn, "w-rec-3", idade="-8 days", payload_raw=puro)
    assert midias.preencher_ids_recentes(db_conn) == 0
    assert _linha(db_conn, rid)["midia_situacao"] is None


def test_preencher_ids_recentes_sem_a_mensagem_no_payload_vira_falhou(db_conn, chave_fernet):
    import app.whatsapp.midias as midias

    puro = _payload("outro-wamid", "audio", {"id": "midia-x"})
    rid = _inserir_sem_situacao(db_conn, "w-rec-4", idade="-1 days", payload_raw=puro)
    midias.preencher_ids_recentes(db_conn)
    linha = _linha(db_conn, rid)
    assert linha["midia_situacao"] == "falhou"
    assert linha["midia_erro"] == "id da mídia não encontrado no payload"


@pytest.mark.parametrize(
    ("tipo", "mime", "esperado"),
    [
        ("audio", "audio/ogg", "audio"),
        ("image", "image/jpeg", "imagem"),
        ("video", "video/mp4", "video"),
        ("document", "application/pdf", "arquivo"),
        ("image", "image/svg+xml", "arquivo"),
    ],
)
def test_exibicao_por_tipo_e_mime(tipo, mime, esperado):
    import app.whatsapp.midias as midias

    assert midias.exibicao(tipo, mime) == esperado


def test_abre_na_pagina_so_para_tipos_da_lista_segura():
    import app.whatsapp.midias as midias

    assert midias.abre_na_pagina("image/svg+xml") is False
    assert midias.abre_na_pagina("application/pdf") is True


async def test_purge_apaga_o_arquivo_da_recebida_de_91_dias_e_mantem_o_de_10(db_conn):
    pasta = pasta_quion() / "uploads_wapp" / "2026-08"
    pasta.mkdir(parents=True)
    (pasta / "velho.ogg").write_bytes(b"x")
    (pasta / "novo.ogg").write_bytes(b"y")
    _inserir(db_conn, "w-purge-velho", situacao="baixada", idade="-91 days", caminho="uploads_wapp/2026-08/velho.ogg")
    _inserir(db_conn, "w-purge-novo", situacao="baixada", idade="-10 days", caminho="uploads_wapp/2026-08/novo.ogg")
    assert await lgpd.executar_purge_lgpd(db_conn) == 1
    assert not (pasta / "velho.ogg").exists()
    assert (pasta / "novo.ogg").exists()


def test_remover_arquivos_nunca_sai_da_pasta_de_midias(db_conn):
    import app.whatsapp.midias as midias

    fora = pasta_quion() / "fora.txt"
    fora.write_bytes(b"z")
    assert midias.remover_arquivos(["../fora.txt", "fora.txt", "uploads_wapp/../fora.txt"]) == 0
    assert fora.exists()


# ── item 1.27: a purga grava o registro na mesma transação ──────────────────


async def test_purge_com_falha_no_registro_nao_apaga_nada(db_conn, monkeypatch):
    rid = _inserir(db_conn, "w-purge-falha", situacao=None, idade="-91 days")

    def _falha(*args, **kwargs):
        raise RuntimeError("log fora do ar")

    monkeypatch.setattr("app.whatsapp.audit_log.registrar_na_transacao", _falha)

    with pytest.raises(RuntimeError):
        await lgpd.executar_purge_lgpd(db_conn)
    assert _linha(db_conn, rid) is not None
    assert not db_conn.in_transaction


async def test_purge_grava_so_em_transacao_explicita(db_conn):
    _inserir(db_conn, "w-purge-tx", situacao=None, idade="-91 days")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert await lgpd.executar_purge_lgpd(db_conn) == 1

    db_conn.set_trace_callback(None)
    assert [c for c in comandos if c.strip() == "BEGIN"] == []
    acoes = db_conn.execute("SELECT acao FROM wapp_audit_log WHERE acao = 'dados_excluidos_lgpd'").fetchall()
    assert len(acoes) == 1


# ── item 1.22: o download da mídia grava em transação explícita ─────────────


async def test_midia_que_saiu_da_fila_durante_o_download_nao_e_registrada(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    rid = _inserir(db_conn, "w-expirou")
    _meta_responde(monkeypatch)

    async def _baixar_e_expirar(url, config):
        db_conn.execute("UPDATE wapp_mensagens_recebidas SET midia_situacao = 'expirada' WHERE id = ?", (rid,))
        db_conn.commit()
        return _CONTEUDO

    monkeypatch.setattr(api_client, "baixar_midia", _baixar_e_expirar)
    pasta = pasta_quion() / "uploads_wapp"
    antes = sorted(pasta.rglob("*")) if pasta.exists() else []

    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0

    linha = _linha(db_conn, rid)
    assert (linha["midia_situacao"], linha["midia_caminho"]) == ("expirada", None)
    depois = sorted(p for p in pasta.rglob("*") if p.is_file()) if pasta.exists() else []
    assert depois == [p for p in antes if p.is_file()]


async def test_arquivo_acima_do_limite_grava_so_em_transacao_explicita(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    _meta_responde(monkeypatch, file_size=101 * 1024 * 1024)
    rid = _inserir(db_conn, "w-grande-tx")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0

    db_conn.set_trace_callback(None)
    assert _linha(db_conn, rid)["midia_situacao"] == "falhou"
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 1.36: recuperação, expiração e falha da mídia em transação explícita ─


def test_preencher_e_expirar_gravam_so_em_transacao_explicita(db_conn, chave_fernet):
    import app.whatsapp.midias as midias

    objeto = {"id": "midia-tx", "mime_type": "audio/ogg; codecs=opus"}
    _inserir_sem_situacao(db_conn, "w-tx-1", idade="-1 days", payload_raw=_payload("w-tx-1", "audio", objeto))
    velha = _inserir(db_conn, "w-tx-velha", idade="-8 days")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert midias.preencher_ids_recentes(db_conn) == 1
    assert midias.marcar_expiradas(db_conn) == 1

    db_conn.set_trace_callback(None)
    assert _linha(db_conn, velha)["midia_situacao"] == "expirada"
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


async def test_falha_de_download_de_midia_que_expirou_nao_conta_tentativa(db_conn, monkeypatch):
    import app.whatsapp.midias as midias
    from app.whatsapp.exceptions import WappError

    rid = _inserir(db_conn, "w-falha-expirou")

    async def _expirar_e_falhar(midia_id, config):
        db_conn.execute("UPDATE wapp_mensagens_recebidas SET midia_situacao = 'expirada' WHERE id = ?", (rid,))
        db_conn.commit()
        raise WappError("falha simulada")

    monkeypatch.setattr(api_client, "obter_midia", _expirar_e_falhar)

    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0

    linha = _linha(db_conn, rid)
    assert (linha["midia_situacao"], linha["midia_tentativas"], linha["midia_erro"]) == ("expirada", 0, None)


async def test_falha_de_download_grava_so_em_transacao_explicita(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    _meta_responde(monkeypatch, conteudo=b"<html>outra coisa</html>", file_size=24)
    rid = _inserir(db_conn, "w-falha-tx")
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert await midias.baixar_pendentes(db_conn, _CONFIG) == 0

    db_conn.set_trace_callback(None)
    assert _linha(db_conn, rid)["midia_tentativas"] == 1
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 19.118: com o banco ocupado, a mídia baixada não fica no disco ──


async def test_midia_baixada_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, monkeypatch):
    import app.whatsapp.midias as midias

    rid = _inserir(db_conn, "w-ocupado")
    _meta_responde(monkeypatch)
    pasta = pasta_quion() / "uploads_wapp"
    antes = sorted(p for p in pasta.rglob("*") if p.is_file()) if pasta.exists() else []

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        await midias.baixar_pendentes(banco_ocupado_na_gravacao(db_conn), _CONFIG)

    assert _linha(db_conn, rid)["midia_caminho"] is None
    depois = sorted(p for p in pasta.rglob("*") if p.is_file()) if pasta.exists() else []
    assert depois == antes
