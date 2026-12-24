import sys

PYTEST_INI_OK = "[pytest]\ntimeout = 30\n"


def _carregar(monkeypatch, tmp_path):
    import scripts.check_tests_conformance as ctc

    ctc.violations.clear()
    monkeypatch.setattr(ctc, "ROOT", tmp_path)
    return ctc


def _arquivo(tmp_path, nome, conteudo):
    p = tmp_path / nome
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(conteudo, encoding="utf-8")
    return p


def _achados(ctc, regra):
    return sorted((v[0], v[1]) for v in ctc.violations[regra])


def test_t1_caminho_do_banco_real_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    # Montado em partes para este arquivo não cair na própria T1.
    _arquivo(tmp_path, "tests/test_a.py", "CAMINHO = " + repr("data" + "/qion.db") + "\n")

    ctc.check_t1()

    assert _achados(ctc, "T1") == [("tests/test_a.py", 1)]


def test_t1_banco_em_pasta_temporaria_e_texto_de_script_nao_sao_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        'def test_a(tmp_path):\n    (tmp_path / "qion.db").write_bytes(b"x")\n'
        "LINHA = 'sqlite3 \"$DATA_DIR/qion.db\"'\n",
    )

    ctc.check_t1()

    assert _achados(ctc, "T1") == []


def test_t1_biblioteca_de_rede_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "tests/test_a.py", "import requests\nfrom urllib import request\nimport socket\nimport json\n")

    ctc.check_t1()

    assert _achados(ctc, "T1") == [("tests/test_a.py", 1), ("tests/test_a.py", 2), ("tests/test_a.py", 3)]


def test_t1_socket_no_conftest_e_na_guarda_da_rede_nao_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    for nome in ("tests/conftest.py", "tests/test_isolamento_rede_e_env.py", "tests/test_a.py"):
        _arquivo(tmp_path, nome, "import socket\n")

    ctc.check_t1()

    assert _achados(ctc, "T1") == [("tests/test_a.py", 1)]


def test_t1_conftest_e_guarda_da_rede_so_podem_importar_socket(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    codigo = "import socket\nfrom socket import gaierror\nimport requests\nfrom urllib import request\n"
    for nome in ("tests/conftest.py", "tests/test_isolamento_rede_e_env.py"):
        _arquivo(tmp_path, nome, codigo)

    ctc.check_t1()

    assert _achados(ctc, "T1") == [
        ("tests/conftest.py", 3),
        ("tests/conftest.py", 4),
        ("tests/test_isolamento_rede_e_env.py", 3),
        ("tests/test_isolamento_rede_e_env.py", 4),
    ]


def test_t1_httpx_sem_transport_e_violacao_e_com_transport_nao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "import httpx\n\n"
        'a = httpx.AsyncClient(base_url="https://x", transport=httpx.MockTransport(lambda r: None))\n'
        'b = httpx.Client(base_url="https://x")\n'
        'c = httpx.get("https://x")\n',
    )

    ctc.check_t1()

    assert _achados(ctc, "T1") == [("tests/test_a.py", 4), ("tests/test_a.py", 5)]


def test_t2_conexao_em_arquivo_fora_da_lista_e_violacao_e_em_memoria_nao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/routers/test_a.py",
        'import sqlite3\n\nA = sqlite3.connect(str("x.db"))\nB = sqlite3.connect(":memory:")\n',
    )

    ctc.check_t2()

    assert _achados(ctc, "T2") == [("tests/routers/test_a.py", 3)]


def test_t2_migrations_aplicadas_fora_do_conftest_sao_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/services/test_a.py",
        "from app import database\nfrom tests.conftest import _run_migrations_in_memory\n\n"
        "def test_a(db_conn):\n    _run_migrations_in_memory(db_conn)\n    database.run_migrations(db_conn)\n",
    )

    ctc.check_t2()

    assert _achados(ctc, "T2") == [("tests/services/test_a.py", 5), ("tests/services/test_a.py", 6)]


def test_t2_arquivos_permitidos_nao_sao_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    conteudo = 'import sqlite3\n\nA = sqlite3.connect("x.db")\n_run_migrations_in_memory(A)\n'
    for nome in ("tests/conftest.py", "tests/test_migration_090.py", "tests/routers/test_implantacao.py"):
        _arquivo(tmp_path, nome, conteudo)

    ctc.check_t2()

    assert _achados(ctc, "T2") == []


