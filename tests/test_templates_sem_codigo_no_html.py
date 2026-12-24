import re
from pathlib import Path

import pytest

import scripts.check_js_conformance as cjc

_APP = Path(__file__).parent.parent / "app"
_PASTAS = (_APP / "templates", _APP / "static")
_SO_DESTA_GUARDA = {
    "js: no hx-vals/hx-vars": re.compile(r"hx-(?:vals|vars)\s*=\s*['\"]?\s*(?:js|javascript):", re.IGNORECASE),
}


def _telas():
    for pasta in _PASTAS:
        for arquivo in sorted(pasta.rglob("*.html")):
            yield arquivo.relative_to(_APP).as_posix(), arquivo.read_text(encoding="utf-8")


def test_telas_sem_codigo_em_atributo():
    assert [(nome, achado) for nome, texto in _telas() for achado in cjc.codigo_em_atributo(texto)] == []


@pytest.mark.parametrize("tipo", list(_SO_DESTA_GUARDA))
def test_telas_sem_endereco_ou_valor_com_codigo(tipo):
    assert [nome for nome, texto in _telas() if _SO_DESTA_GUARDA[tipo].search(texto)] == []


def test_telas_sem_script_escrito_no_html():
    assert [(nome, linha) for nome, texto in _telas() for linha in cjc.scripts_com_codigo(texto)] == []
