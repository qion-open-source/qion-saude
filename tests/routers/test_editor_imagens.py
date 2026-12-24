import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.services import editor_imagens as svc


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color="red").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _pasta_quion_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "pasta_quion", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def client_anonimo(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def test_upload_feliz_retorna_201_com_url(client_autenticado):
    resp = client_autenticado.post(
        "/api/editor/imagens/prontuarios",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 201
    url = resp.json()["url"]
    assert url.startswith("/api/editor/imagens/prontuarios/")
    assert url.endswith(".webp")


def test_upload_mime_fora_da_allowlist_retorna_400(client_autenticado):
    resp = client_autenticado.post(
        "/api/editor/imagens/documentos",
        files={"arquivo": ("malicioso.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
    )
    assert resp.status_code == 400


def test_upload_payload_grande_retorna_413(client_autenticado, monkeypatch):
    monkeypatch.setattr(svc, "MAX_BYTES_POR_ARQUIVO", 4)
    resp = client_autenticado.post(
        "/api/editor/imagens/documentos",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 413


def test_upload_contexto_desconhecido_retorna_404(client_autenticado):
    resp = client_autenticado.post(
        "/api/editor/imagens/contexto_invalido",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 404


def test_upload_sem_sessao_bloqueado(client_anonimo):
    resp = client_anonimo.post(
        "/api/editor/imagens/prontuarios",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code in (302, 307)


def test_download_autenticado_retorna_webp(client_autenticado):
    upload = client_autenticado.post(
        "/api/editor/imagens/pop_modelos",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    url = upload.json()["url"]
    resp = client_autenticado.get(url)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/webp"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_download_nome_fora_da_regex_retorna_404(client_autenticado):
    resp = client_autenticado.get("/api/editor/imagens/prontuarios/nome-invalido.png")
    assert resp.status_code == 404


def test_download_arquivo_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.get("/api/editor/imagens/prontuarios/" + "a" * 32 + ".webp")
    assert resp.status_code == 404


def test_download_sem_sessao_bloqueado(client_anonimo):
    resp = client_anonimo.get("/api/editor/imagens/prontuarios/" + "a" * 32 + ".webp")
    assert resp.status_code in (302, 307)


def test_upload_acima_do_limite_de_pixels_retorna_400(client_autenticado, monkeypatch):
    from app.services import arquivos_util

    monkeypatch.setattr(arquivos_util, "MAX_PIXELS_IMAGEM", 15, raising=False)
    resp = client_autenticado.post(
        "/api/editor/imagens/documentos",
        files={"arquivo": ("foto.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 400
    assert "megapixels" in resp.json()["detail"]
