import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client_anonimo_api(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def test_ping_retorna_200(client_autenticado):
    resp = client_autenticado.get("/api/ping")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_agenda_hoje_autenticado_retorna_json(client_autenticado):
    resp = client_autenticado.get("/api/agenda-hoje")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_pacientes_api_autenticado_retorna_json(client_autenticado):
    resp = client_autenticado.get("/api/pacientes")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_agenda_hoje_anonimo_redireciona(client_anonimo_api):
    resp = client_anonimo_api.get("/api/agenda-hoje")
    assert resp.status_code in (302, 307)
    assert "/identity/" in resp.headers.get("location", "")
