import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import app.services.certificados_icp as certificados_icp
import app.services.email.crypto as email_crypto
import app.services.pagamentos.crypto as pagamentos_crypto
import app.whatsapp.lgpd as lgpd
import tests.conftest as conftest
from app.settings import settings


@pytest.mark.parametrize(
    ("variavel", "atributo"),
    [
        ("QUION_WAPP_FERNET_KEY", "wapp_fernet_key"),
        ("QUION_EMAIL_FERNET_KEY", "email_fernet_key"),
        ("QUION_PAGAMENTOS_FERNET_KEY", "pagamentos_fernet_key"),
        ("QUION_ICP_FERNET_KEY", "icp_fernet_key"),
    ],
)
def test_chave_de_cifragem_da_suite_vem_do_conftest(variavel, atributo):
    assert getattr(settings, atributo) == conftest.CHAVES_FERNET_TESTE[variavel]


def test_cifragem_dos_quatro_modulos_nao_grava_o_env_da_raiz():
    antes = conftest._conteudo_env_da_raiz()

    lgpd.get_fernet()
    email_crypto.get_fernet()
    pagamentos_crypto.get_fernet()
    certificados_icp._get_fernet()

    assert conftest._conteudo_env_da_raiz() == antes


def test_suite_recusa_rede_de_verdade():
    assert conftest._tentativas_de_rede == []

    with pytest.raises(socket.gaierror, match="T1"):
        socket.getaddrinfo("exemplo.invalid", 443)
    with socket.socket() as sock, pytest.raises(ConnectionRefusedError, match="T1"):
        sock.connect(("192.0.2.1", 443))

    assert conftest._tentativas_de_rede == ["exemplo.invalid", "192.0.2.1"]
    conftest._tentativas_de_rede.clear()


def test_suite_deixa_passar_o_loopback():
    with socket.socket() as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen()
        with socket.create_connection(servidor.getsockname(), timeout=1):
            pass

    assert conftest._tentativas_de_rede == []


def test_suite_recusa_resolucao_por_gethostbyname():
    with pytest.raises(socket.gaierror, match="T1"):
        socket.gethostbyname("exemplo.invalid")
    with pytest.raises(socket.gaierror, match="T1"):
        socket.gethostbyname_ex("exemplo.invalid")

    assert conftest._tentativas_de_rede == ["exemplo.invalid", "exemplo.invalid"]
    conftest._tentativas_de_rede.clear()


def test_suite_deixa_resolver_o_loopback_por_gethostbyname():
    assert socket.gethostbyname("localhost").startswith("127.")
    assert conftest._tentativas_de_rede == []


def test_suite_roda_sem_proxy_no_ambiente(monkeypatch):
    # Item 19.139: com setenv, o monkeypatch devolve NO_PROXY ao estado de antes, e este teste não esconde a falta da
    # chamada no import (delenv de variável ausente não guarda nada para devolver).
    monkeypatch.setenv("NO_PROXY", "nenhum")
    monkeypatch.setenv("no_proxy", "nenhum")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")

    conftest._sem_proxy_no_ambiente()

    assert [n for n in os.environ if n.lower().endswith("_proxy") and n.lower() != "no_proxy"] == []
    assert os.environ["NO_PROXY"] == "*"


def test_ambiente_da_suite_ja_vem_sem_proxy():
    assert [n for n in os.environ if n.lower().endswith("_proxy") and n.lower() != "no_proxy"] == []
    assert os.environ.get("NO_PROXY") == "*"
    assert os.environ.get("no_proxy") == "*"


# Item 19.155: nome do repositório de fora no ambiente faz o git do teste trabalhar no repositório real.
def test_suite_roda_sem_repositorio_git_de_fora(monkeypatch, tmp_path):
    for nome in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.setenv(nome, str(tmp_path / "outro"))

    conftest._sem_git_de_fora_no_ambiente()

    assert [nome for nome in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE") if nome in os.environ] == []


# Item 19.155: o conftest.py, carregado com GIT_DIR no ambiente, tira o nome antes de qualquer teste.
def test_conftest_tira_o_git_de_fora_ao_ser_carregado(tmp_path):
    raiz = Path(conftest.__file__).resolve().parents[1]
    codigo = "import os, tests.conftest; print('GIT_DIR' in os.environ)"

    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=raiz,
        env={**os.environ, "GIT_DIR": str(tmp_path / "outro")},
        capture_output=True,
        text=True,
        check=True,
    )

    assert resultado.stdout.split() == ["False"]


def test_tentativa_de_rede_antes_do_teste_e_acusada_na_montagem(monkeypatch):
    monkeypatch.setattr(conftest, "_teste_anterior", "tests/test_a.py::test_x", raising=False)
    guarda = conftest._guarda_t1("tests/test_b.py::test_y")
    conftest._tentativas_de_rede.append("modulo.invalid")

    with pytest.raises(pytest.fail.Exception, match="antes do teste"):
        next(guarda)

    assert conftest._tentativas_de_rede == []


def test_tentativa_antes_do_teste_aponta_o_teste_anterior_do_processo(monkeypatch):
    monkeypatch.setattr(conftest, "_teste_anterior", "tests/test_a.py::test_x", raising=False)
    guarda = conftest._guarda_t1("tests/test_b.py::test_y")
    conftest._tentativas_de_rede.append("modulo.invalid")

    with pytest.raises(pytest.fail.Exception, match=r"depois de tests/test_a\.py::test_x\): modulo\.invalid"):
        next(guarda)

    assert conftest._teste_anterior == "tests/test_b.py::test_y"


def test_tentativa_antes_do_primeiro_teste_do_processo(monkeypatch):
    monkeypatch.setattr(conftest, "_teste_anterior", None, raising=False)
    guarda = conftest._guarda_t1("tests/test_b.py::test_y")
    conftest._tentativas_de_rede.append("modulo.invalid")

    with pytest.raises(pytest.fail.Exception, match="antes do 1º teste deste processo"):
        next(guarda)

    assert conftest._tentativas_de_rede == []
