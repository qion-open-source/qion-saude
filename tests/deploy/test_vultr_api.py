import importlib.util
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "vultr_api.py"
_spec = importlib.util.spec_from_file_location("vultr_api", _MODULO_PATH)
vultr_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vultr_api)

_CHAVE_TESTE = "chave-secreta-de-teste-nao-deve-vazar"


class _RespostaFalsa:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_verificar_permissoes_status_por_endpoint(monkeypatch):
    chamadas = []

    def _get(url, **kwargs):
        chamadas.append(url)
        return _RespostaFalsa(200 if "/instances" in url else 403)

    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    status = vultr_api.verificar_permissoes(_CHAVE_TESTE, endpoints=("/instances", "/plans"))

    assert status == {"/instances": 200, "/plans": 403}
    assert len(chamadas) == 2


def test_chamada_403_levanta_erro_com_endpoint_sem_expor_chave(monkeypatch):
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **kwargs: _RespostaFalsa(403, {"error": "Forbidden"}))

    with pytest.raises(vultr_api.VultrError) as exc:
        vultr_api.listar_instancias(_CHAVE_TESTE)

    assert "/instances" in str(exc.value)
    assert _CHAVE_TESTE not in str(exc.value)


def test_listar_instancias_pagina_duas_paginas(monkeypatch):
    respostas = [
        _RespostaFalsa(
            200,
            {"instances": [{"id": "i1"}], "meta": {"links": {"next": "cursor123"}}},
        ),
        _RespostaFalsa(200, {"instances": [{"id": "i2"}], "meta": {"links": {"next": ""}}}),
    ]

    def _get(url, params=None, **kwargs):
        return respostas.pop(0)

    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    instancias = vultr_api.listar_instancias(_CHAVE_TESTE)

    assert [i["id"] for i in instancias] == ["i1", "i2"]


def test_resolver_chave_ssh_reaproveita_existente(monkeypatch, tmp_path):
    def _get(url, params=None, **kwargs):
        return _RespostaFalsa(
            200, {"ssh_keys": [{"id": "sk-1", "name": "qion_deploy"}], "meta": {"links": {"next": ""}}}
        )

    chamadas_post = []
    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    monkeypatch.setattr(vultr_api.httpx, "post", lambda *a, **k: chamadas_post.append((a, k)))

    resultado = vultr_api.resolver_chave_ssh(_CHAVE_TESTE, "qion_deploy", tmp_path / "qion_deploy.pub")

    assert resultado == "sk-1"
    assert chamadas_post == []


def test_resolver_chave_ssh_cria_quando_ausente(monkeypatch, tmp_path):
    caminho_publica = tmp_path / "qion_deploy.pub"
    caminho_publica.write_text("ssh-ed25519 AAAAchave qion_deploy\n")

    _sem_chaves = {"ssh_keys": [], "meta": {"links": {"next": ""}}}
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, params=None, **k: _RespostaFalsa(200, _sem_chaves))
    capturado = {}

    def _post(url, json=None, **kwargs):
        capturado["json"] = json
        return _RespostaFalsa(201, {"ssh_key": {"id": "sk-novo"}})

    monkeypatch.setattr(vultr_api.httpx, "post", _post)

    resultado = vultr_api.resolver_chave_ssh(_CHAVE_TESTE, "qion_deploy", caminho_publica)

    assert resultado == "sk-novo"
    assert capturado["json"]["name"] == "qion_deploy"
    assert capturado["json"]["ssh_key"] == "ssh-ed25519 AAAAchave qion_deploy"


def test_resolver_chave_ssh_arquivo_ausente_levanta_erro(monkeypatch, tmp_path):
    _sem_chaves = {"ssh_keys": [], "meta": {"links": {"next": ""}}}
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, params=None, **k: _RespostaFalsa(200, _sem_chaves))
    with pytest.raises(vultr_api.VultrError):
        vultr_api.resolver_chave_ssh(_CHAVE_TESTE, "qion_deploy", tmp_path / "nao-existe.pub")


