from urllib.parse import unquote

import pytest

_HTMX = {"HX-Request": "true"}
_NAVEGACAO = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"}

_TOGGLES_INEXISTENTES = [
    ("/calendario/999999/ativar", "Evento não encontrado"),
    ("/calendario/999999/desativar", "Evento não encontrado"),
    ("/servicos/999999/ativar", "Serviço não encontrado"),
    ("/servicos/999999/desativar", "Serviço não encontrado"),
    ("/servicos/999999/agenda/adicionar", "Serviço não encontrado"),
    ("/servicos/999999/agenda/remover", "Serviço não encontrado"),
    ("/documentos/modelos/999999/ativar", "Modelo não encontrado"),
    ("/documentos/modelos/999999/desativar", "Modelo não encontrado"),
    ("/prontuarios/modelos/999999/ativar", "Modelo não encontrado"),
    ("/prontuarios/modelos/999999/desativar", "Modelo não encontrado"),
]


@pytest.mark.parametrize(("url", "mensagem"), _TOGGLES_INEXISTENTES)
def test_toggle_inexistente_pelo_htmx_avisa_a_frase(client_autenticado, url, mensagem):
    resp = client_autenticado.post(url, headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("X-Toast-Error", "")) == mensagem


@pytest.mark.parametrize(("url", "mensagem"), _TOGGLES_INEXISTENTES)
def test_toggle_inexistente_na_navegacao_abre_a_pagina_de_erro(client_autenticado, url, mensagem):
    resp = client_autenticado.post(url, headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert mensagem in resp.text
    assert '{"erro"' not in resp.text


@pytest.mark.parametrize(("url", "mensagem"), _TOGGLES_INEXISTENTES)
def test_toggle_inexistente_pelo_fetch_segue_em_json(client_autenticado, url, mensagem):
    resp = client_autenticado.post(url)
    assert resp.status_code == 404
    assert resp.json() == {"erro": mensagem}


def test_remover_responsavel_inexistente_pelo_htmx_avisa_a_frase(client_autenticado):
    resp = client_autenticado.delete("/pacientes/1/responsaveis/999999", headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("X-Toast-Error", "")) == "Responsável não encontrado neste paciente"


def test_mover_agendamento_inexistente_pelo_fetch_segue_em_json(client_autenticado):
    resp = client_autenticado.post(
        "/atendimento/999999/mover", json={"novo_inicio": "2030-01-01T10:00", "novo_fim": "2030-01-01T11:00"}
    )
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Agendamento não encontrado"}
