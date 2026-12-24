"""
Testes do dispatcher WhatsApp — lógica async de envio, retry e controle de opt-in.
Usa banco em arquivo (tmp_path) com get_connection patchado para isolar do banco de produção.
"""

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def db_disp(db_path_arquivo: Path) -> Path:
    """Banco em arquivo com schema completo — simula get_connection do dispatcher.
    Alias local de db_path_arquivo (fixture canônica em tests/conftest.py, T-03) —
    mantém o nome já usado pelos 12 testes deste arquivo."""
    return db_path_arquivo


def _make_get_connection(db_path: Path):
    def _get_connection():
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        from app.database import _normalize_str

        conn.create_function("normalize", 1, _normalize_str)
        return conn

    return _get_connection


def _inserir_mensagem(db_path: Path, status: str = "pendente", numero: str = "+5511999999999") -> int:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Pac', '11111111111')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'u@u.com', 'x')")
    cur = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, max_tentativas, agendado_para)
        VALUES (1, 1, 'Olá', 'texto', ?, ?, 3, '2000-01-01T00:00:00')
        """,
        (numero, status),
    )
    conn.commit()
    mid = cur.lastrowid
    conn.close()
    return mid


def _ler_status(db_path: Path, mid: int) -> str:
    conn = sqlite3.connect(str(db_path))
    row = conn.execute("SELECT status FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    conn.close()
    return row[0]


def _get_row(db_path: Path, mid: int):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    conn.close()
    return row


_CONFIG_STUB = {"wapp_token": "tok_teste", "wapp_phone_id": "123456", "wapp_waba_id": "789"}


# ── iniciar_dispatcher: recupera mensagens travadas em 'processando' ──────────


async def test_iniciar_dispatcher_recupera_processando(db_disp):
    mid = _inserir_mensagem(db_disp, status="processando")
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.dispatcher._ciclo", new_callable=AsyncMock),
        patch("app.whatsapp.dispatcher.gate.aguardar_gate_livre", new_callable=AsyncMock),
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=Exception("stop")),
    ):
        from app.whatsapp import dispatcher

        try:
            await dispatcher.iniciar_dispatcher()
        except Exception:
            pass

    assert _ler_status(db_disp, mid) == "pendente"


async def test_iniciar_dispatcher_aguarda_gate_antes_do_ciclo(db_disp):
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.dispatcher._ciclo", new_callable=AsyncMock) as ciclo_mock,
        patch("app.whatsapp.dispatcher.gate.aguardar_gate_livre", new_callable=AsyncMock) as gate_mock,
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=Exception("stop")),
    ):
        from app.whatsapp import dispatcher

        try:
            await dispatcher.iniciar_dispatcher()
        except Exception:
            pass

    gate_mock.assert_awaited()
    ciclo_mock.assert_awaited()


# ── _processar: número inválido → falhou ─────────────────────────────────────


async def test_processar_numero_invalido_marca_falhou(db_disp):
    mid = _inserir_mensagem(db_disp, numero="nao-e-numero")
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with patch("app.whatsapp.dispatcher.get_connection", get_conn):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "falhou"


# ── _processar: sem opt-in → cancelado ───────────────────────────────────────


async def test_processar_sem_optin_marca_cancelado(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=False),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "cancelado"


# Item 19.177: sem a hora do cancelamento, o chat mostrava como enviada a mensagem que nunca saiu (item 3.41).
async def test_processar_sem_optin_grava_a_hora_e_esconde_do_chat(db_disp):
    from app.repositories.mensageria import _ENVIADA_VISIVEL_NO_CHAT_SQL

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=False),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _get_row(db_disp, mid)["cancelado_em"] is not None
    conn = sqlite3.connect(str(db_disp))
    visivel = conn.execute(
        f"SELECT {_ENVIADA_VISIVEL_NO_CHAT_SQL} FROM mensagem_fila WHERE id = ?", ("2000-01-01 00:00:00", mid)
    ).fetchone()[0]
    conn.close()
    assert visivel == 0


async def test_processar_falha_na_fase1_reverte_para_pendente(db_disp):
    # W-03: exceção inesperada na validação pré-envio (fora da Fase 2/rede) não pode
    # deixar a mensagem presa em 'processando' até o próximo restart do servidor.
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch(
            "app.whatsapp.optin_manager.verificar_optin",
            new_callable=AsyncMock,
            side_effect=RuntimeError("falha inesperada"),
        ),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "pendente"


async def test_processar_falha_na_fase1_grava_e_loga_so_o_tipo_do_erro(db_disp, caplog, capsys):
    # Item 19.156: a situação aparece na tela da fila e o texto do erro pode trazer dado de biblioteca.
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with (
        caplog.at_level(logging.WARNING, logger="app.whatsapp.dispatcher"),
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch(
            "app.whatsapp.optin_manager.verificar_optin",
            new_callable=AsyncMock,
            side_effect=RuntimeError("segredo-do-erro"),
        ),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    conn = sqlite3.connect(str(db_disp))
    erro = conn.execute("SELECT erro_mensagem FROM mensagem_fila WHERE id=?", (mid,)).fetchone()[0]
    conn.close()
    assert erro == "Falha antes do envio (RuntimeError); nova tentativa no próximo ciclo"
    assert "segredo-do-erro" not in capsys.readouterr().err
    assert any("RuntimeError" in r.getMessage() for r in caplog.records)
    assert all("segredo-do-erro" not in r.getMessage() for r in caplog.records)


# ── _processar: envio bem-sucedido → enviado ─────────────────────────────────


async def test_processar_envia_texto_com_sucesso(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_abc"),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "enviado"


# ── _processar: token expirado → flag bloqueado ───────────────────────────────


async def test_processar_token_expirado_seta_flag_sem_sleep(db_disp):
    # W-01: _processar() apenas sinaliza _token_bloqueado — quem pausa (uma vez por
    # ciclo, não por mensagem) é _ciclo(), verificado no teste seguinte.
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    from app.whatsapp import dispatcher
    from app.whatsapp.exceptions import WappTokenExpired

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=WappTokenExpired("token expirado"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
        patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
    ):
        dispatcher._token_bloqueado = False
        await dispatcher._processar(row, _CONFIG_STUB)

    assert dispatcher._token_bloqueado is True
    mock_sleep.assert_not_called()
    dispatcher._token_bloqueado = False


async def test_ciclo_pausa_uma_vez_por_ciclo_quando_token_expira(db_disp):
    # W-01 (regressão confirmada e corrigida): antes, o reset de _token_bloqueado
    # ocorria dentro de _processar() antes de retornar ao for de _ciclo(), fazendo
    # o sleep(300) repetir por mensagem em vez de uma vez por ciclo.
    _inserir_mensagem(db_disp)
    # Segunda mensagem reaproveitando a mesma pessoa/usuário (_inserir_mensagem
    # sempre cria uma pessoa nova com CPF fixo, colidindo se chamada 2x).
    conn_extra = sqlite3.connect(str(db_disp))
    conn_extra.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, max_tentativas) "
        "VALUES (1, 1, 'Olá', 'texto', '+5511999999998', 'pendente', 3)"
    )
    conn_extra.commit()
    conn_extra.close()
    get_conn = _make_get_connection(db_disp)

    from app.whatsapp import dispatcher
    from app.whatsapp.exceptions import WappTokenExpired

    chamadas_sleep = []

    async def _sleep_captura(seconds):
        chamadas_sleep.append(seconds)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.services.whatsapp_config.obter_ativa", return_value=_CONFIG_STUB),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=WappTokenExpired("token expirado"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
        patch("asyncio.sleep", side_effect=_sleep_captura),
    ):
        dispatcher._token_bloqueado = False
        await dispatcher._ciclo()

    assert chamadas_sleep == [300]
    assert dispatcher._token_bloqueado is False


# ── _processar: WappError genérico → reagenda com backoff ────────────────────


async def test_processar_wapp_error_generico_reagenda_com_backoff(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    from app.whatsapp.exceptions import WappError

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=WappError("erro temporário"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    depois = _get_row(db_disp, mid)
    assert depois["status"] == "pendente"
    assert depois["tentativas"] == 1
    assert depois["agendado_para"] > row["agendado_para"]


async def test_processar_erro_qualquer_no_envio_grava_so_o_tipo(db_disp):
    # Item 19.161: a situação aparece na tela da fila e o detalhe vai à auditoria; o texto do erro fica de fora.
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=RuntimeError("segredo-do-erro"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    depois = _get_row(db_disp, mid)
    assert (depois["status"], depois["erro_mensagem"]) == ("pendente", "Falha no envio (RuntimeError)")
    assert auditoria.await_args.kwargs["detalhe"]["erro"] == "Falha no envio (RuntimeError)"


# ── _processar: WappError esgota tentativas → falhou ──────────────────────────


async def test_processar_wapp_error_esgota_tentativas_marca_falhou(db_disp):
    mid = _inserir_mensagem(db_disp)
    conn = sqlite3.connect(str(db_disp))
    conn.execute("UPDATE mensagem_fila SET tentativas = 2 WHERE id = ?", (mid,))
    conn.commit()
    conn.close()
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)

    from app.whatsapp.exceptions import WappError

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=WappError("erro persistente"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "falhou"
    assert _get_row(db_disp, mid)["cancelado_em"] is None


# Item 19.192: a situação do envio de cobrança mostra a hora do cancelamento, não a da emissão.
async def test_processar_numero_fora_do_whatsapp_cancela_com_a_hora(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)

    from app.whatsapp.exceptions import WappNumberNotOnWhatsApp

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto",
            new_callable=AsyncMock,
            side_effect=WappNumberNotOnWhatsApp("fora do WhatsApp"),
        ),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    depois = _get_row(db_disp, mid)
    assert (depois["status"], depois["tentativas"]) == ("cancelado", 1)
    assert depois["cancelado_em"] is not None


# ── _ciclo: pula se token bloqueado ──────────────────────────────────────────


async def test_ciclo_pula_se_token_bloqueado(db_disp):
    from app.whatsapp import dispatcher

    with patch("app.whatsapp.dispatcher.get_connection") as mock_conn:
        dispatcher._token_bloqueado = True
        await dispatcher._ciclo()
        dispatcher._token_bloqueado = False

    mock_conn.assert_not_called()


# ── _ciclo: pula (sem processar) se WhatsApp não estiver configurado ──────────


async def test_ciclo_pula_se_sem_config_whatsapp(db_disp):
    """Sem administrador com usuario_whatsapp_config ativo, o ciclo não processa nada."""
    _inserir_mensagem(db_disp)
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.dispatcher._processar", new_callable=AsyncMock) as mock_processar,
    ):
        from app.whatsapp import dispatcher

        await dispatcher._ciclo()

    mock_processar.assert_not_called()


async def test_ciclo_processa_quando_config_ativa(db_disp):
    _inserir_mensagem(db_disp)
    conn = sqlite3.connect(str(db_disp))
    conn.execute("UPDATE usuarios SET papel = 'administrador' WHERE id = 1")
    conn.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (1, '123456', 'x')"
    )
    conn.commit()
    conn.close()
    get_conn = _make_get_connection(db_disp)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.dispatcher._processar", new_callable=AsyncMock) as mock_processar,
    ):
        from app.whatsapp import dispatcher

        await dispatcher._ciclo()

    mock_processar.assert_called_once()


# ── _processar: template com anexo → upload de mídia com caminho absoluto ─────


async def test_processar_template_com_anexo_faz_upload_com_caminho_sob_pasta_quion(db_disp, tmp_path, monkeypatch):
    """Branch de upload de mídia (doc_arquivo_id presente): fazer_upload_midia recebe
    o caminho absoluto montado a partir de pasta_quion() + caminho relativo do arquivo
    (nova convenção, sem prefixo 'data/')."""
    conn = sqlite3.connect(str(db_disp))
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Pac', '11111111111')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'u@u.com', 'x')")
    conn.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (1, 1, 'Doc', 'paciente', '<p/>', 'assinado')"
    )
    conn.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
        "VALUES (1, 'assinado_icp', 'documentos/1/doc_1_2026-0001_icp.pdf', 'abc')"
    )
    params = {"componentes": [{"type": "header", "parameters": [{"type": "document", "document": {}}]}]}
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, template_nome, template_params, "
        "numero_destino, status, max_tentativas, doc_arquivo_id) "
        "VALUES (1, 1, '', 'template', 'meu_template', ?, '+5511999999999', 'pendente', 3, 1)",
        (json.dumps(params),),
    )
    conn.commit()
    mid = cur.lastrowid
    conn.close()

    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)
    upload_mock = AsyncMock(return_value="media_123")

    from app.whatsapp import dispatcher

    monkeypatch.setattr(dispatcher, "pasta_quion", lambda: tmp_path)

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.fazer_upload_midia", upload_mock),
        patch("app.whatsapp.api_client.enviar_template", new_callable=AsyncMock, return_value="wamid_x"),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "enviado"
    esperado = str(tmp_path / "documentos" / "1" / "doc_1_2026-0001_icp.pdf")
    upload_mock.assert_awaited_once_with(esperado, "application/pdf", _CONFIG_STUB)


# ── _processar: celular sem o nono dígito (item 3.10) ────────────────────────


async def test_processar_envia_para_celular_sem_o_nono_digito_como_veio(db_disp):
    mid = _inserir_mensagem(db_disp, numero="+553184294661")
    row = _get_row(db_disp, mid)
    get_conn = _make_get_connection(db_disp)
    enviar = AsyncMock(return_value="wamid_sem_nove")

    with (
        patch("app.whatsapp.dispatcher.get_connection", get_conn),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", enviar),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "enviado"
    assert enviar.await_args.args[0] == "+553184294661"


# ── _ciclo: agendado_para com "T" comparado com a hora do app (item 19.78) ────


def _ativar_config(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("UPDATE usuarios SET papel = 'administrador' WHERE id = 1")
    conn.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (1, '123456', 'x')"
    )
    conn.commit()
    conn.close()


def _agendar(db_path: Path, mid: int, agendado_para: str) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("UPDATE mensagem_fila SET agendado_para = ? WHERE id = ?", (agendado_para, mid))
    conn.commit()
    conn.close()


async def test_ciclo_envia_mensagem_do_mesmo_dia_gravada_com_t(db_disp, monkeypatch):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    _ativar_config(db_disp)
    _agendar(db_disp, mid, "2026-10-29T09:16:15")
    monkeypatch.setattr(dispatcher, "agora", lambda: datetime(2026, 10, 29, 9, 30))

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.dispatcher._processar", new_callable=AsyncMock) as mock_processar,
    ):
        await dispatcher._ciclo()

    mock_processar.assert_called_once()


async def test_ciclo_nao_envia_mensagem_agendada_para_mais_tarde(db_disp, monkeypatch):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    _ativar_config(db_disp)
    _agendar(db_disp, mid, "2026-10-29T09:45:00")
    monkeypatch.setattr(dispatcher, "agora", lambda: datetime(2026, 10, 29, 9, 30))

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.dispatcher._processar", new_callable=AsyncMock) as mock_processar,
    ):
        await dispatcher._ciclo()

    mock_processar.assert_not_called()


# ── item 1.36: mensagens presas voltam para a fila em transação explícita ───


def test_recuperar_travadas_volta_para_a_fila_em_transacao_explicita(db_conn):
    from app.whatsapp import dispatcher

    db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Dr Fulano')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    db_conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, status) "
        "VALUES (1, 'Oi', '+5511988887777', 'processando')"
    )
    db_conn.commit()
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    assert dispatcher.recuperar_travadas(db_conn) == 1

    db_conn.set_trace_callback(None)
    assert db_conn.execute("SELECT status FROM mensagem_fila").fetchone()["status"] == "pendente"
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


# ── item 19.117: banco ocupado depois do envio → grava em nova tentativa ou vai para o log ──


def _conexao_de_espera_curta(db_path: Path):
    abrir = _make_get_connection(db_path)

    def _get_connection():
        conn = abrir()
        conn.execute("PRAGMA busy_timeout = 50")
        return conn

    return _get_connection


def _enviar_e_travar_o_banco(db_path: Path, travas: list):
    async def _enviar(*args, **kwargs):
        outra = sqlite3.connect(str(db_path))
        outra.execute("BEGIN IMMEDIATE")
        travas.append(outra)
        return "wamid_117"

    return _enviar


async def test_processar_grava_enviado_quando_o_banco_destrava_na_nova_tentativa(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []
    esperas = []

    async def _destravar(segundos):
        esperas.append(segundos)
        travas[0].rollback()

    try:
        with (
            patch("app.whatsapp.dispatcher.get_connection", _conexao_de_espera_curta(db_disp)),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch(
                "app.whatsapp.api_client.enviar_mensagem_texto",
                new_callable=AsyncMock,
                side_effect=_enviar_e_travar_o_banco(db_disp, travas),
            ) as enviar,
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock, side_effect=_destravar),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["wamid"]) == ("enviado", "wamid_117")
    assert gravada["enviado_em"] is not None
    assert esperas == [dispatcher._ESPERA_GRAVACAO_S]
    assert enviar.await_count == 1
    auditoria.assert_awaited_once()


async def test_processar_banco_travado_depois_do_envio_vai_para_o_log_sem_levantar(db_disp, caplog):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []

    try:
        with (
            patch("app.whatsapp.dispatcher.get_connection", _conexao_de_espera_curta(db_disp)),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch(
                "app.whatsapp.api_client.enviar_mensagem_texto",
                new_callable=AsyncMock,
                side_effect=_enviar_e_travar_o_banco(db_disp, travas),
            ) as enviar,
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
            caplog.at_level(logging.ERROR, logger="app.whatsapp.dispatcher"),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    assert _ler_status(db_disp, mid) == "processando"
    assert _get_row(db_disp, mid)["wamid"] is None
    assert espera.await_count == dispatcher._TENTATIVAS_GRAVACAO - 1
    assert enviar.await_count == 1
    auditoria.assert_not_awaited()
    erros = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.dispatcher"]
    assert len(erros) == 1
    assert f"Mensagem {mid} " in erros[0]
    assert "wamid_117" in erros[0]
    assert "processando" in erros[0]


async def test_processar_erro_que_nao_e_de_banco_ocupado_nao_e_tentado_de_novo(db_disp):
    from app.whatsapp import dispatcher

    outra_mid = _inserir_mensagem(db_disp, status="enviado")
    conn = sqlite3.connect(str(db_disp))
    conn.execute("UPDATE mensagem_fila SET wamid = 'wamid_repetido' WHERE id = ?", (outra_mid,))
    cur = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, max_tentativas, agendado_para)
        VALUES (1, 1, 'Olá', 'texto', '+5511999999999', 'pendente', 3, '2000-01-01T00:00:00')
        """
    )
    conn.commit()
    mid = cur.lastrowid
    conn.close()
    row = _get_row(db_disp, mid)

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_repetido"),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
        patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
    ):
        with pytest.raises(sqlite3.IntegrityError):
            await dispatcher._processar(row, _CONFIG_STUB)

    espera.assert_not_awaited()
    assert _ler_status(db_disp, mid) == "processando"