def test_preco_hora_plano_divide_por_672(monkeypatch):
    monkeypatch.setattr(
        vultr_api.httpx,
        "get",
        lambda url, **k: _RespostaFalsa(200, {"plans": [{"id": "vc2-1c-2gb", "monthly_cost": 12.0}]}),
    )
    preco = vultr_api.preco_hora_plano(_CHAVE_TESTE, "vc2-1c-2gb")
    assert preco == pytest.approx(12.0 / 672)


def test_preco_hora_plano_nao_encontrado_levanta_erro(monkeypatch):
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(200, {"plans": []}))
    with pytest.raises(vultr_api.VultrError, match="vc2-1c-2gb"):
        vultr_api.preco_hora_plano(_CHAVE_TESTE, "vc2-1c-2gb")


def test_criar_instancia_com_snapshot_nao_envia_os_id(monkeypatch):
    capturado = {}

    def _post(url, json=None, **kwargs):
        capturado["json"] = json
        return _RespostaFalsa(202, {"instance": {"id": "inst-1"}})

    monkeypatch.setattr(vultr_api.httpx, "post", _post)
    instance_id = vultr_api.criar_instancia(
        _CHAVE_TESTE,
        nome="clientea-qion",
        regiao="sao",
        plano="vc2-1c-2gb",
        ssh_key_id="sk-1",
        user_data_b64="ZmFrZQ==",
        snapshot_id="snap-123",
    )

    assert instance_id == "inst-1"
    assert capturado["json"]["snapshot_id"] == "snap-123"
    assert "os_id" not in capturado["json"]
    assert capturado["json"]["backups"] == "disabled"


def test_criar_instancia_sem_snapshot_envia_os_id_1743(monkeypatch):
    capturado = {}

    def _post(url, json=None, **kwargs):
        capturado["json"] = json
        return _RespostaFalsa(202, {"instance": {"id": "inst-2"}})

    monkeypatch.setattr(vultr_api.httpx, "post", _post)
    vultr_api.criar_instancia(
        _CHAVE_TESTE,
        nome="clientea-prova",
        regiao="sao",
        plano="vc2-1c-2gb",
        ssh_key_id="sk-1",
        user_data_b64="ZmFrZQ==",
    )

    assert capturado["json"]["os_id"] == 1743
    assert "snapshot_id" not in capturado["json"]


def test_aguardar_instancia_retorna_ip_quando_pronta(monkeypatch):
    respostas = [
        _RespostaFalsa(200, {"instance": {"status": "pending", "power_status": "starting", "main_ip": "0.0.0.0"}}),
        _RespostaFalsa(200, {"instance": {"status": "active", "power_status": "running", "main_ip": "203.0.113.5"}}),
    ]
    sonos = []
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: respostas.pop(0))

    ip = vultr_api.aguardar_instancia(_CHAVE_TESTE, "inst-1", tentativas=5, intervalo_s=1, dormir=sonos.append)

    assert ip == "203.0.113.5"
    assert sonos == [1]


def test_aguardar_instancia_estoura_tentativas(monkeypatch):
    _pendente = {"instance": {"status": "pending", "power_status": "starting", "main_ip": "0.0.0.0"}}
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(200, _pendente))
    with pytest.raises(vultr_api.VultrError):
        vultr_api.aguardar_instancia(_CHAVE_TESTE, "inst-1", tentativas=2, intervalo_s=1, dormir=lambda _s: None)


def test_destruir_instancia_confirmada(monkeypatch):
    monkeypatch.setattr(vultr_api.httpx, "delete", lambda url, **k: _RespostaFalsa(204))
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(404))

    assert vultr_api.destruir_instancia(_CHAVE_TESTE, "inst-1") is True


def test_destruir_instancia_nao_confirmada(monkeypatch):
    monkeypatch.setattr(vultr_api.httpx, "delete", lambda url, **k: _RespostaFalsa(204))
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(200, {"instance": {"id": "inst-1"}}))

    assert vultr_api.destruir_instancia(_CHAVE_TESTE, "inst-1") is False