def test_t2_orquestrador_da_implantacao_e_permitido(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)

    assert ctc._t2_permitido(tmp_path / "tests/services/implantacao/test_orquestrador.py")


def test_t3_gensalt_sem_rounds_ou_caro_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "import bcrypt\n\nA = bcrypt.gensalt()\nB = bcrypt.gensalt(rounds=12)\nC = bcrypt.gensalt(12)\n"
        "D = bcrypt.gensalt(rounds=4)\nE = bcrypt.gensalt\n",
    )

    ctc.check_t3()

    assert _achados(ctc, "T3") == [("tests/test_a.py", 3), ("tests/test_a.py", 4), ("tests/test_a.py", 5)]


def test_t4_pytest_ini_sem_timeout_30_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "pytest.ini", "[pytest]\ntimeout = 60\n")

    ctc.check_t4()

    assert _achados(ctc, "T4") == [("pytest.ini", 1)]


def test_t4_pytest_ini_com_timeout_30_nao_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "pytest.ini", PYTEST_INI_OK)

    ctc.check_t4()

    assert _achados(ctc, "T4") == []


def test_t4_timeout_local_sem_comentario_e_violacao_e_com_comentario_nao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "pytest.ini", PYTEST_INI_OK)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "import pytest\n\n\n@pytest.mark.timeout(60)\ndef test_a():\n    pass\n\n\n"
        "# Gera o PDF inteiro com WeasyPrint.\n@pytest.mark.timeout(90)\ndef test_b():\n    pass\n\n\n"
        "@pytest.mark.timeout(90)  # importação de 10 mil linhas\ndef test_c():\n    pass\n",
    )

    ctc.check_t4()

    assert _achados(ctc, "T4") == [("tests/test_a.py", 4)]


def test_t4_marcador_integration_so_em_tests_integration_e_no_conftest(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "pytest.ini", PYTEST_INI_OK)
    _arquivo(tmp_path, "tests/routers/test_a.py", "import pytest\n\npytestmark = pytest.mark.integration\n")
    _arquivo(tmp_path, "tests/integration/test_b.py", "import pytest\n\npytestmark = pytest.mark.integration\n")
    _arquivo(tmp_path, "tests/conftest.py", "import pytest\n\nMARCA = pytest.mark.integration\n")

    ctc.check_t4()

    assert _achados(ctc, "T4") == [("tests/routers/test_a.py", 3)]


def test_t5_time_sleep_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path, "tests/test_a.py", "import time\nfrom time import sleep\n\n\ndef test_a():\n    time.sleep(0.01)\n"
    )

    ctc.check_t5()

    assert _achados(ctc, "T5") == [("tests/test_a.py", 2), ("tests/test_a.py", 6)]


def test_t5_asyncio_sleep_com_espera_e_violacao_e_sleep_zero_nao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "import asyncio\n\n\nasync def test_a():\n    await asyncio.sleep(0)\n    await asyncio.sleep(1)\n",
    )

    ctc.check_t5()

    assert _achados(ctc, "T5") == [("tests/test_a.py", 6)]


def test_t5_sleep_simulado_nao_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "from unittest.mock import AsyncMock, patch\n\n\ndef test_a(monkeypatch):\n"
        '    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)\n'
        '    with patch("asyncio.sleep", new_callable=AsyncMock):\n        pass\n',
    )

    ctc.check_t5()

    assert _achados(ctc, "T5") == []


def test_t5_espera_com_tempo_maximo_nao_e_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "tests/test_a.py",
        "import threading\n\n\ndef test_a():\n    evento = threading.Event()\n    evento.set()\n"
        "    assert evento.wait(timeout=5)\n",
    )

    ctc.check_t5()

    assert _achados(ctc, "T5") == []


def test_main_sai_0_sem_violacao_e_1_com_violacao(monkeypatch, tmp_path):
    ctc = _carregar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_tests_conformance.py", "--summary"])
    _arquivo(tmp_path, "pytest.ini", PYTEST_INI_OK)
    _arquivo(tmp_path, "tests/test_a.py", "def test_a():\n    assert True\n")

    assert ctc.main() == 0

    ctc.violations.clear()
    _arquivo(tmp_path, "tests/test_b.py", "import time\n\n\ndef test_b():\n    time.sleep(1)\n")

    assert ctc.main() == 1
