"""TC-033-02: cobertura do router agendamentos — auth e happy paths."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.routers import agendamentos as rota_agendamentos


@pytest.fixture
def client_anonimo_ag(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def _e_redirect_auth(resp) -> bool:
    if resp.status_code not in (302, 307):
        return False
    return "/identity/" in resp.headers.get("location", "")


def test_agendamentos_index_anonimo_redireciona(client_anonimo_ag):
    resp = client_anonimo_ag.get("/agendamentos/")
    assert _e_redirect_auth(resp), (
        f"GET /agendamentos/ sem auth deveria redirecionar para /identity/, "
        f"recebeu {resp.status_code} → {resp.headers.get('location', '(sem location)')}"
    )


def test_agendamentos_buscar_anonimo_redireciona(client_anonimo_ag):
    resp = client_anonimo_ag.get("/agendamentos/buscar")
    assert _e_redirect_auth(resp), (
        f"GET /agendamentos/buscar sem auth deveria redirecionar para /identity/, "
        f"recebeu {resp.status_code} → {resp.headers.get('location', '(sem location)')}"
    )


def test_agendamentos_index_autenticado_retorna_200(client_autenticado):
    resp = client_autenticado.get("/agendamentos/")
    assert resp.status_code == 200
    assert 'for="data-inicio"' in resp.text
    assert 'for="data-fim"' in resp.text
    assert 'style="opacity:' not in resp.text


def test_agendamentos_buscar_retorna_html(client_autenticado):
    resp = client_autenticado.get("/agendamentos/buscar?periodo=semana")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")


def _inserir_agendamento(db, status: str, dia: int) -> None:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, ?, ?, ?)
        """,
        (f"2026-09-{dia:02d}T09:00", f"2026-09-{dia:02d}T09:30", status),
    )


def test_agendamentos_buscar_status_tocado_sem_status_fica_vazio(client_autenticado, db_conn_com_dados):
    _inserir_agendamento(db_conn_com_dados, "agendado", 1)
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/agendamentos/buscar", params={"status_tocado": "true"})
    assert resp.status_code == 200
    assert "Nenhum agendamento encontrado." in resp.text


def test_agendamentos_buscar_filtra_por_q_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "agprof@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (?, 'CRM-555')", (outro_id,))
    db_conn_com_dados.commit()
    db_conn_com_dados.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, '2026-09-01T09:00', '2026-09-01T09:30', 'agendado')"
    )
    db_conn_com_dados.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (?, 1, '2026-09-01T10:00', '2026-09-01T10:30', 'agendado')",
        (outro_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/agendamentos/buscar", params={"q_profissional": "CRM-555"})
    assert resp.status_code == 200
    assert resp.text.count('id="ag-row-') == 1


def test_lista_agendamentos_mostra_linha_secundaria_profissional(client_autenticado, db_conn_com_dados):
    _inserir_agendamento(db_conn_com_dados, "agendado", 1)
    resp = client_autenticado.get("/agendamentos/")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_agendamentos_buscar_pagina_2_preserva_filtro_de_status(client_autenticado, db_conn_com_dados):
    for dia in range(1, 13):
        _inserir_agendamento(db_conn_com_dados, "concluido", dia)
    _inserir_agendamento(db_conn_com_dados, "agendado", 20)
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/agendamentos/buscar", params={"status": "concluido", "page": 2, "page_size": 10})
    assert resp.status_code == 200
    assert "status-agendado" not in resp.text
    assert resp.text.count("status-concluido") == 2


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_agendamentos_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _inserir_agendamento(db_conn_com_dados, "agendado", 1)
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/agendamentos/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_agendamentos_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _inserir_agendamento(db_conn_com_dados, "agendado", 1)
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/agendamentos/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_agendamentos_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _inserir_agendamento(db_conn_com_dados, "agendado", 1)
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/agendamentos/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_index_filtros_incluem_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/agendamentos/")
    assert 'id="form-filtros"' in resp.text
    assert "[name='page_size']" in resp.text


def test_buscar_com_primeiro_registro_ancora_offset_exato(client_autenticado, db_conn_com_dados):
    # 13 agendamentos -- com 5/pagina, o registro 6 esta na pagina 2 (6-10).
    # Trocar para 10/pagina: offset real = 5 (registro 6), que NAO e multiplo de 10 --
    # pagina derivada fica 1, mas o "Mostrando" e o data-primeiro-visivel devem refletir
    # o offset real (6-13), nao o que a pagina 1 tradicional mostraria (1-10).
    for dia in range(1, 14):
        _inserir_agendamento(db_conn_com_dados, "agendado", dia)
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/agendamentos/buscar?page_size=10&primeiro_registro=6")
    assert resp.status_code == 200
    assert 'data-primeiro-visivel="6"' in resp.text
    assert "Mostrando 6" in resp.text
    assert "Mostrando 1–10" not in resp.text


# ── BR9: filtro de data malformado é ignorado + avisa por X-Toast-Warning ──────


def test_agendamentos_buscar_data_inicio_invalida_ignora_e_avisa(client_autenticado, db_conn_com_dados):
    from urllib.parse import unquote

    _inserir_agendamento(db_conn_com_dados, "agendado", 5)
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/agendamentos/buscar", params={"data_inicio": "31/12/2026"})
    assert resp.status_code == 200
    assert "inicial" in unquote(resp.headers["X-Toast-Warning"])
    # filtro descartado: a lista não fica presa a um WHERE que não bate com nada
    assert 'name="data_inicio" value=""' in resp.text or 'value="31/12/2026"' not in resp.text


def test_agendamentos_buscar_ambas_datas_invalidas_lista_as_duas(client_autenticado, db_conn_com_dados):
    from urllib.parse import unquote

    resp = client_autenticado.get("/agendamentos/buscar", params={"data_inicio": "xx", "data_fim": "zz"})
    assert resp.status_code == 200
    aviso = unquote(resp.headers["X-Toast-Warning"])
    assert "inicial" in aviso and "final" in aviso


def test_agendamentos_buscar_data_valida_sem_aviso(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/agendamentos/buscar", params={"data_inicio": "2026-12-31"})
    assert resp.status_code == 200
    assert "X-Toast-Warning" not in resp.headers


def test_resolver_periodo_sem_datas_usa_agora(monkeypatch):
    monkeypatch.setattr(rota_agendamentos, "agora", lambda: datetime(2025, 3, 12, 9, 0))
    assert rota_agendamentos._resolver_periodo("hoje", "", "") == ("2025-03-12", "2025-03-12")
    assert rota_agendamentos._resolver_periodo("semana", "", "") == ("2025-03-10", "2025-03-16")
