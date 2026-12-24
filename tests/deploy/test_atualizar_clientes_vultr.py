import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "atualizar_clientes_vultr.py"
_spec = importlib.util.spec_from_file_location("atualizar_clientes_vultr", _MODULO_PATH)
atualizar_clientes_vultr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(atualizar_clientes_vultr)


def test_ler_clientes_retorna_lista_quando_json_valido(tmp_path):
    caminho = tmp_path / "clientes.json"
    caminho.write_text(
        json.dumps([{"slug": "clientea", "ip": "203.0.113.10", "hostname": "app.clientea.com"}]),
        encoding="utf-8",
    )

    clientes = atualizar_clientes_vultr._ler_clientes(caminho)

    assert clientes == [{"slug": "clientea", "ip": "203.0.113.10", "hostname": "app.clientea.com"}]


def test_ler_clientes_levanta_erro_quando_falta_campo_obrigatorio(tmp_path):
    caminho = tmp_path / "clientes.json"
    caminho.write_text(json.dumps([{"slug": "clientea", "ip": "203.0.113.10"}]), encoding="utf-8")

    with pytest.raises(atualizar_clientes_vultr.AtualizacaoError):
        atualizar_clientes_vultr._ler_clientes(caminho)


def test_atualizar_cliente_retorna_false_quando_ssh_falha(monkeypatch):
    def _fake_rodar_ssh(*_args, **_kwargs):
        raise atualizar_clientes_vultr.AtualizacaoError("SSH falhou em 203.0.113.10: conexão recusada")

    monkeypatch.setattr(atualizar_clientes_vultr, "_rodar_ssh", _fake_rodar_ssh)

    resultado = atualizar_clientes_vultr._atualizar_cliente(
        {"slug": "clientea", "ip": "203.0.113.10", "hostname": "app.clientea.com"}, "v1.25.0", "~/.ssh/qion_deploy"
    )

    assert resultado is False


def test_atualizar_cliente_retorna_false_quando_health_nunca_fica_200(monkeypatch):
    monkeypatch.setattr(atualizar_clientes_vultr, "_atualizar_release", lambda *_a, **_k: None)
    monkeypatch.setattr(atualizar_clientes_vultr, "_verificar_health", lambda *_a, **_k: False)

    resultado = atualizar_clientes_vultr._atualizar_cliente(
        {"slug": "clientea", "ip": "203.0.113.10", "hostname": "app.clientea.com"}, "v1.25.0", "~/.ssh/qion_deploy"
    )

    assert resultado is False


def test_atualizar_cliente_retorna_true_quando_release_e_health_ok(monkeypatch):
    monkeypatch.setattr(atualizar_clientes_vultr, "_atualizar_release", lambda *_a, **_k: None)
    monkeypatch.setattr(atualizar_clientes_vultr, "_verificar_health", lambda *_a, **_k: True)

    resultado = atualizar_clientes_vultr._atualizar_cliente(
        {"slug": "clientea", "ip": "203.0.113.10", "hostname": "app.clientea.com"}, "v1.25.0", "~/.ssh/qion_deploy"
    )

    assert resultado is True


def test_verificar_health_retorna_true_na_segunda_tentativa(monkeypatch):
    respostas = [503, 200]

    class _FakeResponse:
        def __init__(self, status_code):
            self.status_code = status_code

    def _fake_get(*_args, **_kwargs):
        return _FakeResponse(respostas.pop(0))

    monkeypatch.setattr(atualizar_clientes_vultr.httpx, "get", _fake_get)
    monkeypatch.setattr(atualizar_clientes_vultr.time, "sleep", lambda _s: None)

    assert atualizar_clientes_vultr._verificar_health("app.clientea.com", tentativas=3) is True


def test_verificar_health_confere_identity_login(monkeypatch):
    urls = []

    class _FakeResponse:
        status_code = 200

    def _fake_get(url, **_kwargs):
        urls.append(url)
        return _FakeResponse()

    monkeypatch.setattr(atualizar_clientes_vultr.httpx, "get", _fake_get)
    monkeypatch.setattr(atualizar_clientes_vultr.time, "sleep", lambda _s: None)

    assert atualizar_clientes_vultr._verificar_health("app.clientea.com", tentativas=1) is True
    assert urls == ["https://app.clientea.com/identity/login"]


def test_atualizar_release_recopia_nginx_depois_do_restart(monkeypatch):
    comandos = []
    monkeypatch.setattr(atualizar_clientes_vultr, "_rodar_ssh", lambda _ip, comando, _chave: comandos.append(comando))

    atualizar_clientes_vultr._atualizar_release("203.0.113.10", "v1.25.0", "~/.ssh/qion_deploy")

    assert len(comandos) == 1
    posicao_restart = comandos[0].find("systemctl restart qion")
    posicao_nginx = comandos[0].find("bash /opt/qion/deploy/atualizar-nginx-conf.sh")
    assert -1 < posicao_restart < posicao_nginx


def test_rodar_ssh_desiste_da_conexao_em_15_s(monkeypatch):
    chamadas = []

    def _run(cmd, **_kwargs):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(atualizar_clientes_vultr.subprocess, "run", _run)

    atualizar_clientes_vultr._rodar_ssh("203.0.113.10", "true", "~/.ssh/qion_deploy")

    cmd = chamadas[0]
    assert "ConnectTimeout=15" in cmd
    assert cmd[cmd.index("ConnectTimeout=15") - 1] == "-o"


def test_atualizar_release_confere_segredo_da_tag_nova_antes_do_checkout(monkeypatch):
    comandos = []
    monkeypatch.setattr(atualizar_clientes_vultr, "_rodar_ssh", lambda _ip, comando, _chave: comandos.append(comando))

    atualizar_clientes_vultr._atualizar_release("203.0.113.10", "v1.25.0", "~/.ssh/qion_deploy")

    conferencia = (
        "sudo -u qion git show v1.25.0:deploy/conferir_segredo_de_sessao.py "
        "| sudo -u qion venv/bin/python -I - /opt/qion/.env"
    )
    posicao_fetch = comandos[0].find("sudo -u qion git fetch --tags")
    posicao_conferencia = comandos[0].find(conferencia)
    posicao_checkout = comandos[0].find("sudo -u qion git checkout v1.25.0")
    assert -1 < posicao_fetch < posicao_conferencia < posicao_checkout