def test_listar_planos_pagina_duas_paginas(monkeypatch):
    respostas = [
        _RespostaFalsa(200, {"plans": [{"id": "p1"}], "meta": {"links": {"next": "cursor123"}}}),
        _RespostaFalsa(200, {"plans": [{"id": "p2"}], "meta": {"links": {"next": ""}}}),
    ]

    def _get(url, params=None, **kwargs):
        return respostas.pop(0)

    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    planos = vultr_api.listar_planos(_CHAVE_TESTE)

    assert [p["id"] for p in planos] == ["p1", "p2"]


def test_preco_hora_plano_acha_plano_na_segunda_pagina(monkeypatch):
    respostas = [
        _RespostaFalsa(200, {"plans": [{"id": "vc2-1c-1gb", "monthly_cost": 5.0}], "meta": {"links": {"next": "c2"}}}),
        _RespostaFalsa(200, {"plans": [{"id": "vc2-1c-2gb", "monthly_cost": 12.0}], "meta": {"links": {"next": ""}}}),
    ]

    def _get(url, params=None, **kwargs):
        return respostas.pop(0)

    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    preco = vultr_api.preco_hora_plano(_CHAVE_TESTE, "vc2-1c-2gb")

    assert preco == pytest.approx(12.0 / 672)


def test_planos_disponiveis_le_available_plans(monkeypatch):
    monkeypatch.setattr(
        vultr_api.httpx,
        "get",
        lambda url, **k: _RespostaFalsa(200, {"available_plans": ["vc2-1c-2gb", "vc2-2c-4gb"]}),
    )

    disponiveis = vultr_api.planos_disponiveis(_CHAVE_TESTE, "sao")

    assert disponiveis == {"vc2-1c-2gb", "vc2-2c-4gb"}


_PLANOS_TESTE = [
    {"id": "vc2-1c-1gb", "type": "vc2", "ram": 1024, "monthly_cost": 6.0},
    {"id": "vc2-1c-2gb", "type": "vc2", "ram": 2048, "monthly_cost": 12.0},
    {"id": "vc2-2c-4gb", "type": "vc2", "ram": 4096, "monthly_cost": 24.0},
    {"id": "vhf-1c-2gb", "type": "vhf", "ram": 2048, "monthly_cost": 15.0},
    {"id": "vdc-1c-2gb", "type": "vdc", "ram": 2048, "monthly_cost": 10.0},
]


def test_escolher_plano_prefere_sao_quando_disponivel(monkeypatch):
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: _PLANOS_TESTE, raising=False)
    monkeypatch.setattr(
        vultr_api,
        "planos_disponiveis",
        lambda _chave, regiao: {"vc2-1c-2gb", "vhf-1c-2gb"} if regiao == "sao" else set(),
        raising=False,
    )

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert regiao == "sao"
    assert plano["id"] == "vc2-1c-2gb"


def test_escolher_plano_cai_para_scl_depois_mia(monkeypatch):
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: _PLANOS_TESTE, raising=False)

    def _disponiveis(_chave, regiao):
        return {"vc2-1c-2gb"} if regiao == "mia" else set()

    monkeypatch.setattr(vultr_api, "planos_disponiveis", _disponiveis, raising=False)

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert regiao == "mia"
    assert plano["id"] == "vc2-1c-2gb"


def test_escolher_plano_levanta_erro_quando_nenhuma_regiao_tem(monkeypatch):
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: _PLANOS_TESTE, raising=False)
    monkeypatch.setattr(vultr_api, "planos_disponiveis", lambda _chave, regiao: set(), raising=False)

    with pytest.raises(vultr_api.VultrError):
        vultr_api.escolher_plano(_CHAVE_TESTE)


def test_escolher_plano_2gb_desempate_por_custo_depois_id(monkeypatch):
    planos = [
        {"id": "d-plan", "type": "vc2", "ram": 4096, "monthly_cost": 5.0},
        {"id": "b-plan", "type": "vc2", "ram": 2048, "monthly_cost": 10.0},
        {"id": "a-plan", "type": "vc2", "ram": 2048, "monthly_cost": 10.0},
        {"id": "c-plan", "type": "vc2", "ram": 2048, "monthly_cost": 12.0},
    ]
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: planos, raising=False)
    monkeypatch.setattr(
        vultr_api, "planos_disponiveis", lambda _chave, regiao: {p["id"] for p in planos}, raising=False
    )

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert regiao == "sao"
    assert plano["id"] == "a-plan"


