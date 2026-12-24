from pathlib import Path

import pytest

from app import csp

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_MODELOS = (("nginx.conf", 4), ("cloud-init-cliente.yaml.tmpl", 10))


def _corpo_do_static(nome, recuo):
    linhas = (_DEPLOY / nome).read_text(encoding="utf-8").splitlines()
    inicio = linhas.index(" " * recuo + "location /static/ {")
    fim = linhas.index(" " * recuo + "}", inicio)
    return [linha.strip() for linha in linhas[inicio + 1 : fim]]


@pytest.mark.parametrize(("nome", "recuo"), _MODELOS)
def test_static_do_nginx_repete_os_cabecalhos_de_seguranca_do_app(nome, recuo):
    from app.main import _CABECALHOS_SEGURANCA

    corpo = _corpo_do_static(nome, recuo)
    esperados = [f'add_header {nome_cab} "{valor}" always;' for nome_cab, valor in _CABECALHOS_SEGURANCA.items()]
    assert [linha for linha in esperados if linha not in corpo] == []


@pytest.mark.parametrize(("nome", "recuo"), _MODELOS)
def test_static_do_nginx_sai_com_a_mesma_politica_csp_do_app(nome, recuo):
    corpo = _corpo_do_static(nome, recuo)
    # Item 24.120: as telas saem com a política valendo; o /static/ do nginx segue só de relatório (§9.1 do runbook)
    assert f'add_header Content-Security-Policy-Report-Only "{csp.POLITICA}" always;' in corpo
