import logging

import pytest

_NAVEGACAO = {"sec-fetch-mode": "navigate", "accept": "text/html,application/xhtml+xml"}
_HTMX = {"hx-request": "true", "accept": "*/*"}
_FETCH = {"sec-fetch-mode": "cors", "accept": "*/*"}


@pytest.fixture
def rota_com_erro_tela():
    from app.main import app

    async def _rota():
        from app.erros import ErroTela

        raise ErroTela("Paciente não encontrado", 404)

    app.add_api_route("/_teste/erro-tela", _rota, methods=["GET", "POST"])
    yield "/_teste/erro-tela"
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/_teste/erro-tela"]


def test_erro_tela_em_navegacao_mostra_pagina_do_sistema(client_autenticado, rota_com_erro_tela):
    resp = client_autenticado.get(rota_com_erro_tela, headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "<!DOCTYPE html>" in resp.text
    assert "Paciente não encontrado" in resp.text
    assert "← Voltar" in resp.text
    assert 'href="/"' in resp.text


def test_erro_tela_em_htmx_mantem_status_e_manda_o_motivo_no_toast(client_autenticado, rota_com_erro_tela):
    from urllib.parse import unquote

    resp = client_autenticado.post(rota_com_erro_tela, headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("x-toast-error", "")) == "Paciente não encontrado"
    assert "<!DOCTYPE html>" not in resp.text


def test_erro_tela_em_fetch_responde_json_com_erro(client_autenticado, rota_com_erro_tela):
    resp = client_autenticado.post(rota_com_erro_tela, headers=_FETCH)
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Paciente não encontrado"}


def test_navegador_sem_sec_fetch_mode_usa_o_accept(client_autenticado, rota_com_erro_tela):
    resp = client_autenticado.get(rota_com_erro_tela, headers={"accept": "text/html"})
    assert "<!DOCTYPE html>" in resp.text


def test_voltar_usa_a_pagina_anterior_do_mesmo_endereco(client_autenticado, rota_com_erro_tela):
    anterior = "http://testserver/pacientes/?page=2"
    resp = client_autenticado.get(rota_com_erro_tela, headers={**_NAVEGACAO, "referer": anterior})
    assert f'href="{anterior}"' in resp.text


def test_voltar_ignora_pagina_anterior_de_outro_endereco(client_autenticado, rota_com_erro_tela):
    resp = client_autenticado.get(rota_com_erro_tela, headers={**_NAVEGACAO, "referer": "https://exemplo.com/x"})
    assert "exemplo.com" not in resp.text


def test_rota_inexistente_em_navegacao_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/rota-que-nao-existe", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "não existe" in resp.text


def test_rota_inexistente_fora_da_navegacao_mantem_json_padrao(client_autenticado):
    resp = client_autenticado.get("/rota-que-nao-existe", headers=_FETCH)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}


def test_get_em_rota_so_post_em_navegacao_nao_mostra_method_not_allowed(client_autenticado):
    resp = client_autenticado.get("/prontuarios/1/remover", headers=_NAVEGACAO)
    assert resp.status_code == 405
    assert "Method Not Allowed" not in resp.text
    assert "não pode ser aberto diretamente" in resp.text


def test_papel_sem_acesso_em_navegacao_mostra_o_motivo_na_pagina(client, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof-erro@teste.com")
    client.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client.get("/pessoas-juridicas/", headers=_NAVEGACAO)
    assert resp.status_code == 403
    assert "<!DOCTYPE html>" in resp.text
    assert "Acesso não permitido para este papel." in resp.text


def test_redirecionamento_para_o_login_nao_muda(client):
    resp = client.get("/pacientes/", headers=_NAVEGACAO, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/identity/")


def test_erro_interno_em_navegacao_mostra_pagina_e_loga(client_autenticado, caplog):
    from app.dependencies import get_db
    from app.main import app

    def _get_db_com_erro():
        raise RuntimeError("erro simulado")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = _get_db_com_erro
    with caplog.at_level(logging.ERROR, logger="app.main"):
        resp = client_autenticado.get("/profissional/", headers=_NAVEGACAO)
    assert resp.status_code == 500
    assert "<!DOCTYPE html>" in resp.text
    assert "Erro interno do servidor" in resp.text
    assert "erro simulado" in caplog.text


# Item 19.171: o htmx segue o 302 por baixo e põe a tela de login dentro do trecho da tela.
def test_sessao_ausente_em_htmx_manda_o_navegador_para_o_login(client_autenticado):
    client_autenticado.cookies.clear()
    resp = client_autenticado.get("/pacientes/", headers=_HTMX, follow_redirects=False)
    assert resp.status_code == 204
    assert resp.headers.get("hx-redirect") == "/identity/login"
    assert "location" not in resp.headers
    assert resp.content == b""


def test_sessao_encerrada_em_outro_navegador_em_htmx_manda_para_o_login(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE usuarios SET sessao_versao = sessao_versao + 1 WHERE id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/chat/nao-lidas", headers=_HTMX, follow_redirects=False)
    assert resp.status_code == 204
    assert resp.headers.get("hx-redirect") == "/identity/login"


def test_troca_de_senha_pendente_em_htmx_manda_para_a_tela_da_troca(client, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "profissional", "troca-htmx@teste.com")
    client.cookies.set("qion_session", criar_cookie_sessao(uid, requer_troca=True))
    resp = client.get("/pacientes/", headers=_HTMX, follow_redirects=False)
    assert resp.status_code == 204
    assert resp.headers.get("hx-redirect") == "/identity/redefinir-senha"


def test_redirecionamento_fora_do_htmx_nao_muda(client):
    resp = client.get("/pacientes/", headers=_FETCH, follow_redirects=False)
    assert resp.status_code == 302
    assert "hx-redirect" not in resp.headers


# Item 19.171: no Voltar o htmx 1.9 troca a página pela resposta sem ler o HX-Redirect.
_VOLTAR = {**_HTMX, "hx-history-restore-request": "true"}


def test_sessao_ausente_no_voltar_do_htmx_mostra_link_para_o_login(client_autenticado):
    client_autenticado.cookies.clear()
    resp = client_autenticado.get("/pacientes/?page=2", headers=_VOLTAR, follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers.get("hx-redirect") == "/identity/login"
    assert "location" not in resp.headers
    assert 'Sua sessão terminou. <a href="/identity/login">Entrar novamente</a>' in resp.text


def test_troca_de_senha_pendente_no_voltar_do_htmx_mostra_link_para_a_troca(client, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "profissional", "troca-voltar@teste.com")
    client.cookies.set("qion_session", criar_cookie_sessao(uid, requer_troca=True))
    resp = client.get("/pacientes/", headers=_VOLTAR, follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers.get("hx-redirect") == "/identity/redefinir-senha"
    assert '<a href="/identity/redefinir-senha">' in resp.text