def test_escolher_plano_2gb_em_scl_vence_plano_maior_em_sao(monkeypatch):
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: _PLANOS_TESTE, raising=False)
    disponiveis = {"sao": {"vc2-2c-4gb"}, "scl": {"vc2-1c-2gb"}}
    monkeypatch.setattr(
        vultr_api, "planos_disponiveis", lambda _chave, regiao: disponiveis.get(regiao, set()), raising=False
    )

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)
    assert (regiao, plano["id"]) == ("scl", "vc2-1c-2gb")


def test_escolher_plano_sem_2gb_usa_menor_ram_acima_na_ordem_das_regioes(monkeypatch):
    planos = [
        {"id": "g8-plan", "type": "vc2", "ram": 8192, "monthly_cost": 20.0},
        {"id": "g4-plan", "type": "vc2", "ram": 4096, "monthly_cost": 24.0},
    ]
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: planos, raising=False)
    disponiveis = {"sao": {"g8-plan", "g4-plan"}, "scl": {"g4-plan"}}
    monkeypatch.setattr(
        vultr_api, "planos_disponiveis", lambda _chave, regiao: disponiveis.get(regiao, set()), raising=False
    )

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert (regiao, plano["id"]) == ("sao", "g4-plan")


def test_escolher_plano_consulta_disponibilidade_uma_vez_por_regiao(monkeypatch):
    planos = [{"id": "g4-plan", "type": "vc2", "ram": 4096, "monthly_cost": 24.0}]
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: planos, raising=False)
    consultas = []

    def _disponiveis(_chave, regiao):
        consultas.append(regiao)
        return {"g4-plan"} if regiao == "mia" else set()

    monkeypatch.setattr(vultr_api, "planos_disponiveis", _disponiveis, raising=False)

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert (regiao, plano["id"]) == ("mia", "g4-plan")
    assert sorted(consultas) == ["mia", "sao", "scl"]


def test_escolher_plano_usa_planos_recebidos_sem_listar(monkeypatch):
    def _proibido(_chave):
        raise AssertionError("listar_planos não deveria ser chamado")

    monkeypatch.setattr(vultr_api, "listar_planos", _proibido, raising=False)
    monkeypatch.setattr(vultr_api, "planos_disponiveis", lambda _chave, regiao: {"vc2-1c-2gb"}, raising=False)

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE, planos=_PLANOS_TESTE)

    assert (regiao, plano["id"]) == ("sao", "vc2-1c-2gb")


def test_plano_por_id_e_preco_hora():
    assert vultr_api.plano_por_id(_PLANOS_TESTE, "vc2-1c-2gb")["monthly_cost"] == 12.0
    with pytest.raises(vultr_api.VultrError, match="Plano não encontrado"):
        vultr_api.plano_por_id(_PLANOS_TESTE, "inexistente")
    assert vultr_api.preco_hora({"monthly_cost": 12.0}) == 12.0 / 672


def test_escolher_plano_ignora_ram_baixa_tipo_fora_e_indisponivel(monkeypatch):
    monkeypatch.setattr(vultr_api, "listar_planos", lambda _chave: _PLANOS_TESTE, raising=False)
    monkeypatch.setattr(
        vultr_api,
        "planos_disponiveis",
        lambda _chave, regiao: {p["id"] for p in _PLANOS_TESTE} if regiao == "sao" else set(),
        raising=False,
    )

    regiao, plano = vultr_api.escolher_plano(_CHAVE_TESTE)

    assert regiao == "sao"
    assert plano["id"] == "vc2-1c-2gb"


