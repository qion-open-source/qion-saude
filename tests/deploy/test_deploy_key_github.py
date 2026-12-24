import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "deploy_key_github.py"
_spec = importlib.util.spec_from_file_location("deploy_key_github", _MODULO_PATH)
deploy_key_github = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deploy_key_github)


def test_repo_git_usa_padrao_sem_variavel(monkeypatch):
    monkeypatch.delenv("QION_REPO_GIT", raising=False)
    assert deploy_key_github.repo_git() == "ACAMODESTO/qion"


def test_repo_git_usa_variavel_quando_definida(monkeypatch):
    monkeypatch.setenv("QION_REPO_GIT", "outra-org/qion")
    assert deploy_key_github.repo_git() == "outra-org/qion"


def test_url_git_ssh():
    assert deploy_key_github.url_git_ssh("ACAMODESTO/qion") == "git@github.com:ACAMODESTO/qion.git"


def test_gerar_par_chave_formato_openssh_e_pares_distintos():
    privada, publica = deploy_key_github.gerar_par_chave("clienteteste-qion")
    assert privada.startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert privada.rstrip().endswith("-----END OPENSSH PRIVATE KEY-----")
    assert publica.startswith("ssh-ed25519 ")
    assert publica.endswith(" clienteteste-qion")
    outra_privada, outra_publica = deploy_key_github.gerar_par_chave("clienteteste-qion")
    assert (outra_privada, outra_publica) != (privada, publica)


class _RespostaFalsa:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _ClienteHttpFalso:
    def __init__(self, payload):
        self._payload = payload
        self.urls = []

    def get(self, url, **_kwargs):
        self.urls.append(url)
        return _RespostaFalsa(self._payload)


def test_known_hosts_github_monta_linhas_a_partir_de_meta():
    cliente = _ClienteHttpFalso({"ssh_keys": ["ssh-ed25519 AAAAchave1", "ecdsa-sha2-nistp256 AAAAchave2"]})
    known_hosts = deploy_key_github.known_hosts_github(cliente)
    assert cliente.urls == ["https://api.github.com/meta"]
    assert known_hosts.splitlines() == [
        "github.com ssh-ed25519 AAAAchave1",
        "github.com ecdsa-sha2-nistp256 AAAAchave2",
    ]


def test_known_hosts_github_lista_vazia_levanta_erro():
    with pytest.raises(deploy_key_github.DeployKeyError, match="ssh_keys"):
        deploy_key_github.known_hosts_github(_ClienteHttpFalso({"ssh_keys": []}))


def _run_falso(chamadas, returncode=0, stdout="", stderr=""):
    def _run(cmd, **kwargs):
        chamadas.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)

    return _run


def test_registrar_deploy_key_envia_read_only_pela_entrada_padrao(monkeypatch):
    chamadas = []
    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run_falso(chamadas, stdout='{"id": 4242}'))
    _privada, publica = deploy_key_github.gerar_par_chave("clienteteste-qion")

    key_id = deploy_key_github.registrar_deploy_key("ACAMODESTO/qion", "clienteteste-qion", publica)

    assert key_id == 4242
    cmd, kwargs = chamadas[0]
    assert cmd[:4] == ["gh", "api", "-X", "POST"]
    assert "repos/ACAMODESTO/qion/keys" in cmd
    assert publica not in " ".join(cmd)
    corpo = json.loads(kwargs["input"])
    assert corpo == {"title": "clienteteste-qion", "key": publica, "read_only": True}


def test_registrar_deploy_key_erro_do_gh_nao_expoe_chave(monkeypatch):
    _privada, publica = deploy_key_github.gerar_par_chave("clienteteste-qion")
    chamadas = []
    stderr = f"HTTP 422: key is already in use ({publica})"
    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run_falso(chamadas, returncode=1, stderr=stderr))

    with pytest.raises(deploy_key_github.DeployKeyError) as exc:
        deploy_key_github.registrar_deploy_key("ACAMODESTO/qion", "clienteteste-qion", publica)

    assert "clienteteste-qion" in str(exc.value)
    assert publica not in str(exc.value)
    assert publica.split()[1] not in str(exc.value)


def test_remover_deploy_key_chama_delete(monkeypatch):
    chamadas = []
    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run_falso(chamadas))

    assert deploy_key_github.remover_deploy_key("ACAMODESTO/qion", 4242) is True
    cmd, _kwargs = chamadas[0]
    assert cmd == ["gh", "api", "-X", "DELETE", "repos/ACAMODESTO/qion/keys/4242"]


def test_remover_deploy_key_falha_e_melhor_esforco(monkeypatch):
    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run_falso([], returncode=1, stderr="HTTP 404"))
    assert deploy_key_github.remover_deploy_key("ACAMODESTO/qion", 4242) is False


def test_listar_deploy_keys_pagina_ate_um_lote_menor(monkeypatch):
    chamadas = []
    paginas = [
        json.dumps([{"id": 1, "title": "a-qion", "key": "ssh-ed25519 AAAA1"}, {"id": 2, "title": "b-qion"}]),
        json.dumps([{"id": 3, "title": "c-qion"}]),
    ]

    def _run(cmd, **_kwargs):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=paginas.pop(0), stderr="")

    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run)

    chaves = deploy_key_github.listar_deploy_keys("ACAMODESTO/qion", por_pagina=2)

    assert chaves == [{"id": 1, "title": "a-qion"}, {"id": 2, "title": "b-qion"}, {"id": 3, "title": "c-qion"}]
    assert chamadas == [
        ["gh", "api", "repos/ACAMODESTO/qion/keys?per_page=2&page=1"],
        ["gh", "api", "repos/ACAMODESTO/qion/keys?per_page=2&page=2"],
    ]


def test_listar_deploy_keys_erro_do_gh_levanta(monkeypatch):
    monkeypatch.setattr(deploy_key_github.subprocess, "run", _run_falso([], returncode=1, stderr="HTTP 403"))

    with pytest.raises(deploy_key_github.DeployKeyError, match="listar"):
        deploy_key_github.listar_deploy_keys("ACAMODESTO/qion")


def test_substituir_multilinha_indenta_no_recuo_do_marcador():
    conteudo = "a:\n  b: |\n    __X__\nc: 1\n"
    resultado = deploy_key_github.substituir_multilinha(conteudo, "__X__", "linha1\nlinha2\n")
    assert resultado == "a:\n  b: |\n    linha1\n    linha2\nc: 1\n"