# ── itens 19.119 e 19.120: espera curta pelo banco depois do envio; auditoria que falha não derruba o lote ──


def _conexao_que_anota_a_espera(db_path: Path, esperas: list):
    class _Conexao(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "BEGIN IMMEDIATE":
                esperas.append(super().execute("PRAGMA busy_timeout").fetchone()[0])
            return super().execute(sql, *args)

    def _get_connection():
        conn = sqlite3.connect(str(db_path), timeout=0.5, factory=_Conexao)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    return _get_connection


def _conexao_que_trava_depois_do_enviado(db_path: Path, mid: int, travas: list):
    class _Conexao(sqlite3.Connection):
        def commit(self):
            super().commit()
            linha = super().execute("SELECT status FROM mensagem_fila WHERE id = ?", (mid,)).fetchone()
            if not travas and linha[0] == "enviado":
                outra = sqlite3.connect(str(db_path))
                outra.execute("BEGIN IMMEDIATE")
                travas.append(outra)

    def _get_connection():
        conn = sqlite3.connect(str(db_path), timeout=0.05, factory=_Conexao)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    return _get_connection


def test_espera_pelo_banco_depois_do_envio_para_o_servidor_no_maximo_1_s_e_tolera_cerca_de_19_s():
    from app.whatsapp import dispatcher

    tentativas = dispatcher._TENTATIVAS_GRAVACAO
    assert tentativas * dispatcher._ESPERA_BANCO_MS <= 1000
    tolerancia_s = tentativas * dispatcher._ESPERA_BANCO_MS / 1000 + (tentativas - 1) * dispatcher._ESPERA_GRAVACAO_S
    assert 17 <= tolerancia_s <= 21


async def test_processar_espera_curta_pelo_banco_em_cada_tentativa_depois_do_envio(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []
    esperas = []

    try:
        with (
            patch("app.whatsapp.dispatcher.get_connection", _conexao_que_anota_a_espera(db_disp, esperas)),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch(
                "app.whatsapp.api_client.enviar_mensagem_texto",
                new_callable=AsyncMock,
                side_effect=_enviar_e_travar_o_banco(db_disp, travas),
            ),
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    assert _ler_status(db_disp, mid) == "processando"
    assert esperas[1:] == [dispatcher._ESPERA_BANCO_MS] * dispatcher._TENTATIVAS_GRAVACAO


async def test_processar_auditoria_com_banco_travado_vai_para_o_log_sem_levantar(db_disp, caplog):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []

    try:
        with (
            patch("app.whatsapp.dispatcher.get_connection", _conexao_que_trava_depois_do_enviado(db_disp, mid, travas)),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_120"),
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
            caplog.at_level(logging.ERROR, logger="app.whatsapp.dispatcher"),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["wamid"]) == ("enviado", "wamid_120")
    auditoria.assert_not_awaited()
    assert espera.await_count == dispatcher._TENTATIVAS_GRAVACAO - 1
    erros = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.dispatcher"]
    assert len(erros) == 1
    assert f"Mensagem {mid} " in erros[0]
    assert "wamid_120" in erros[0]
    assert "auditoria" in erros[0]


async def test_processar_auditoria_gravada_quando_o_banco_destrava_na_nova_tentativa(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []
    esperas = []

    async def _destravar(segundos):
        esperas.append(segundos)
        travas[0].rollback()

    try:
        with (
            patch("app.whatsapp.dispatcher.get_connection", _conexao_que_trava_depois_do_enviado(db_disp, mid, travas)),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_120"),
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock, side_effect=_destravar),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    assert _ler_status(db_disp, mid) == "enviado"
    assert esperas == [dispatcher._ESPERA_GRAVACAO_S]
    auditoria.assert_awaited_once()


# ── item 19.141: banco ocupado com a mensagem já em 'processando' → novas tentativas ou log; subida tenta de novo ──


def _conexao_que_trava_depois_do_processando(db_path: Path, mid: int, travas: list):
    class _Conexao(sqlite3.Connection):
        def commit(self):
            super().commit()
            linha = super().execute("SELECT status FROM mensagem_fila WHERE id = ?", (mid,)).fetchone()
            if not travas and linha[0] == "processando":
                outra = sqlite3.connect(str(db_path))
                outra.execute("BEGIN IMMEDIATE")
                travas.append(outra)

    def _get_connection():
        conn = sqlite3.connect(str(db_path), timeout=0.05, factory=_Conexao)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    return _get_connection


@pytest.mark.parametrize(
    "caso", ["numero_invalido", "sem_optin", "falha_antes_do_envio", "token_expirado", "erro_da_meta"]
)
async def test_processar_banco_ocupado_com_a_mensagem_em_processando_vai_para_o_log_sem_levantar(
    db_disp, caplog, monkeypatch, caso
):
    from app.whatsapp import dispatcher
    from app.whatsapp.exceptions import WappError, WappTokenExpired

    monkeypatch.setattr(dispatcher, "_token_bloqueado", False)
    mid = _inserir_mensagem(db_disp, numero="nao-e-numero" if caso == "numero_invalido" else "+5511999999999")
    row = _get_row(db_disp, mid)
    optin = AsyncMock(return_value=caso != "sem_optin")
    if caso == "falha_antes_do_envio":
        optin.side_effect = RuntimeError("falha na leitura do opt-in")
    envio = AsyncMock(return_value="wamid_141")
    if caso == "token_expirado":
        envio.side_effect = WappTokenExpired("token expirado")
    if caso == "erro_da_meta":
        envio.side_effect = WappError("erro da Meta")
    travas = []

    try:
        with (
            patch(
                "app.whatsapp.dispatcher.get_connection",
                _conexao_que_trava_depois_do_processando(db_disp, mid, travas),
            ),
            patch("app.whatsapp.optin_manager.verificar_optin", optin),
            patch("app.whatsapp.api_client.enviar_mensagem_texto", envio),
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
            caplog.at_level(logging.ERROR, logger="app.whatsapp.dispatcher"),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    assert _ler_status(db_disp, mid) == "processando"
    assert espera.await_count == dispatcher._TENTATIVAS_GRAVACAO - 1
    erros = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.dispatcher"]
    assert len(erros) == 1
    assert f"Mensagem {mid} " in erros[0]
    assert "processando" in erros[0]


async def test_processar_erro_da_meta_gravado_quando_o_banco_destrava_na_nova_tentativa(db_disp):
    from app.whatsapp import dispatcher
    from app.whatsapp.exceptions import WappError

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    travas = []
    esperas = []

    async def _destravar(segundos):
        esperas.append(segundos)
        travas[0].rollback()

    try:
        with (
            patch(
                "app.whatsapp.dispatcher.get_connection",
                _conexao_que_trava_depois_do_processando(db_disp, mid, travas),
            ),
            patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
            patch(
                "app.whatsapp.api_client.enviar_mensagem_texto",
                new_callable=AsyncMock,
                side_effect=WappError("erro da Meta"),
            ),
            patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
            patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock, side_effect=_destravar),
        ):
            await dispatcher._processar(row, _CONFIG_STUB)
    finally:
        for outra in travas:
            outra.close()

    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["tentativas"]) == ("pendente", 1)
    assert esperas == [dispatcher._ESPERA_GRAVACAO_S]
    auditoria.assert_awaited_once()


async def test_iniciar_dispatcher_com_o_banco_ocupado_na_subida_tenta_de_novo_e_segue(db_disp):
    from app.whatsapp import dispatcher

    parada = None
    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch(
            "app.whatsapp.dispatcher.recuperar_travadas",
            side_effect=[sqlite3.OperationalError("database is locked"), 0],
        ) as recuperar,
        patch("app.whatsapp.dispatcher._ciclo", new_callable=AsyncMock) as ciclo,
        patch("app.whatsapp.dispatcher.gate.aguardar_gate_livre", new_callable=AsyncMock),
        patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock, side_effect=[None, Exception("parar")]),
    ):
        try:
            await dispatcher.iniciar_dispatcher()
        except Exception as exc:
            parada = exc

    assert str(parada) == "parar"
    assert recuperar.call_count == 2
    ciclo.assert_awaited_once()


# ── itens 19.142, 19.143 e 19.144: erro que não é trava, auditoria que falha e espera curta na subida ──


async def test_gravar_com_erro_de_banco_que_nao_e_trava_sobe_na_primeira_vez(db_disp):
    from app.whatsapp import dispatcher

    conn = _make_get_connection(db_disp)()
    tentativas = []

    async def _gravar():
        tentativas.append(1)
        conn.execute("UPDATE tabela_que_nao_existe SET x = 1")

    try:
        with patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera:
            with pytest.raises(sqlite3.OperationalError, match="no such table"):
                await dispatcher._gravar_com_novas_tentativas(conn, _gravar)
        assert not conn.in_transaction
    finally:
        conn.close()

    assert len(tentativas) == 1
    espera.assert_not_awaited()


async def test_processar_auditoria_que_falha_sem_opt_in_desfaz_e_devolve_a_mensagem_a_fila(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=False),
        patch(
            "app.whatsapp.audit_log.registrar",
            new_callable=AsyncMock,
            side_effect=RuntimeError("auditoria indisponível"),
        ),
        patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
    ):
        await dispatcher._processar(row, _CONFIG_STUB)

    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["erro_mensagem"]) == (
        "pendente",
        "Falha antes do envio (RuntimeError); nova tentativa no próximo ciclo",
    )
    espera.assert_not_awaited()


