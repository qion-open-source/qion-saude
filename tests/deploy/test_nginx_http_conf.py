from pathlib import Path

import pytest

_CONF = Path(__file__).parent.parent.parent / "deploy" / "nginx-http.conf"


def _access_logs():
    linhas = _CONF.read_text(encoding="utf-8").splitlines()
    return [linha.strip() for linha in linhas if linha.strip().startswith("access_log ")]


def test_qion_timing_grava_em_arquivo_proprio():
    assert _access_logs() == ["access_log /var/log/nginx/qion_timing.log qion_timing;"]


def test_qion_timing_nao_grava_no_access_log_do_sistema():
    assert [linha for linha in _access_logs() if "/var/log/nginx/access.log" in linha] == []


# Item 25.5: limite por endereço nos POST das telas sem sessão; as outras rotas ficam com a chave vazia.
def _linhas():
    return [linha.strip() for linha in _CONF.read_text(encoding="utf-8").splitlines()]


def test_limite_das_telas_sem_sessao_vale_no_bloco_http():
    linhas = _linhas()
    assert "limit_req_zone $qion_limite_sem_sessao zone=qion_sem_sessao:1m rate=10r/m;" in linhas
    assert "limit_req zone=qion_sem_sessao burst=10 nodelay;" in linhas
    assert "limit_req_status 429;" in linhas
    assert 'map "$request_method:$uri" $qion_limite_sem_sessao {' in linhas


def _regex_do_limite():
    import re

    achadas = [linha for linha in _linhas() if linha.startswith('"~^POST:')]
    assert len(achadas) == 1
    return re.compile(achadas[0].split('"')[1][1:])


@pytest.mark.parametrize(
    ("pedido", "conta"),
    [
        ("POST:/identity/login", True),
        ("POST:/identity/recuperar-senha", True),
        ("POST:/identity/recuperar-senha/confirmar", True),
        ("GET:/identity/login", False),
        ("POST:/identity/logout", False),
        ("POST:/identity/login/outra", False),
        ("POST:/identity/recuperar-senha/codigo", False),
        ("POST:/whatsapp/webhook", False),
    ],
)
def test_limite_das_telas_sem_sessao_so_conta_os_tres_post(pedido, conta):
    assert bool(_regex_do_limite().search(pedido)) is conta
