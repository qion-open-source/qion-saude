import asyncio
import sqlite3
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


async def test_iniciar_scheduler_aguarda_gate_antes_de_enfileirar():
    with (
        patch("app.database.get_connection", return_value=MagicMock()),
        patch(
            "app.whatsapp.scheduler.enfileirar_lembretes_dia_seguinte",
            new_callable=AsyncMock,
            return_value=0,
        ) as trabalho_mock,
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock) as gate_mock,
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=[None, asyncio.CancelledError()]),
    ):
        from app.whatsapp import scheduler

        try:
            await scheduler.iniciar_scheduler()
        except (Exception, asyncio.CancelledError):
            pass

    gate_mock.assert_awaited()
    trabalho_mock.assert_awaited()


async def test_iniciar_purge_loop_aguarda_gate_antes_do_purge():
    with (
        patch("app.database.get_connection", return_value=MagicMock()),
        patch(
            "app.whatsapp.lgpd.executar_purge_lgpd",
            new_callable=AsyncMock,
            return_value=0,
        ) as trabalho_mock,
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock) as gate_mock,
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=[None, asyncio.CancelledError()]),
    ):
        from app.whatsapp import lgpd

        try:
            await lgpd.iniciar_purge_loop()
        except (Exception, asyncio.CancelledError):
            pass

    gate_mock.assert_awaited()
    trabalho_mock.assert_awaited()


# Item 14.7: a mesma rotina diária apaga os eventos de pagamento já tratados há mais de 90 dias.
async def test_iniciar_purge_loop_tambem_expurga_os_eventos_de_pagamento():
    with (
        patch("app.database.get_connection", return_value=MagicMock()),
        patch("app.whatsapp.lgpd.executar_purge_lgpd", new_callable=AsyncMock, return_value=0),
        patch(
            "app.services.pagamentos_webhook.expurgar_eventos_tratados",
            create=True,
            return_value=0,
        ) as expurgo_mock,
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock),
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=[None, asyncio.CancelledError()]),
    ):
        from app.whatsapp import lgpd

        try:
            await lgpd.iniciar_purge_loop()
        except (Exception, asyncio.CancelledError):
            pass

    expurgo_mock.assert_called_once()


# Item 14.11: cada tarefa da rotina diária tem o próprio try; a falha de uma não impede as outras no mesmo dia.
async def _um_dia_da_rotina(purge, expurgo, conexao):
    limpeza = MagicMock(return_value=0)
    with (
        patch("app.database.get_connection", conexao),
        patch("app.whatsapp.lgpd.executar_purge_lgpd", purge),
        patch("app.services.pagamentos_webhook.expurgar_eventos_tratados", expurgo),
        patch("app.services.implantacao.upload.limpar_temporarios_expirados", limpeza),
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock),
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=[None, asyncio.CancelledError()]),
    ):
        from app.whatsapp import lgpd

        with pytest.raises(asyncio.CancelledError):
            await lgpd.iniciar_purge_loop()
    return limpeza


async def test_rotina_diaria_segue_quando_o_purge_lgpd_falha():
    expurgo = MagicMock(return_value=0)
    purge = AsyncMock(side_effect=RuntimeError("falha no purge"))
    limpeza = await _um_dia_da_rotina(purge, expurgo, MagicMock())
    expurgo.assert_called_once()
    limpeza.assert_called_once()


async def test_rotina_diaria_segue_quando_o_expurgo_dos_eventos_falha():
    expurgo = MagicMock(side_effect=RuntimeError("falha no expurgo"))
    limpeza = await _um_dia_da_rotina(AsyncMock(return_value=0), expurgo, MagicMock())
    expurgo.assert_called_once()
    limpeza.assert_called_once()


async def test_rotina_diaria_limpa_os_temporarios_sem_conexao_com_o_banco():
    purge = AsyncMock(return_value=0)
    conexao = MagicMock(side_effect=sqlite3.OperationalError("database is locked"))
    limpeza = await _um_dia_da_rotina(purge, MagicMock(return_value=0), conexao)
    purge.assert_not_awaited()
    limpeza.assert_called_once()


async def test_iniciar_loop_sincronizacao_aguarda_gate_antes_de_sincronizar():
    with (
        patch("app.database.get_connection", return_value=MagicMock()),
        patch(
            "app.whatsapp.templates_sync.sincronizar",
            new_callable=AsyncMock,
            return_value=0,
        ) as trabalho_mock,
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock) as gate_mock,
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=Exception("stop")),
    ):
        from app.whatsapp import templates_sync

        try:
            await templates_sync.iniciar_loop_sincronizacao()
        except Exception:
            pass

    gate_mock.assert_awaited()
    trabalho_mock.assert_awaited()


async def test_iniciar_loop_midias_aguarda_gate_antes_do_ciclo():
    with (
        patch("app.database.get_connection", return_value=MagicMock()),
        patch("app.whatsapp.midias.executar_ciclo", new_callable=AsyncMock) as trabalho_mock,
        patch("app.services.implantacao.gate.aguardar_gate_livre", new_callable=AsyncMock) as gate_mock,
        patch("asyncio.sleep", new_callable=AsyncMock, side_effect=[None, asyncio.CancelledError()]),
    ):
        from app.whatsapp import midias

        try:
            await midias.iniciar_loop_midias()
        except (Exception, asyncio.CancelledError):
            pass

    gate_mock.assert_awaited()
    trabalho_mock.assert_awaited()
