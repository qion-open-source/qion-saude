import re
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_MODELOS = ("nginx.conf", "cloud-init-cliente.yaml.tmpl")
_X_REAL_IP = "proxy_set_header X-Real-IP $remote_addr;"
# Item 25.5: vão ao app, mas não chegam ao login (endereço exato e imagens da marca).
_SEM_LOGIN = (
    "location = /sw.js {",
    r"location ~ ^/static/img/marca/(icone|logo|favicon|icon-192|icon-512)\.png$ {",
)
# Item 19.182: o bloco é achado como o nginx o lê, com qualquer recuo, até numa linha só: texto entre aspas,
# comentário, { } ; e palavra (a chave de ${nome} faz parte da palavra).
_ABERTURA = re.compile(r"(?:^|[;{}])[ \t]*(location\s)", re.MULTILINE)
_FICHA = re.compile(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[^\n]*|[{};]|(?:\$\{|\\.|[^\s;{])+""")
_PASSA = "proxy_pass http://127.0.0.1:8000;"
_EXEMPLOS = {
    "espacos": f"server {{\n    location /identity/ {{\n        {_PASSA}\n    }}\n}}\n",
    "tab": f"server {{\n\tlocation /identity/ {{\n\t\t{_PASSA}\n\t}}\n}}\n",
    "uma_linha": f"server {{\n    location /identity/ {{ {_PASSA} }}\n}}\n",
    "server_na_mesma_linha": f"server {{ location /identity/ {{ {_PASSA} }} }}\n",
    "chave_na_linha_de_baixo": f"server {{\n  location /identity/\n  {{\n    {_PASSA}\n  }}\n}}\n",
    "linha_comentada": f"server {{\n    location /identity/ {{\n        {_PASSA}\n        # {_X_REAL_IP}\n    }}\n}}\n",
    "segundo_server": (
        f"server {{\n    location /identity/ {{ {_PASSA} {_X_REAL_IP} }}\n}}\n"
        f"server {{\n    location /identity/ {{ {_PASSA} }}\n}}\n"
    ),
    "so_no_bloco_de_dentro": f"location /identity/ {{ {_PASSA} location /identity/x {{ {_X_REAL_IP} }} }}\n",
}


def _ler_bloco(texto, inicio):
    diretivas, palavras, nivel = [], [], 0
    for ficha in _FICHA.finditer(texto, inicio):
        ficha = ficha.group()
        if ficha.startswith("#"):
            continue
        if ficha not in ("{", "}", ";"):
            palavras.append(ficha)
            continue
        if palavras:
            diretivas.append((nivel, " ".join(palavras)))
            palavras = []
        nivel += (ficha == "{") - (ficha == "}")
        if ficha == "}" and nivel == 0:
            return diretivas[0][1] + " {", diretivas[1:]
    raise AssertionError(f"location sem fim: {texto[inicio : inicio + 60]!r}")


def _locations_que_vao_ao_app(texto):
    blocos = [_ler_bloco(texto, abertura.start(1)) for abertura in _ABERTURA.finditer(texto)]
    return [(nome, corpo) for nome, corpo in blocos if any(d.startswith("proxy_pass ") for _, d in corpo)]


# Item 25.5: origem_do_pedido confia no X-Real-IP de pedido vindo de 127.0.0.1. Sem a linha, o nginx repassa o
# X-Real-IP que o próprio visitante mandar, e o bloqueio do login por endereço deixa de valer.
def _sem_x_real_ip(texto):
    linha = (1, _X_REAL_IP.rstrip(";"))
    return [nome for nome, corpo in _locations_que_vao_ao_app(texto) if nome not in _SEM_LOGIN and linha not in corpo]


@pytest.mark.parametrize("nome", _MODELOS)
def test_location_que_chega_ao_login_grava_o_x_real_ip(nome):
    texto = (_DEPLOY / nome).read_text(encoding="utf-8")

    assert "location / {" in [abertura for abertura, _ in _locations_que_vao_ao_app(texto)]
    assert _sem_x_real_ip(texto) == []


@pytest.mark.parametrize("nome", _MODELOS)
def test_location_nova_que_vai_ao_app_precisa_ser_classificada(nome):
    texto = (_DEPLOY / nome).read_text(encoding="utf-8")

    assert sorted(abertura for abertura, _ in _locations_que_vao_ao_app(texto)) == sorted(("location / {", *_SEM_LOGIN))


@pytest.mark.parametrize("exemplo", _EXEMPLOS.values(), ids=_EXEMPLOS)
def test_location_sem_a_linha_e_acusada_em_qualquer_forma(exemplo):
    assert _sem_x_real_ip(exemplo) == ["location /identity/ {"]


@pytest.mark.parametrize("exemplo", _EXEMPLOS.values(), ids=_EXEMPLOS)
def test_location_com_a_linha_nao_e_acusada_em_nenhuma_forma(exemplo):
    assert _sem_x_real_ip(exemplo.replace(_PASSA, f"{_PASSA} {_X_REAL_IP}")) == []


def test_chave_entre_aspas_nao_fecha_o_bloco():
    assert _sem_x_real_ip(f'location ~ "^/a{{2}}}}$" {{ {_PASSA} }}\n') == ['location ~ "^/a{2}}$" {']