def test_volta_das_travadas_na_subida_espera_pouco_pelo_banco(db_disp):
    from app.whatsapp import dispatcher

    esperas = []
    with patch("app.whatsapp.dispatcher.get_connection", _conexao_que_anota_a_espera(db_disp, esperas)):
        dispatcher._recuperar_travadas_na_subida()

    assert esperas == [dispatcher._ESPERA_BANCO_MS]


# ── itens 19.145 e 19.146: erro criado à mão e erro que não é trava depois do envio ──


def test_banco_ocupado_com_erro_criado_a_mao_nao_e_trava():
    from app.whatsapp import dispatcher

    assert dispatcher._banco_ocupado(sqlite3.OperationalError("database is locked")) is False


def _conexao_somente_leitura_depois_do_envio(db_path: Path):
    abrir = _make_get_connection(db_path)
    abertas = []

    def _get_connection():
        conn = abrir()
        abertas.append(conn)
        if len(abertas) == 2:
            conn.execute("PRAGMA query_only = ON")
        return conn

    return _get_connection


async def test_processar_erro_que_nao_e_trava_ao_gravar_o_envio_vai_para_o_log_com_o_wamid(db_disp, caplog):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)

    with (
        patch("app.whatsapp.dispatcher.get_connection", _conexao_somente_leitura_depois_do_envio(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_146"),
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock) as auditoria,
        patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
        caplog.at_level(logging.ERROR, logger="app.whatsapp.dispatcher"),
    ):
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await dispatcher._processar(row, _CONFIG_STUB)

    assert _ler_status(db_disp, mid) == "processando"
    espera.assert_not_awaited()
    auditoria.assert_not_awaited()
    erros = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.dispatcher"]
    assert len(erros) == 1
    assert f"Mensagem {mid} " in erros[0]
    assert "wamid_146" in erros[0]
    assert "processando" in erros[0]


async def test_processar_erro_na_auditoria_depois_do_envio_vai_para_o_log_com_o_wamid(db_disp, caplog):
    from app.whatsapp import dispatcher

    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_146"),
        patch(
            "app.whatsapp.audit_log.registrar",
            new_callable=AsyncMock,
            side_effect=RuntimeError("auditoria indisponível"),
        ),
        patch("app.whatsapp.dispatcher.asyncio.sleep", new_callable=AsyncMock) as espera,
        caplog.at_level(logging.ERROR, logger="app.whatsapp.dispatcher"),
    ):
        with pytest.raises(RuntimeError, match="auditoria indisponível"):
            await dispatcher._processar(row, _CONFIG_STUB)

    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["wamid"]) == ("enviado", "wamid_146")
    espera.assert_not_awaited()
    erros = [r.getMessage() for r in caplog.records if r.name == "app.whatsapp.dispatcher"]
    assert len(erros) == 1
    assert f"Mensagem {mid} " in erros[0]
    assert "wamid_146" in erros[0]
    assert "auditoria" in erros[0]


