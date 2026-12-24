from pathlib import Path

import pytest

_ROTA = "/pessoas/buscar-pessoa"
_CPF = "52998224725"
_TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"


@pytest.fixture
def conn(db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('MARIA SOUZA', ?)", (_CPF,))
    db_conn_com_dados.commit()
    return db_conn_com_dados


def test_busca_de_pessoa_por_post_acha_pelo_nome(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"q": "maria"})

    assert resp.status_code == 200
    assert 'data-nome="MARIA SOUZA"' in resp.text


def test_busca_de_pessoa_por_post_acha_pelo_cpf(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"q": "529982"})

    assert resp.status_code == 200
    assert 'data-nome="MARIA SOUZA"' in resp.text


def test_busca_de_pessoa_com_menos_de_2_letras_vem_vazia(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"q": "m"})

    assert resp.status_code == 200
    assert resp.text.strip() == ""


def test_busca_de_pessoa_nao_aceita_get(client_autenticado, conn):
    resp = client_autenticado.get(_ROTA, params={"q": _CPF})

    assert resp.status_code in (405, 422)
    assert "MARIA SOUZA" not in resp.text


_CAMPOS_DE_BUSCA = [
    "documentos/editor.html",
    "identity/usuarios/convites.html",
    "mensageria/fila/form.html",
    "pacientes/form.html",
    "partials/mensageria/chat_modal_nova_mensagem.html",
    "partials/pacientes/responsaveis.html",
]


@pytest.mark.parametrize("template", _CAMPOS_DE_BUSCA)
def test_campo_de_busca_de_pessoa_usa_post_so_com_o_texto(template):
    texto = (_TEMPLATES / template).read_text(encoding="utf-8")

    assert 'hx-post="/pessoas/buscar-pessoa"' in texto
    assert 'hx-params="q"' in texto
    assert 'hx-get="/pessoas/buscar-pessoa' not in texto


def test_nenhum_template_busca_pessoa_por_get():
    for arquivo in _TEMPLATES.rglob("*.html"):
        assert 'hx-get="/pessoas/buscar-pessoa' not in arquivo.read_text(encoding="utf-8"), arquivo