def test_resolver_regiao_plano_sem_regiao_nem_plano_usa_escolha_automatica(monkeypatch):
    monkeypatch.setattr(
        vultr_api,
        "escolher_plano",
        lambda _chave, regioes=None, planos=None: ("scl", {"id": "vc2-1c-2gb"}),
        raising=False,
    )

    regiao, plano = vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "", "")

    assert (regiao, plano) == ("scl", "vc2-1c-2gb")


def test_resolver_regiao_plano_so_regiao_restringe_escolha(monkeypatch):
    capturado = {}

    def _escolher(_chave, regioes=None, planos=None):
        capturado["regioes"] = regioes
        return regioes[0], {"id": "vc2-1c-2gb"}

    monkeypatch.setattr(vultr_api, "escolher_plano", _escolher, raising=False)

    regiao, plano = vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "mia", "")

    assert (regiao, plano) == ("mia", "vc2-1c-2gb")
    assert capturado["regioes"] == ("mia",)


def test_resolver_regiao_plano_repassa_planos(monkeypatch):
    capturado = {}

    def _escolher(_chave, regioes=None, planos=None):
        capturado["planos"] = planos
        return "sao", {"id": "vc2-1c-2gb"}

    monkeypatch.setattr(vultr_api, "escolher_plano", _escolher, raising=False)
    lista = list(_PLANOS_TESTE)

    vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "", "", planos=lista)

    assert capturado["planos"] is lista


def test_resolver_regiao_plano_regiao_e_plano_disponivel_devolve_os_dois(monkeypatch):
    monkeypatch.setattr(vultr_api, "planos_disponiveis", lambda _chave, regiao: {"vc2-1c-2gb"}, raising=False)

    regiao, plano = vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "sao", "vc2-1c-2gb")

    assert (regiao, plano) == ("sao", "vc2-1c-2gb")


def test_resolver_regiao_plano_indisponivel_na_regiao_levanta_erro_com_regiao_e_plano(monkeypatch):
    monkeypatch.setattr(vultr_api, "planos_disponiveis", lambda _chave, regiao: {"outro-plano"}, raising=False)

    with pytest.raises(vultr_api.VultrError) as exc:
        vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "sao", "vc2-1c-2gb")

    assert "sao" in str(exc.value)
    assert "vc2-1c-2gb" in str(exc.value)


def test_resolver_regiao_plano_plano_sem_regiao_levanta_erro():
    with pytest.raises(vultr_api.VultrError):
        vultr_api.resolver_regiao_plano(_CHAVE_TESTE, "", "vc2-1c-2gb")


def _get_com_falhas(falhas, resposta):
    chamadas = []

    def _get(url, **kwargs):
        chamadas.append(url)
        if len(chamadas) <= len(falhas):
            raise falhas[len(chamadas) - 1]
        return resposta

    return _get, chamadas


def test_get_tenta_de_novo_em_erro_de_transporte_com_espera_crescente(monkeypatch):
    falhas = [vultr_api.httpx.ReadTimeout("lento"), vultr_api.httpx.ConnectError("caiu")]
    _get, chamadas = _get_com_falhas(falhas, _RespostaFalsa(200, {"plans": [{"id": "p1"}]}))
    esperas = []
    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    monkeypatch.setattr(vultr_api, "_esperar", esperas.append)

    planos = vultr_api.listar_planos(_CHAVE_TESTE)

    assert [p["id"] for p in planos] == ["p1"]
    assert len(chamadas) == 3
    assert esperas == [2, 4]


def test_get_esgota_tentativas_vira_vultr_error_sem_chave(monkeypatch):
    falhas = [vultr_api.httpx.ReadTimeout("lento")] * 3
    _get, chamadas = _get_com_falhas(falhas, _RespostaFalsa(200, {}))
    esperas = []
    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    monkeypatch.setattr(vultr_api, "_esperar", esperas.append)

    with pytest.raises(vultr_api.VultrError) as erro:
        vultr_api.listar_planos(_CHAVE_TESTE)

    assert "3 tentativas" in str(erro.value)
    assert "ReadTimeout" in str(erro.value)
    assert _CHAVE_TESTE not in str(erro.value)
    assert len(chamadas) == 3
    assert esperas == [2, 4]


