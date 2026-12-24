from urllib.parse import unquote

from tests.routers.test_documentos import _criar_documento_de

_NAVEGACAO = {"sec-fetch-mode": "navigate", "accept": "text/html"}
_HTMX = {"hx-request": "true"}


def test_imprimir_rascunho_mostra_o_motivo_na_pagina_do_sistema(client_autenticado, db_conn_com_dados):
    doc_id = _criar_documento_de(db_conn_com_dados, 1, "rascunho")
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", headers=_NAVEGACAO)
    assert resp.status_code == 403
    assert "<!DOCTYPE html>" in resp.text
    assert "Apenas documentos finalizados ou assinados podem ser impressos" in resp.text


def test_documento_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/documentos/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Documento não encontrado" in resp.text


def test_verificacao_publica_de_documento_inexistente_mostra_pagina_sem_sessao(client):
    resp = client.get("/documentos/999999/verificar", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert 'id="sidebar"' not in resp.text


def test_paciente_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/pacientes/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Paciente não encontrado" in resp.text


def test_aba_do_perfil_clinico_por_htmx_manda_o_motivo_no_toast(client_autenticado):
    resp = client_autenticado.get("/pacientes/999999/perfil-clinico/documentos/buscar", headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("x-toast-error", "")) == "Paciente não encontrado"


def test_pessoa_juridica_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/pessoas-juridicas/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "Pessoa jurídica não encontrada." in resp.text
    assert "<!DOCTYPE html>" in resp.text


def test_servico_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/servicos/999999/editar", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Serviço não encontrado" in resp.text
