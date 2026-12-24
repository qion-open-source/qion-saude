import importlib.util
import io
import subprocess
import sys
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "listar_clientes_provedores.py"
_spec = importlib.util.spec_from_file_location("listar_clientes_provedores", _MODULO_PATH)
listar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(listar)


def test_classificar_qion_app_classico():
    assert listar._classificar("qion-app") == "Clássico"


def test_classificar_sufixo_qion_multicliente():
    assert listar._classificar("exemplo-qion") == "Multicliente"


def test_classificar_prova_ignorado():
    assert listar._classificar("prova202609281200-prova") is None


def test_classificar_outro_nome_ignorado():
    assert listar._classificar("qion-builder") is None


def test_main_lista_duas_contas_vultr_e_digitalocean(monkeypatch, capsys):
    cp = listar.contas_provedor
    va = listar.vultr_api

    monkeypatch.setattr(cp, "listar_contas", lambda: ["clientea", "clienteb"])

    def _carregar_conta(conta):
        if conta == "clientea":
            return {"PROVEDOR": "vultr", "VULTR_API_KEY": "chave-vultr-teste"}
        return {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "token-do-teste"}

    monkeypatch.setattr(cp, "carregar_conta", _carregar_conta)
    monkeypatch.setattr(
        va,
        "listar_instancias",
        lambda _chave: [
            {"label": "clientea-qion", "id": "i1", "main_ip": "203.0.113.1", "status": "active"},
            {"label": "prova202609281200-prova", "id": "i2", "main_ip": "203.0.113.2", "status": "active"},
            {"label": "qion-builder", "id": "i3", "main_ip": "203.0.113.3", "status": "active"},
        ],
    )

    chamadas = []

    def _run_falso(cmd, **kwargs):
        chamadas.append((cmd, kwargs))
        saida = "d1\tqion-app\t203.0.113.9\tactive\nd2\tclientex-prova\t203.0.113.10\tactive\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=saida, stderr="")

    monkeypatch.setattr(listar.subprocess, "run", _run_falso)

    assert listar.main([]) == 0

    saida = capsys.readouterr().out
    linhas = [linha for linha in saida.splitlines() if linha.strip()]

    assert any("clientea" in linha and "clientea-qion" in linha and "Multicliente" in linha for linha in linhas)
    assert not any("prova202609281200-prova" in linha for linha in linhas)
    assert not any("qion-builder" in linha for linha in linhas)
    assert any("clienteb" in linha and "qion-app" in linha and "Clássico" in linha for linha in linhas)
    assert not any("clientex-prova" in linha for linha in linhas)

    _cmd, kwargs = chamadas[0]
    assert kwargs["env"]["DIGITALOCEAN_ACCESS_TOKEN"] == "token-do-teste"
    assert "token-do-teste" not in " ".join(chamadas[0][0])


def test_main_grava_utf8_quando_console_nao_e_utf8(monkeypatch):
    monkeypatch.setattr(listar.contas_provedor, "listar_contas", lambda: ["clienteb"])
    monkeypatch.setattr(
        listar.contas_provedor,
        "carregar_conta",
        lambda _conta: {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "token-do-teste"},
    )
    monkeypatch.setattr(
        listar.subprocess,
        "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout="d1\tqion-app\t203.0.113.9\tactive\n", stderr=""),
    )
    bruto = io.BytesIO()
    console = io.TextIOWrapper(bruto, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", console)

    assert listar.main([]) == 0

    console.flush()
    assert "Clássico".encode() in bruto.getvalue()


def test_listar_digitalocean_decodifica_doctl_em_utf8(monkeypatch):
    capturado = {}

    def _run_falso(cmd, **kwargs):
        capturado.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(listar.subprocess, "run", _run_falso)

    listar._listar_digitalocean("t")

    assert capturado["encoding"] == "utf-8"
    assert capturado["errors"] == "replace"


def test_main_conta_com_falha_reporta_e_sai_1(monkeypatch, capsys):
    cp = listar.contas_provedor
    va = listar.vultr_api

    monkeypatch.setattr(cp, "listar_contas", lambda: ["clienteboa", "clientequebrada"])

    def _carregar_conta(conta):
        if conta == "clienteboa":
            return {"PROVEDOR": "vultr", "VULTR_API_KEY": "chave-teste"}
        raise cp.ContaError("sops falhou: simulado")

    monkeypatch.setattr(cp, "carregar_conta", _carregar_conta)
    _instancia = {"label": "clienteboa-qion", "id": "i1", "main_ip": "1.2.3.4", "status": "active"}
    monkeypatch.setattr(va, "listar_instancias", lambda _chave: [_instancia])

    assert listar.main([]) == 1

    saida = capsys.readouterr().out
    assert any("clienteboa" in linha for linha in saida.splitlines())


def test_main_nenhuma_conta_sai_1(monkeypatch, caplog):
    monkeypatch.setattr(listar.contas_provedor, "listar_contas", lambda: [])

    assert listar.main([]) == 1


def test_help_mostra_o_uso_sem_listar(monkeypatch, capsys):
    chamadas = []
    monkeypatch.setattr(listar.contas_provedor, "listar_contas", lambda: chamadas.append("listar") or [])

    with pytest.raises(SystemExit) as saida:
        listar.main(["--help"])

    assert saida.value.code == 0
    assert "usage:" in capsys.readouterr().out
    assert chamadas == []


def test_argumento_desconhecido_recusado_sem_listar(monkeypatch, capsys):
    chamadas = []
    monkeypatch.setattr(listar.contas_provedor, "listar_contas", lambda: chamadas.append("listar") or [])

    with pytest.raises(SystemExit) as saida:
        listar.main(["--conta", "clientea"])

    assert saida.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err
    assert chamadas == []
