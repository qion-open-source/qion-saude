from urllib.parse import unquote

_NAVEGACAO = {"sec-fetch-mode": "navigate", "accept": "text/html"}
_HTMX = {"hx-request": "true"}


def test_lancamento_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Lançamento não encontrado" in resp.text


def test_pop_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/pops/999999/imprimir", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "POP não encontrado" in resp.text


def test_mensagem_inexistente_por_htmx_manda_o_motivo_sem_html_no_toast(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/999999/ver", headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("x-toast-error", "")) == "Mensagem não encontrada."


def test_usuario_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Usuário não encontrado" in resp.text
