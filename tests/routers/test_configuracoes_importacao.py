import pytest

from app.dependencies import criar_cookie_sessao
from app.services.implantacao import gate
from app.services.implantacao.autoatendimento import MSG_EXECUCAO_EM_ANDAMENTO
from tests.conftest import criar_usuario_com_papel

_TITULO = '<div class="section-title">Importação de dados</div>'


def _cartao(html):
    assert _TITULO in html
    return html.split(_TITULO, 1)[1].split('<div class="card', 1)[0]


def _gravado(db):
    return db.execute("SELECT autoatendimento_habilitado FROM implantacao_config WHERE id = 1").fetchone()[0]


def test_card_desligado_para_o_administrador(client_autenticado):
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text)

    assert '<span class="badge badge-muted">Desligada</span>' in cartao
    assert '<input type="hidden" name="habilitado" value="1">' in cartao
    assert 'href="/implantacao/pacotes"' not in cartao


@pytest.mark.parametrize("papel", ["profissional", "colaborador"])
def test_card_so_aparece_para_o_administrador(client_autenticado, db_conn_com_dados, papel):
    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}24044@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert _TITULO not in client_autenticado.get("/identity/configuracoes").text


def test_ligar_libera_a_importacao_e_mostra_o_link(client_autenticado, db_conn_com_dados):
    assert client_autenticado.get("/implantacao/pacotes").status_code == 404

    resp = client_autenticado.post(
        "/identity/configuracoes/importacao", data={"habilitado": "1"}, follow_redirects=False
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/configuracoes?ok=1#config-importacao"
    assert _gravado(db_conn_com_dados) == 1
    assert client_autenticado.get("/implantacao/pacotes").status_code == 200
    cartao = _cartao(client_autenticado.get("/identity/configuracoes").text)
    assert '<span class="badge badge-success">Ligada</span>' in cartao
    assert '<input type="hidden" name="habilitado" value="0">' in cartao
    assert '<a href="/implantacao/pacotes" class="btn btn-ghost">Abrir importação</a>' in cartao


# Durante a execução, o gate de manutenção (app/main.py) recusa toda gravação, inclusive esta.
def test_desligar_durante_a_execucao_fica_para_depois(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE implantacao_config SET autoatendimento_habilitado = 1 WHERE id = 1")
    db_conn_com_dados.execute(
        "INSERT INTO implantacao_lotes (modo, status, pacote_hash) VALUES ('executar', 'em_andamento', 'h')"
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        "/identity/configuracoes/importacao", data={"habilitado": "0"}, follow_redirects=False
    )

    assert resp.status_code == 503
    assert "Manutenção em andamento" in resp.text
    assert _gravado(db_conn_com_dados) == 1


@pytest.mark.parametrize("papel", ["profissional", "colaborador"])
def test_so_o_administrador_liga(client_autenticado, db_conn_com_dados, papel):
    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}24044b@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.post(
        "/identity/configuracoes/importacao", data={"habilitado": "1"}, follow_redirects=False
    )

    assert resp.status_code == 403
    assert _gravado(db_conn_com_dados) == 0


# Item 24.128: a recusa aparece dentro do card da importação, não no alerta do topo da página.
def test_recusa_de_desligar_aparece_no_card_da_importacao(client_autenticado, db_conn_com_dados, monkeypatch):
    db_conn_com_dados.execute("UPDATE implantacao_config SET autoatendimento_habilitado = 1 WHERE id = 1")
    db_conn_com_dados.execute(
        "INSERT INTO implantacao_lotes (modo, status, pacote_hash) VALUES ('executar', 'em_andamento', 'h')"
    )
    db_conn_com_dados.commit()
    # A execução começou depois que o gate de manutenção deixou o pedido passar.
    monkeypatch.setattr(gate, "gate_ativo", lambda conn: False)

    resp = client_autenticado.post("/identity/configuracoes/importacao", data={"habilitado": "0"})

    assert resp.status_code == 409
    assert f'<div class="alert alert-error">{MSG_EXECUCAO_EM_ANDAMENTO}</div>' in _cartao(resp.text)
    assert resp.text.count("alert alert-error") == 1
    assert _gravado(db_conn_com_dados) == 1