def test_get_erro_http_fora_de_transporte_vira_vultr_error_sem_repetir(monkeypatch):
    falhas = [vultr_api.httpx.DecodingError("corpo inválido")]
    _get, chamadas = _get_com_falhas(falhas, _RespostaFalsa(200, {}))
    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    monkeypatch.setattr(vultr_api, "_esperar", lambda _s: None)

    with pytest.raises(vultr_api.VultrError):
        vultr_api.planos_disponiveis(_CHAVE_TESTE, "sao")

    assert len(chamadas) == 1


def test_aguardar_instancia_tolera_timeout_isolado(monkeypatch):
    pronta = {"instance": {"status": "active", "power_status": "running", "main_ip": "203.0.113.5"}}
    _get, _chamadas = _get_com_falhas([vultr_api.httpx.ReadTimeout("lento")], _RespostaFalsa(200, pronta))
    monkeypatch.setattr(vultr_api.httpx, "get", _get)
    monkeypatch.setattr(vultr_api, "_esperar", lambda _s: None)

    ip = vultr_api.aguardar_instancia(_CHAVE_TESTE, "inst-1", tentativas=2, intervalo_s=1, dormir=lambda _s: None)

    assert ip == "203.0.113.5"


def test_post_ssh_key_erro_de_transporte_vira_vultr_error_sem_repetir(monkeypatch, tmp_path):
    publica = tmp_path / "chave.pub"
    publica.write_text("ssh-ed25519 AAAAteste qion", encoding="utf-8")
    posts = []

    def _post(*_a, **_k):
        posts.append(1)
        raise vultr_api.httpx.ReadTimeout("lento")

    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(200, {"ssh_keys": []}))
    monkeypatch.setattr(vultr_api.httpx, "post", _post)

    with pytest.raises(vultr_api.VultrError):
        vultr_api.resolver_chave_ssh(_CHAVE_TESTE, "qion_deploy", publica)

    assert posts == [1]


_ARGS_CRIAR = {"nome": "clienteteste-qion", "regiao": "sao", "plano": "vc2-1c-2gb", "ssh_key_id": "sk-1"}


def _criar_com_timeout(monkeypatch, listagens):
    posts = []

    def _post(*_a, **_k):
        posts.append(1)
        raise vultr_api.httpx.ReadTimeout("lento")

    monkeypatch.setattr(vultr_api.httpx, "post", _post)
    monkeypatch.setattr(vultr_api.httpx, "get", lambda url, **k: _RespostaFalsa(200, {"instances": listagens.pop(0)}))
    monkeypatch.setattr(vultr_api, "_esperar", lambda _s: None)
    return posts


def test_criar_instancia_timeout_localiza_instancia_pelo_label_sem_repetir_post(monkeypatch):
    listagens = [[], [{"id": "inst-9", "label": "clienteteste-qion"}, {"id": "inst-1", "label": "outro-qion"}]]
    posts = _criar_com_timeout(monkeypatch, listagens)

    instance_id = vultr_api.criar_instancia(_CHAVE_TESTE, user_data_b64="eA==", **_ARGS_CRIAR)

    assert instance_id == "inst-9"
    assert posts == [1]


def test_criar_instancia_timeout_sem_instancia_levanta_erro_com_aviso(monkeypatch):
    posts = _criar_com_timeout(monkeypatch, [[], [], []])

    with pytest.raises(vultr_api.VultrError) as erro:
        vultr_api.criar_instancia(_CHAVE_TESTE, user_data_b64="eA==", **_ARGS_CRIAR)

    assert "RECURSO ÓRFÃO" in str(erro.value)
    assert _CHAVE_TESTE not in str(erro.value)
    assert posts == [1]


def test_destruir_instancia_erro_de_transporte_no_delete_vira_vultr_error(monkeypatch):
    def _delete(*_a, **_k):
        raise vultr_api.httpx.ConnectError("caiu")

    monkeypatch.setattr(vultr_api.httpx, "delete", _delete)

    with pytest.raises(vultr_api.VultrError):
        vultr_api.destruir_instancia(_CHAVE_TESTE, "inst-1")
