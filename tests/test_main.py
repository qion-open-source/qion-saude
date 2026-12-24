import logging

import pytest

from app.repositories import implantacao as repo_impl


def test_gate_manutencao_bloqueia_escrita_quando_lote_executar_em_andamento(client_autenticado, db_conn_com_dados):
    repo_impl.criar_lote("executar", "hash-teste-gate", db_conn_com_dados)
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Natal", "tipo": "PONTUAL", "data_programada": "2026-12-25"},
        follow_redirects=False,
    )
    assert resp.status_code == 503
    assert "erro" in resp.json()


def test_gate_manutencao_nao_bloqueia_leitura_mesmo_com_lote_em_andamento(client_autenticado, db_conn_com_dados):
    repo_impl.criar_lote("executar", "hash-teste-gate", db_conn_com_dados)
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/")
    assert resp.status_code != 503


def test_gate_manutencao_nao_bloqueia_escrita_sem_lote_em_andamento(client_autenticado):
    resp = client_autenticado.post(
        "/calendario/novo",
        data={"titulo": "Natal", "tipo": "PONTUAL", "data_programada": "2026-12-25"},
        follow_redirects=False,
    )
    assert resp.status_code != 503


def test_generic_exception_handler_loga_e_retorna_500(client_autenticado, caplog):
    from app.dependencies import get_db
    from app.main import app

    def _get_db_com_erro():
        raise RuntimeError("erro simulado")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = _get_db_com_erro
    with caplog.at_level(logging.ERROR, logger="app.main"):
        resp = client_autenticado.get("/profissional/")

    assert resp.status_code == 500
    assert resp.json() == {"erro": "Erro interno do servidor"}
    assert "GET" in caplog.text
    assert "/profissional/" in caplog.text
    assert "erro simulado" in caplog.text


def test_logging_info_configurado_para_producao():
    # Sem handler no root logger, todo _log.info(...) do app é descartado em produção — uvicorn só
    # configura seus próprios loggers ("uvicorn.*"), nunca o root. Achado real, não hipotético.
    root = logging.getLogger()
    assert root.handlers, "root logger sem handler — INFO nunca sai do processo em producao"
    assert root.getEffectiveLevel() <= logging.INFO


_DOCUMENTACAO_DA_API = ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json")


@pytest.mark.parametrize("caminho", _DOCUMENTACAO_DA_API)
def test_documentacao_da_api_desligada_sem_login(client, caminho):
    assert client.get(caminho, follow_redirects=False).status_code == 404


@pytest.mark.parametrize("caminho", _DOCUMENTACAO_DA_API)
def test_documentacao_da_api_desligada_com_login(client_autenticado, caminho):
    assert client_autenticado.get(caminho, follow_redirects=False).status_code == 404


def test_app_sem_enderecos_da_documentacao_da_api():
    from app.main import app

    assert (app.docs_url, app.redoc_url, app.openapi_url) == (None, None, None)
