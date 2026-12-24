import asyncio
import logging
import threading


async def test_lifespan_testing_true_pula_migrations_icp_e_tasks(monkeypatch):
    import app.main as main_module
    import app.settings as settings_module

    monkeypatch.setattr(settings_module.settings, "testing", True)

    def _run_migrations_falha():
        raise AssertionError("run_migrations não deveria ser chamado com QUION_TESTING=true")

    def _icp_falha():
        raise AssertionError("_verificar_icp_startup não deveria ser chamado com QUION_TESTING=true")

    def _identidade_falha():
        raise AssertionError("_carregar_identidade não deveria ser chamado com QUION_TESTING=true")

    def _importacoes_falha():
        raise AssertionError("_fechar_importacoes_interrompidas não deveria ser chamado com QUION_TESTING=true")

    def _create_task_falha(*args, **kwargs):
        raise AssertionError("nenhuma task deveria ser criada com QUION_TESTING=true")

    monkeypatch.setattr(main_module, "run_migrations", _run_migrations_falha)
    monkeypatch.setattr(main_module, "_verificar_icp_startup", _icp_falha)
    monkeypatch.setattr(main_module, "_carregar_identidade", _identidade_falha)
    monkeypatch.setattr(main_module, "_fechar_importacoes_interrompidas", _importacoes_falha, raising=False)
    monkeypatch.setattr(asyncio, "create_task", _create_task_falha)

    async with main_module.lifespan(main_module.app):
        pass


async def test_lifespan_testing_false_preserva_comportamento_atual(monkeypatch):
    import app.main as main_module
    import app.settings as settings_module
    import app.whatsapp.api_client as api_client_module
    import app.whatsapp.dispatcher as dispatcher_module
    import app.whatsapp.lgpd as lgpd_module
    import app.whatsapp.midias as midias_module
    import app.whatsapp.scheduler as scheduler_module
    import app.whatsapp.templates_sync as templates_sync_module

    monkeypatch.setattr(settings_module.settings, "testing", False)

    chamadas = {"run_migrations": 0, "icp": 0, "identidade": 0, "importacoes": 0}
    weasyprint_evento = threading.Event()

    def _run_migrations_ok():
        chamadas["run_migrations"] += 1

    def _icp_ok():
        chamadas["icp"] += 1

    def _identidade_ok():
        chamadas["identidade"] += 1

    def _importacoes_ok():
        chamadas["importacoes"] += 1

    def _weasyprint_ok():
        weasyprint_evento.set()

    async def _loop_imediato():
        return

    async def _fechar_ok():
        return

    monkeypatch.setattr(main_module, "run_migrations", _run_migrations_ok)
    monkeypatch.setattr(main_module, "_verificar_icp_startup", _icp_ok)
    monkeypatch.setattr(main_module, "_carregar_identidade", _identidade_ok)
    monkeypatch.setattr(main_module, "_fechar_importacoes_interrompidas", _importacoes_ok, raising=False)
    monkeypatch.setattr(main_module, "_aquecer_weasyprint", _weasyprint_ok)
    monkeypatch.setattr(dispatcher_module, "iniciar_dispatcher", _loop_imediato)
    monkeypatch.setattr(lgpd_module, "iniciar_purge_loop", _loop_imediato)
    monkeypatch.setattr(midias_module, "iniciar_loop_midias", _loop_imediato)
    monkeypatch.setattr(scheduler_module, "iniciar_scheduler", _loop_imediato)
    monkeypatch.setattr(templates_sync_module, "iniciar_loop_sincronizacao", _loop_imediato)
    monkeypatch.setattr(api_client_module, "fechar", _fechar_ok)

    async with main_module.lifespan(main_module.app):
        pass

    assert chamadas["run_migrations"] == 1
    assert chamadas["icp"] == 1
    assert chamadas["identidade"] == 1
    assert chamadas["importacoes"] == 1
    assert weasyprint_evento.wait(timeout=2), "warm-up do WeasyPrint não foi disparado no startup"


