import io

import pytest
from PIL import Image

from app import marca
from app.dependencies import criar_cookie_sessao
from app.settings import settings
from tests.conftest import criar_usuario_com_papel

_TELA = "/identity/configuracoes/identidade"
_TITULO = '<div class="section-title">Imagens da marca</div>'
_ROTA = "/identity/configuracoes/identidade/imagens"
_PREVIA = "/identity/configuracoes/identidade/previa/icone.png"
_RESTAURAR = (
    '<button type="submit" name="acao" value="restaurar" class="btn btn-ghost" formnovalidate>'
    "Restaurar padrão (imagens da instalação)</button>"
)


@pytest.fixture(autouse=True)
def _marca_isolada(monkeypatch):
    monkeypatch.setattr(marca, "_TELA", {"nome": None}, raising=False)
    monkeypatch.setattr(marca, "_IMAGENS", {"tela": False, "versao": 0}, raising=False)
    monkeypatch.setattr(settings, "marca_nome", "")
    monkeypatch.setattr(settings, "marca_dir", "")


def _imagem(largura, altura):
    saida = io.BytesIO()
    Image.new("RGB", (largura, altura), (200, 40, 40)).save(saida, format="PNG")
    return saida.getvalue()


def _cartao(html):
    assert _TITULO in html
    return html.split(_TITULO, 1)[1].split('<div class="card', 1)[0]


def _enviar(client, icone=None, logo=None):
    arquivos = {}
    if icone is not None:
        arquivos["icone"] = ("minha-marca.png", icone, "image/png")
    if logo is not None:
        arquivos["logo"] = ("logo-horizontal.png", logo, "image/png")
    return client.post(_ROTA, data={"acao": "enviar"}, files=arquivos, follow_redirects=False)


def _acao(client, acao):
    return client.post(_ROTA, data={"acao": acao}, follow_redirects=False)


def test_tela_mostra_as_imagens_atuais_e_o_envio_sem_previa_nem_restaurar(client_autenticado):
    html = client_autenticado.get(_TELA).text
    cartao = _cartao(html)

    assert f'action="{_ROTA}" enctype="multipart/form-data"' in cartao
    assert 'name="icone" accept="image/png,image/jpeg,image/webp" class="d-none"' in cartao
    assert 'name="logo" accept="image/png,image/jpeg,image/webp" class="d-none"' in cartao
    assert 'data-dropzone-single data-dropzone-nome="dropzone-marca-icone-nome"' in cartao
    assert 'src="/static/img/marca/icone.png?v=' in cartao
    assert 'src="/static/img/marca/logo.png?v=' in cartao
    assert cartao.count("Imagem da instalação") == 2
    assert 'id="identidade-previa"' not in html
    assert _RESTAURAR not in cartao


def test_enviar_icone_mostra_a_previa_com_o_nome_do_arquivo(client_autenticado):
    resp = _enviar(client_autenticado, icone=_imagem(512, 512))

    assert resp.status_code == 303
    assert resp.headers["location"] == f"{_TELA}#identidade-previa"
    html = client_autenticado.get(_TELA).text
    assert 'id="identidade-previa"' in html
    assert f'src="{_PREVIA}"' in html
    assert "Ícone: minha-marca.png. Logotipo: sem mudança." in html
    assert '<button type="submit" name="acao" value="aplicar" class="btn btn-primary">Aplicar</button>' in html
    previa = client_autenticado.get(_PREVIA)
    assert previa.status_code == 200
    assert previa.headers["content-type"] == "image/png"
    assert previa.headers["cache-control"] == "no-store"


def test_imagem_invalida_volta_com_o_erro_no_formulario(client_autenticado):
    resp = _enviar(client_autenticado, icone=_imagem(600, 400))

    assert resp.status_code == 422
    form = _cartao(resp.text).split("</form>", 1)[0]
    assert (
        '<div class="alert alert-error">Ícone: a imagem precisa ser quadrada, com pelo menos 512 × 512 pixels.</div>'
        in form
    )
    assert resp.text.count("alert alert-error") == 1
    assert 'id="identidade-previa"' not in resp.text


def test_aplicar_troca_o_icone_mostra_o_nome_e_a_versao_dos_enderecos(client_autenticado):
    padrao = client_autenticado.get("/static/img/marca/icone.png").content
    _enviar(client_autenticado, icone=_imagem(512, 512))

    resp = _acao(client_autenticado, "aplicar")

    assert resp.status_code == 303
    assert resp.headers["location"] == f"{_TELA}?ok=1"
    novo = client_autenticado.get("/static/img/marca/icone.png").content
    assert novo != padrao
    html = client_autenticado.get(_TELA).text
    assert ".m1" in html.split('href="/static/img/marca/favicon.png?v=', 1)[1].split('"', 1)[0]
    cartao = _cartao(html)
    assert '<span class="identidade-imagem-arquivo">minha-marca.png</span>' in cartao
    assert cartao.count("Imagem da instalação") == 1
    assert _RESTAURAR in cartao
    assert client_autenticado.get(_PREVIA).status_code == 404


def test_nome_icone_e_logotipo_deixam_o_card_configurado(client_autenticado):
    client_autenticado.post(_TELA, data={"nome": "Clínica Sol", "acao": "salvar"})
    _enviar(client_autenticado, icone=_imagem(512, 512), logo=_imagem(300, 100))
    _acao(client_autenticado, "aplicar")

    html = client_autenticado.get("/identity/configuracoes").text
    cartao = html.split('<div class="section-title">Identidade do sistema</div>', 1)[1].split('<div class="card', 1)[0]
    assert '<span class="badge badge-success">Configurado</span>' in cartao


def test_restaurar_volta_ao_icone_padrao(client_autenticado):
    padrao = client_autenticado.get("/static/img/marca/icone.png").content
    _enviar(client_autenticado, icone=_imagem(512, 512))
    _acao(client_autenticado, "aplicar")

    resp = _acao(client_autenticado, "restaurar")

    assert resp.status_code == 303
    assert client_autenticado.get("/static/img/marca/icone.png").content == padrao
    cartao = _cartao(client_autenticado.get(_TELA).text)
    assert _RESTAURAR not in cartao
    assert cartao.count("Imagem da instalação") == 2


def test_descartar_tira_a_previa(client_autenticado):
    _enviar(client_autenticado, icone=_imagem(512, 512))

    resp = _acao(client_autenticado, "descartar")

    assert resp.status_code == 303
    assert resp.headers["location"] == _TELA
    assert 'id="identidade-previa"' not in client_autenticado.get(_TELA).text


def test_sw_e_pagina_offline_levam_a_versao_das_imagens(client_autenticado):
    _enviar(client_autenticado, icone=_imagem(512, 512))
    _acao(client_autenticado, "aplicar")

    assert "'/static/img/marca/icone.png?v=m1'," in client_autenticado.get("/sw.js").text
    assert 'src="/static/img/marca/icone.png?v=m1"' in client_autenticado.get("/offline").text


@pytest.mark.parametrize("papel", ["profissional", "colaborador"])
def test_so_o_administrador_troca_as_imagens(client_autenticado, db_conn_com_dados, papel):
    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}1833@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert _enviar(client_autenticado, icone=_imagem(512, 512)).status_code == 403
    assert client_autenticado.get(_PREVIA).status_code == 403
