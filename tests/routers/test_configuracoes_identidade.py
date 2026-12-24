import pytest

from app import marca
from app.dependencies import criar_cookie_sessao
from app.settings import settings
from tests.conftest import criar_usuario_com_papel

_TITULO = '<div class="section-title">Identidade do sistema</div>'
_TELA = "/identity/configuracoes/identidade"
_RESTAURAR = '<button type="submit" name="acao" value="restaurar"'


@pytest.fixture(autouse=True)
def _nome_isolado(monkeypatch):
    monkeypatch.setattr(marca, "_TELA", {"nome": None}, raising=False)
    monkeypatch.setattr(settings, "marca_nome", "")


def _cartao(html):
    assert _TITULO in html
    return html.split(_TITULO, 1)[1].split('<div class="card', 1)[0]


def _form_do_nome(html):
    return html.split(f'action="{_TELA}" class="mt-3">', 1)[1].split("</form>", 1)[0]


def _gravado(db):
    return db.execute("SELECT nome FROM marca_config WHERE id = 1").fetchone()[0]


def _salvar(client, nome, acao="salvar"):
    return client.post(_TELA, data={"nome": nome, "acao": acao}, follow_redirects=False)


def test_card_mostra_a_situacao_e_o_botao_da_tela_propria(client_autenticado):
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text)

    assert '<span class="badge badge-muted">Não configurado</span>' in cartao
    assert f'<a href="{_TELA}" class="btn btn-ghost">Configurar identidade</a>' in cartao
    assert 'name="nome"' not in cartao
    assert 'name="icone"' not in cartao


def test_card_fica_incompleto_com_so_o_nome(client_autenticado):
    _salvar(client_autenticado, "Clínica Sol")

    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text)

    assert '<span class="badge badge-warning">Incompleto</span>' in cartao
    assert "Falta: Ícone, Logotipo." in cartao


@pytest.mark.parametrize("papel", ["profissional", "colaborador"])
def test_card_so_aparece_para_o_administrador(client_autenticado, db_conn_com_dados, papel):
    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}1816@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert _TITULO not in client_autenticado.get("/identity/configuracoes").text
    assert client_autenticado.get(_TELA).status_code == 403


def test_tela_mostra_o_nome_atual_sem_restaurar(client_autenticado):
    resp = client_autenticado.get(_TELA)

    assert resp.status_code == 200
    assert '<a href="/identity/configuracoes" class="btn btn-ghost">← Voltar</a>' in resp.text
    form = _form_do_nome(resp.text)
    assert 'name="nome" value="QiON"' in form
    assert _RESTAURAR not in form


def test_salvar_troca_o_nome_nas_telas(client_autenticado, db_conn_com_dados):
    resp = _salvar(client_autenticado, "Clínica Sol")

    assert resp.status_code == 303
    assert resp.headers["location"] == f"{_TELA}?ok=1"
    assert _gravado(db_conn_com_dados) == "Clínica Sol"
    html = client_autenticado.get(_TELA).text
    assert '<span class="sb-label">Clínica Sol</span>' in html
    assert f'{_RESTAURAR} class="btn btn-ghost" formnovalidate>Restaurar padrão (QiON)</button>' in _form_do_nome(html)


def test_restaurar_volta_para_o_nome_da_instalacao(client_autenticado, db_conn_com_dados):
    _salvar(client_autenticado, "Clínica Sol")

    resp = _salvar(client_autenticado, "", acao="restaurar")

    assert resp.status_code == 303
    assert _gravado(db_conn_com_dados) is None
    html = client_autenticado.get(_TELA).text
    assert '<span class="sb-label">QiON</span>' in html
    assert _RESTAURAR not in _form_do_nome(html)


def test_nome_invalido_volta_com_o_digitado(client_autenticado, db_conn_com_dados):
    resp = _salvar(client_autenticado, "X")

    assert resp.status_code == 422
    form = _form_do_nome(resp.text)
    assert '<div class="alert alert-error">O nome precisa ter de 2 a 20 caracteres' in form
    assert resp.text.count("alert alert-error") == 1
    assert 'name="nome" value="X"' in form
    assert _gravado(db_conn_com_dados) is None


@pytest.mark.parametrize("papel", ["profissional", "colaborador"])
def test_so_o_administrador_troca_o_nome(client_autenticado, db_conn_com_dados, papel):
    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}1816b@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = _salvar(client_autenticado, "Clínica Sol")

    assert resp.status_code == 403
    assert _gravado(db_conn_com_dados) is None


def test_setup_mostra_sempre_o_nome_da_instalacao(client, monkeypatch):
    monkeypatch.setattr(settings, "primeiro_acesso_hash", "0" * 64, raising=False)
    marca._TELA["nome"] = "Clínica Sol"

    resp = client.get("/identity/setup")

    assert resp.status_code == 200
    assert "<title>QiON - Configuração Inicial</title>" in resp.text
    assert "Clínica Sol" not in resp.text