# ── Item 3.28: envio pelo BSUID a quem escreveu sem número ──────────────────


def _inserir_sem_numero(db_path: Path, pede_numero: int = 0) -> int:
    conn = sqlite3.connect(str(db_path))
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Atendente', '22222222222')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@a.com', 'x')")
    cur = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, numero_destino, bsuid_destino, pede_numero, finalidade,
             status, max_tentativas, agendado_para)
        VALUES (1, NULL, 'Oi', 'texto', NULL, 'US.111', ?, 'mensagem_resposta', 'pendente', 3, '2000-01-01T00:00:00')
        """,
        (pede_numero,),
    )
    conn.commit()
    mid = cur.lastrowid
    conn.close()
    return mid


async def test_processar_sem_numero_envia_pelo_bsuid(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_sem_numero(db_disp)
    row = {**dict(_get_row(db_disp, mid)), "telefone": None}

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch(
            "app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid_328"
        ) as envio,
    ):
        await dispatcher._processar(row, _CONFIG_STUB)

    envio.assert_awaited_once_with("", "Oi", _CONFIG_STUB, bsuid="US.111")
    gravada = _get_row(db_disp, mid)
    assert (gravada["status"], gravada["wamid"]) == ("enviado", "wamid_328")
    conn = sqlite3.connect(str(db_disp))
    detalhe = conn.execute("SELECT detalhe FROM wapp_audit_log WHERE acao = 'mensagem_enviada'").fetchone()[0]
    conn.close()
    assert json.loads(detalhe) == {"bsuid": "US.111"}


async def test_processar_pedido_do_numero_usa_a_mensagem_interativa(db_disp):
    from app.whatsapp import dispatcher

    mid = _inserir_sem_numero(db_disp, pede_numero=1)
    row = {**dict(_get_row(db_disp, mid)), "telefone": None}

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch(
            "app.whatsapp.api_client.enviar_pedido_numero",
            new_callable=AsyncMock,
            return_value="wamid_328p",
            create=True,
        ) as pedido,
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock) as texto,
    ):
        await dispatcher._processar(row, _CONFIG_STUB)

    pedido.assert_awaited_once_with("", "Oi", _CONFIG_STUB, bsuid="US.111")
    texto.assert_not_awaited()
    assert _ler_status(db_disp, mid) == "enviado"


# ── item 4.20: mensagem cancelada depois da leitura do ciclo não sai ─────────


async def test_processar_nao_envia_mensagem_cancelada_depois_da_leitura_do_ciclo(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    conn = sqlite3.connect(str(db_disp))
    conn.execute("UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP WHERE id = ?", (mid,))
    conn.commit()
    conn.close()

    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_disp)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="w420") as enviar,
        patch("app.whatsapp.audit_log.registrar", new_callable=AsyncMock),
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)

    enviar.assert_not_awaited()
    assert _ler_status(db_disp, mid) == "cancelado"


# ── Item 25.2: telefone e atendimento conferidos na hora do envio ─────────────


async def _enviar(db_path: Path, row) -> AsyncMock:
    with (
        patch("app.whatsapp.dispatcher.get_connection", _make_get_connection(db_path)),
        patch("app.whatsapp.optin_manager.verificar_optin", new_callable=AsyncMock, return_value=True),
        patch("app.whatsapp.api_client.enviar_mensagem_texto", new_callable=AsyncMock, return_value="wamid.1") as envio,
    ):
        from app.whatsapp import dispatcher

        await dispatcher._processar(row, _CONFIG_STUB)
    return envio


async def test_telefone_trocado_depois_da_leitura_do_ciclo_vale_no_envio(db_disp):
    mid = _inserir_mensagem(db_disp)
    row = _get_row(db_disp, mid)
    conn = sqlite3.connect(str(db_disp))
    conn.execute("UPDATE mensagem_fila SET numero_destino = '+5511988887777' WHERE id = ?", (mid,))
    conn.commit()
    conn.close()

    envio = await _enviar(db_disp, row)

    assert envio.await_args.args[0] == "+5511988887777"


def _ligar_ao_atendimento(db_path: Path, mid: int, inicio: str, status: str, finalidade: str) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)")
    ag_id = conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, 'atendimento', ?, '2099-12-31T23:00:00', ?)",
        (inicio, status),
    ).lastrowid
    conn.execute(
        "UPDATE mensagem_fila SET finalidade = ?, template_params = ? WHERE id = ?",
        (finalidade, json.dumps({"agendamento_id": ag_id}), mid),
    )
    conn.commit()
    conn.close()


@pytest.mark.parametrize("finalidade", ["lembrete_consulta", "confirmacao_agendamento"])
@pytest.mark.parametrize(
    "inicio, status, motivo",
    [
        ("2026-01-05T09:00:00", "agendado", "Cancelada: o atendimento já começou ou já passou."),
        ("2026-01-05T09:00:00", "concluido", "Cancelada: o atendimento não está mais agendado."),
        ("2099-01-05T09:00:00", "desmarcado", "Cancelada: o atendimento não está mais agendado."),
    ],
    ids=["passou", "concluido", "desmarcado"],
)
async def test_mensagem_de_atendimento_que_nao_vale_mais_e_cancelada(db_disp, finalidade, inicio, status, motivo):
    mid = _inserir_mensagem(db_disp)
    _ligar_ao_atendimento(db_disp, mid, inicio, status, finalidade)

    envio = await _enviar(db_disp, _get_row(db_disp, mid))

    msg = _get_row(db_disp, mid)
    assert (msg["status"], msg["erro_mensagem"]) == ("cancelado", motivo)
    assert msg["cancelado_em"]
    envio.assert_not_awaited()


@pytest.mark.parametrize("status", ["agendado", "confirmado"])
async def test_lembrete_de_atendimento_que_vale_e_enviado(db_disp, status):
    mid = _inserir_mensagem(db_disp)
    _ligar_ao_atendimento(db_disp, mid, "2099-01-05T09:00:00", status, "lembrete_consulta")

    envio = await _enviar(db_disp, _get_row(db_disp, mid))

    envio.assert_awaited_once()
    assert _ler_status(db_disp, mid) == "enviado"


async def test_mensagem_de_outra_finalidade_nao_olha_o_atendimento(db_disp):
    mid = _inserir_mensagem(db_disp)
    _ligar_ao_atendimento(db_disp, mid, "2026-01-05T09:00:00", "concluido", "mensagem_livre")

    envio = await _enviar(db_disp, _get_row(db_disp, mid))

    envio.assert_awaited_once()
