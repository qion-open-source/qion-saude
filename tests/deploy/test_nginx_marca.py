from pathlib import Path

import pytest

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_LOCATION = r"location ~ ^/static/img/marca/(icone|logo|favicon|icon-192|icon-512)\.png$ {"
_CORPO = (
    "proxy_pass http://127.0.0.1:8000;",
    "proxy_set_header Host              $host;",
    "proxy_set_header X-Forwarded-Proto $scheme;",
    "access_log off;",
    'add_header Cache-Control "public, max-age=3600";',
    'add_header Strict-Transport-Security "max-age=15552000; includeSubDomains" always;',
)
_MODELOS = (("nginx.conf", 4), ("cloud-init-cliente.yaml.tmpl", 10))


def _linhas(nome):
    return (_DEPLOY / nome).read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(("nome", "recuo"), _MODELOS)
def test_bloco_da_marca_vai_ao_app_com_cache_curto_e_hsts(nome, recuo):
    linhas = _linhas(nome)
    abertura = " " * recuo + _LOCATION
    assert linhas.count(abertura) == 1
    inicio = linhas.index(abertura) + 1
    fim = linhas.index(" " * recuo + "}", inicio)
    assert [linha.strip() for linha in linhas[inicio:fim]] == list(_CORPO)


@pytest.mark.parametrize(("nome", "recuo"), _MODELOS)
def test_bloco_da_marca_antes_do_static_do_disco(nome, recuo):
    linhas = _linhas(nome)
    abertura = " " * recuo + _LOCATION
    assert abertura in linhas
    assert linhas.index(abertura) < linhas.index(" " * recuo + "location /static/ {")
