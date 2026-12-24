from pathlib import Path

import pytest

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_HSTS = 'add_header Strict-Transport-Security "max-age=15552000; includeSubDomains" always;'
_MODELOS = (("nginx.conf", 4), ("cloud-init-cliente.yaml.tmpl", 10))


def _locations_com_add_header(nome, recuo):
    linhas = (_DEPLOY / nome).read_text(encoding="utf-8").splitlines()
    blocos = {}
    for i, linha in enumerate(linhas):
        if linha.startswith(" " * recuo + "location "):
            fim = linhas.index(" " * recuo + "}", i)
            corpo = [x.strip() for x in linhas[i + 1 : fim]]
            if any(x.startswith("add_header ") for x in corpo):
                blocos[linha.strip()] = corpo
    return blocos


@pytest.mark.parametrize(("nome", "recuo"), _MODELOS)
def test_location_com_add_header_repete_o_hsts_do_server(nome, recuo):
    blocos = _locations_com_add_header(nome, recuo)
    assert len(blocos) == 3
    assert [abertura for abertura, corpo in blocos.items() if _HSTS not in corpo] == []