async def test_lifespan_encerramento_fecha_clientes_whatsapp_brevo_e_asaas(monkeypatch):
    import app.main as main_module
    import app.services.email.brevo as brevo_module
    import app.services.pagamentos.asaas as asaas_module
    import app.settings as settings_module
    import app.whatsapp.api_client as api_client_module
    import app.whatsapp.dispatcher as dispatcher_module
    import app.whatsapp.lgpd as lgpd_module
    import app.whatsapp.midias as midias_module
    import app.whatsapp.scheduler as scheduler_module
    import app.whatsapp.templates_sync as templates_sync_module

    monkeypatch.setattr(settings_module.settings, "testing", False)

    fechados = []

    async def _loop_imediato():
        return

    def _fechar_registra(nome):
        async def _fechar():
            fechados.append(nome)

        return _fechar

    monkeypatch.setattr(main_module, "run_migrations", lambda: None)
    monkeypatch.setattr(main_module, "_verificar_icp_startup", lambda: None)
    monkeypatch.setattr(main_module, "_carregar_identidade", lambda: None)
    monkeypatch.setattr(main_module, "_fechar_importacoes_interrompidas", lambda: None, raising=False)
    monkeypatch.setattr(main_module, "_aquecer_weasyprint", lambda: None)
    monkeypatch.setattr(dispatcher_module, "iniciar_dispatcher", _loop_imediato)
    monkeypatch.setattr(lgpd_module, "iniciar_purge_loop", _loop_imediato)
    monkeypatch.setattr(midias_module, "iniciar_loop_midias", _loop_imediato)
    monkeypatch.setattr(scheduler_module, "iniciar_scheduler", _loop_imediato)
    monkeypatch.setattr(templates_sync_module, "iniciar_loop_sincronizacao", _loop_imediato)
    monkeypatch.setattr(api_client_module, "fechar", _fechar_registra("whatsapp"))
    monkeypatch.setattr(brevo_module, "fechar", _fechar_registra("brevo"))
    monkeypatch.setattr(asaas_module, "fechar", _fechar_registra("asaas"))

    async with main_module.lifespan(main_module.app):
        pass

    assert fechados == ["whatsapp", "brevo", "asaas"]


def test_aquecer_weasyprint_falha_de_import_nao_propaga(monkeypatch):
    import builtins

    import app.main as main_module

    real_import = builtins.__import__

    def _import_falho(name, *args, **kwargs):
        if name == "weasyprint":
            raise ImportError("libgobject não encontrada")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _import_falho)
    main_module._aquecer_weasyprint()  # não deve levantar


def _preparar_lifespan_com_o_dispatcher_que_cai(monkeypatch, fechados: list) -> None:
    import app.main as main_module
    import app.services.email.brevo as brevo_module
    import app.services.pagamentos.asaas as asaas_module
    import app.settings as settings_module
    import app.whatsapp.api_client as api_client_module
    import app.whatsapp.dispatcher as dispatcher_module
    import app.whatsapp.lgpd as lgpd_module
    import app.whatsapp.midias as midias_module
    import app.whatsapp.scheduler as scheduler_module
    import app.whatsapp.templates_sync as templates_sync_module

    monkeypatch.setattr(settings_module.settings, "testing", False)

    async def _loop_imediato():
        return

    async def _dispatcher_que_cai():
        raise RuntimeError("laço caiu")

    def _fechar_registra(nome):
        async def _fechar():
            fechados.append(nome)

        return _fechar

    monkeypatch.setattr(main_module, "run_migrations", lambda: None)
    monkeypatch.setattr(main_module, "_verificar_icp_startup", lambda: None)
    monkeypatch.setattr(main_module, "_carregar_identidade", lambda: None)
    monkeypatch.setattr(main_module, "_fechar_importacoes_interrompidas", lambda: None, raising=False)
    monkeypatch.setattr(main_module, "_aquecer_weasyprint", lambda: None)
    monkeypatch.setattr(main_module, "otimizar_banco", lambda: fechados.append("otimizar_banco"))
    monkeypatch.setattr(dispatcher_module, "iniciar_dispatcher", _dispatcher_que_cai)
    monkeypatch.setattr(lgpd_module, "iniciar_purge_loop", _loop_imediato)
    monkeypatch.setattr(midias_module, "iniciar_loop_midias", _loop_imediato)
    monkeypatch.setattr(scheduler_module, "iniciar_scheduler", _loop_imediato)
    monkeypatch.setattr(templates_sync_module, "iniciar_loop_sincronizacao", _loop_imediato)
    monkeypatch.setattr(api_client_module, "fechar", _fechar_registra("whatsapp"))
    monkeypatch.setattr(brevo_module, "fechar", _fechar_registra("brevo"))
    monkeypatch.setattr(asaas_module, "fechar", _fechar_registra("asaas"))


async def test_lifespan_laco_que_cai_vai_para_o_log_com_o_nome_da_tarefa(monkeypatch, caplog):
    import app.main as main_module

    _preparar_lifespan_com_o_dispatcher_que_cai(monkeypatch, [])

    with caplog.at_level(logging.ERROR, logger="app.main"):
        async with main_module.lifespan(main_module.app):
            for _ in range(3):
                await asyncio.sleep(0)
            erros = [r for r in caplog.records if r.name == "app.main"]
            assert len(erros) == 1
            assert "dispatcher" in erros[0].getMessage()
            assert str(erros[0].exc_info[1]) == "laço caiu"


async def test_lifespan_encerramento_segue_quando_um_laco_caiu(monkeypatch):
    import app.main as main_module

    fechados = []
    _preparar_lifespan_com_o_dispatcher_que_cai(monkeypatch, fechados)

    async with main_module.lifespan(main_module.app):
        for _ in range(3):
            await asyncio.sleep(0)

    assert fechados == ["whatsapp", "brevo", "asaas", "otimizar_banco"]
