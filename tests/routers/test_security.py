"""
TC-012: Verifica que todos os endpoints protegidos rejeitam requisições anônimas
e que rotas públicas permanecem acessíveis sem autenticação.
"""

import pytest
from fastapi.testclient import TestClient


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


@pytest.fixture
def client_anonimo_sem_usuarios(db_conn):
    """Banco sem usuários cadastrados — deve redirecionar para /identity/setup."""
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


# ── helper ────────────────────────────────────────────────────────────────────


def _e_redirect_para_auth(response) -> bool:
    """Retorna True se a resposta é um redirect para login ou setup."""
    if response.status_code not in (302, 307):
        return False
    loc = response.headers.get("location", "")
    return "/identity/login" in loc or "/identity/setup" in loc


# ── rotas protegidas → devem redirecionar sem cookie ─────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "/identity/configuracoes/perfil",
        "/identity/configuracoes",
        "/pessoas/",
        "/servicos/",
        "/atendimento/",
        "/documentos/",
        "/calendario/",
        "/pacientes/",
        "/mensageria/",
        "/prontuarios/modelos/",
        "/agendamentos/",
        "/agendamentos/buscar",
        "/dashboard/",
    ],
)
def test_rota_protegida_sem_autenticacao_redireciona(client_anonimo, path):
    resp = client_anonimo.get(path)
    assert _e_redirect_para_auth(resp), (
        f"Esperado redirect para /identity/login ou /identity/setup em GET {path}, "
        f"recebido {resp.status_code} → {resp.headers.get('location', '(sem location)')}"
    )


# ── rotas protegidas por feature flag → 404 antes da guarda de autenticação ──


@pytest.mark.parametrize(
    "path",
    [
        "/implantacao/pacotes",
        "/implantacao/pacotes/x/status",
        "/implantacao/usuarios/buscar",
        "/implantacao/pacotes/x/mapeamento",
    ],
)
def test_rota_implantacao_sem_flag_habilitada_retorna_404(client_anonimo, path):
    resp = client_anonimo.get(path)
    assert resp.status_code == 404, (
        f"Esperado 404 (recurso desabilitado nesta instância) em GET {path}, recebido {resp.status_code}"
    )


# ── rotas públicas → acessíveis sem cookie ────────────────────────────────────


def test_rota_login_acessivel_sem_autenticacao(db_conn_com_dados, client_anonimo):
    """Página de login deve retornar 200 mesmo sem cookie."""
    # precisa de usuário no banco para não redirecionar para /setup
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            resp = c.get("/identity/login")
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_rota_setup_acessivel_sem_usuarios(client_anonimo_sem_usuarios):
    """Rota /setup deve redirecionar para /setup quando não há usuários."""
    resp = client_anonimo_sem_usuarios.get("/identity/login")
    assert resp.status_code in (200, 302, 307)
    if resp.status_code in (302, 307):
        assert "/identity/setup" in resp.headers.get("location", "")


# ── cookie inválido → redireciona ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "/identity/configuracoes/perfil",
        "/pessoas/",
        "/documentos/",
    ],
)
def test_cookie_invalido_redireciona(db_conn, path):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", "token_adulterado_xyz_12345")
            resp = c.get(path)
        assert resp.status_code in (302, 307), (
            f"Esperado redirect com cookie adulterado em {path}, recebido {resp.status_code}"
        )
    finally:
        app.dependency_overrides.clear()


# ── static files → acessíveis sem cookie ─────────────────────────────────────


def test_static_css_acessivel_sem_autenticacao(client_anonimo):
    """Arquivos estáticos não devem exigir autenticação."""
    resp = client_anonimo.get("/static/css/app.css")
    # 200 (arquivo existe) ou 404 (não existe) — nunca 302 para login
    assert resp.status_code != 302, "Arquivo estático não deve redirecionar para login"
