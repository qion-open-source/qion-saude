import importlib.util
import subprocess
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"


def _carregar(nome):
    spec = importlib.util.spec_from_file_location(nome, _DEPLOY / f"{nome}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _run_falso(chamadas):
    def _run(cmd, **kwargs):
        chamadas.append(kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout='{"id": 1}', stderr="")

    return _run


def _afirmar_utf8(kwargs):
    assert kwargs.get("text") is True
    assert kwargs.get("encoding") == "utf-8"
    assert kwargs.get("errors") == "replace"


def test_atualizar_clientes_rodar_ssh_usa_utf8(monkeypatch):
    modulo = _carregar("atualizar_clientes_vultr")
    chamadas = []
    monkeypatch.setattr(modulo.subprocess, "run", _run_falso(chamadas))
    modulo._rodar_ssh("203.0.113.10", "true", "chave")
    _afirmar_utf8(chamadas[0])


def test_deploy_key_registrar_usa_utf8(monkeypatch):
    modulo = _carregar("deploy_key_github")
    chamadas = []
    monkeypatch.setattr(modulo.subprocess, "run", _run_falso(chamadas))
    modulo.registrar_deploy_key("org/repo", "titulo", "ssh-ed25519 AAAA")
    _afirmar_utf8(chamadas[0])


def test_deploy_key_remover_usa_utf8(monkeypatch):
    modulo = _carregar("deploy_key_github")
    chamadas = []
    monkeypatch.setattr(modulo.subprocess, "run", _run_falso(chamadas))
    modulo.remover_deploy_key("org/repo", 1)
    _afirmar_utf8(chamadas[0])


def test_provisionar_cliente_rodar_doctl_usa_utf8(monkeypatch):
    modulo = _carregar("provisionar_cliente")
    chamadas = []
    monkeypatch.setattr(modulo.subprocess, "run", _run_falso(chamadas))
    modulo._rodar_doctl("compute", "droplet", "list")
    _afirmar_utf8(chamadas[0])


@pytest.mark.parametrize("nome", ["atualizar_clientes_vultr", "instalar_origin_ca", "origin_ca_cloudflare"])
def test_main_prepara_console_antes_do_primeiro_print(monkeypatch, nome):
    modulo = _carregar(nome)
    chamadas = []
    monkeypatch.setattr(modulo.provisionamento_comum, "preparar_console", lambda: chamadas.append(1))
    monkeypatch.setattr("sys.argv", [nome])
    with pytest.raises(SystemExit):
        modulo.main()
    assert chamadas == [1]
