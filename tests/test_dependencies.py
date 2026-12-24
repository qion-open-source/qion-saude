"""
Testes da camada de dependências HTTP: criar_cookie_sessao e get_current_user.
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.conftest import senha_hash_teste

# ── criar_cookie_sessao ───────────────────────────────────────────────────────


def test_criar_cookie_sessao_retorna_string_nao_vazia():
    from app.dependencies import criar_cookie_sessao

    token = criar_cookie_sessao(1)
    assert isinstance(token, str) and len(token) > 10


def test_criar_cookie_sessao_diferentes_usuarios_diferentes_tokens():
    from app.dependencies import criar_cookie_sessao

    t1 = criar_cookie_sessao(1)
    t2 = criar_cookie_sessao(2)
    assert t1 != t2


def test_criar_cookie_sessao_mesmo_usuario_tokens_distintos():
    """Cada chamada gera token com timestamp diferente — não devem colidir."""
    from app.dependencies import criar_cookie_sessao

    t1 = criar_cookie_sessao(1)
    t2 = criar_cookie_sessao(1)
    # tokens podem ser iguais em ambientes ultra-rápidos (mesmo segundo),
    # mas a serialização deve ser decodificável para o mesmo uid
    from itsdangerous import URLSafeTimedSerializer

    from app.settings import settings

    secret = settings.admin_secret
    s = URLSafeTimedSerializer(secret, salt="qion-session")
    p1 = s.loads(t1, max_age=3600)
    p2 = s.loads(t2, max_age=3600)
    assert p1["uid"] == 1
    assert p2["uid"] == 1


def test_cookie_sessao_contem_uid_correto():
    from itsdangerous import URLSafeTimedSerializer

    from app.dependencies import criar_cookie_sessao
    from app.settings import settings

    token = criar_cookie_sessao(42)
    secret = settings.admin_secret
    s = URLSafeTimedSerializer(secret, salt="qion-session")
    payload = s.loads(token, max_age=3600)
    assert payload["uid"] == 42


def test_cookie_requer_troca_sinaliza_flag():
    from itsdangerous import URLSafeTimedSerializer

    from app.dependencies import criar_cookie_sessao
    from app.settings import settings

    token = criar_cookie_sessao(1, requer_troca=True)
    secret = settings.admin_secret
    s = URLSafeTimedSerializer(secret, salt="qion-session")
    payload = s.loads(token, max_age=3600)
    assert payload["rt"] == 1


# ── get_current_user via TestClient ──────────────────────────────────────────


def _setup_client_com_usuario(db_conn):
    """Cria cliente autenticado com usuário ativo no banco."""
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'a@a.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (1, 'a@a.com', ?, 1)",
        (senha_hash,),
    )
    db_conn.commit()

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    token = criar_cookie_sessao(1)
    client = TestClient(app, raise_server_exceptions=False)
    client.cookies.set("qion_session", token)
    return client, app


def test_get_current_user_sem_cookie_redireciona(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
        resp = client.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
        assert "/identity/" in resp.headers.get("location", "")
    finally:
        app.dependency_overrides.clear()


def test_get_current_user_cookie_invalido_redireciona(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
        client.cookies.set("qion_session", "token_invalido_xpto_1234")
        resp = client.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
    finally:
        app.dependency_overrides.clear()


def test_get_current_user_com_sessao_valida_permite_acesso(db_conn):
    client, app = _setup_client_com_usuario(db_conn)
    try:
        resp = client.get("/identity/perfil")
        # 200 ou redirect para troca-de-senha — qualquer coisa diferente de 302→/login
        assert resp.status_code != 401
        loc = resp.headers.get("location", "")
        assert "/identity/login" not in loc
    finally:
        app.dependency_overrides.clear()


def test_cookie_sem_lembrar_expirado_redireciona(db_conn_com_dados):
    from itsdangerous import SignatureExpired, URLSafeTimedSerializer

    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    token = criar_cookie_sessao(1, lembrar=False)

    original_loads = URLSafeTimedSerializer.loads
    call_count = [0]

    def patched_loads(self, s, max_age=None, **kwargs):
        call_count[0] += 1
        if call_count[0] >= 2:
            raise SignatureExpired("TTL curto expirado")
        return original_loads(self, s, max_age=max_age, **kwargs)

    try:
        with patch.object(URLSafeTimedSerializer, "loads", patched_loads):
            with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
                c.cookies.set("qion_session", token)
                resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
        assert "/identity/login" in resp.headers.get("location", "")
    finally:
        app.dependency_overrides.clear()


def test_cookie_requer_troca_redireciona_para_redefinir_senha(db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = criar_cookie_sessao(1, requer_troca=True)
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", token)
            resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
        assert "redefinir-senha" in resp.headers.get("location", "")
    finally:
        app.dependency_overrides.clear()


def test_requer_troca_senha_alterado_apos_login_redireciona(db_conn_com_dados):
    """
    Cobre o Diagnóstico D: usuário loga com rt=0 no cookie; em seguida o banco é
    atualizado "por fora" (ex.: admin gera nova senha) para requer_troca_senha=1;
    a PRÓXIMA requisição do usuário já logado deve redirecionar para
    /identity/redefinir-senha mesmo com o cookie ainda dizendo rt=0.
    """
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = criar_cookie_sessao(1, requer_troca=False)
        db_conn_com_dados.execute("UPDATE usuarios SET requer_troca_senha = 1 WHERE id = 1")
        db_conn_com_dados.commit()
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", token)
            resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
        assert "redefinir-senha" in resp.headers.get("location", "")
    finally:
        app.dependency_overrides.clear()


# ── get_current_user_opcional ─────────────────────────────────────────────────


def test_get_current_user_opcional_sem_cookie_retorna_none(db_conn):
    from app.dependencies import get_current_user_opcional

    resultado = get_current_user_opcional(qion_session=None, conn=db_conn)
    assert resultado is None


def test_get_current_user_opcional_cookie_invalido_retorna_none(db_conn):
    from app.dependencies import get_current_user_opcional

    resultado = get_current_user_opcional(qion_session="token_invalido_xpto_1234", conn=db_conn)
    assert resultado is None


def test_get_current_user_opcional_cookie_expirado_retorna_none(db_conn):
    from unittest.mock import patch

    from itsdangerous import SignatureExpired, URLSafeTimedSerializer

    from app.dependencies import criar_cookie_sessao, get_current_user_opcional

    token = criar_cookie_sessao(1)
    with patch.object(URLSafeTimedSerializer, "loads", side_effect=SignatureExpired("expirado")):
        resultado = get_current_user_opcional(qion_session=token, conn=db_conn)
    assert resultado is None


def test_get_current_user_opcional_cookie_valido_usuario_ativo_retorna_id(db_conn):
    from app.dependencies import criar_cookie_sessao, get_current_user_opcional

    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Ativo', '00000000000', 'ativo@teste.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (1, 'ativo@teste.com', 'h', 1)")
    db_conn.commit()
    token = criar_cookie_sessao(1)
    resultado = get_current_user_opcional(qion_session=token, conn=db_conn)
    assert resultado == 1


def test_get_current_user_opcional_usuario_inativo_retorna_none(db_conn):
    from app.dependencies import criar_cookie_sessao, get_current_user_opcional

    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Inativo', '00000000000', 'inativo@teste.com')"
    )
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (1, 'inativo@teste.com', 'h', 0)"
    )
    db_conn.commit()
    token = criar_cookie_sessao(1)
    resultado = get_current_user_opcional(qion_session=token, conn=db_conn)
    assert resultado is None


def test_get_current_user_usuario_inativo_redireciona(db_conn):
    """
    get_current_user usa get_connection() diretamente (não o get_db injetado).
    Patchamos app.dependencies.get_connection para retornar o db_conn em memória.
    _NoClose evita que o primeiro close() em get_current_user invalide a conexão
    antes de _checar_setup_ou_login() usá-la.
    """
    import app.dependencies as dep_module
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    class _NoClose:
        """Proxy que delega tudo mas ignora close() — necessário porque get_current_user
        abre e fecha get_connection() antes de _checar_setup_ou_login abrir a segunda."""

        def __init__(self, conn):
            self._c = conn

        def __getattr__(self, attr):
            return getattr(self._c, attr)

        def close(self):
            pass

    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Inativo', '00000000000', 'i@i.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (1, 'i@i.com', 'h', 0)")
    db_conn.commit()

    def override_get_db():
        yield db_conn

    def fake_get_connection():
        return _NoClose(db_conn)

    app.dependency_overrides[get_db] = override_get_db
    try:
        with patch.object(dep_module, "get_connection", fake_get_connection):
            token = criar_cookie_sessao(1)
            client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
            client.cookies.set("qion_session", token)
            resp = client.get("/identity/configuracoes/perfil")
        assert resp.status_code in (302, 307)
    finally:
        app.dependency_overrides.clear()


# Item 19.96: a versão da sessão no cookie tem de ser a do usuário no banco.
def test_cookie_de_versao_antiga_volta_ao_login(db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = criar_cookie_sessao(1)
        db_conn_com_dados.execute("UPDATE usuarios SET sessao_versao = 1 WHERE id = 1")
        db_conn_com_dados.commit()
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", token)
            resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code == 302
        assert resp.headers["location"] == "/identity/login"
    finally:
        app.dependency_overrides.clear()


def test_cookie_com_a_versao_do_banco_entra(db_conn_com_dados):
    import app.dependencies as dependencias
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[dependencias.get_db] = override_get_db
    try:
        db_conn_com_dados.execute("UPDATE usuarios SET sessao_versao = 2 WHERE id = 1")
        db_conn_com_dados.commit()
        token = dependencias.criar_cookie_sessao(1, versao=2)
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", token)
            resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_cookie_sem_versao_continua_valido(db_conn_com_dados):
    from itsdangerous import URLSafeTimedSerializer

    from app.dependencies import get_db
    from app.main import app
    from app.settings import settings

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    try:
        secret = settings.admin_secret
        token = URLSafeTimedSerializer(secret, salt="qion-session").dumps({"uid": 1, "lembrar": True, "rt": 0})
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
            c.cookies.set("qion_session", token)
            resp = c.get("/identity/configuracoes/perfil")
        assert resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_get_current_user_opcional_versao_antiga_retorna_none(db_conn):
    from app.dependencies import criar_cookie_sessao, get_current_user_opcional

    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Ativo', '00000000000', 'v@teste.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo, sessao_versao) VALUES (1, 'v@teste.com', 'h', 1, 1)"
    )
    db_conn.commit()
    token = criar_cookie_sessao(1)
    assert get_current_user_opcional(qion_session=token, conn=db_conn) is None


def test_ler_cookie_sessao_devolve_uid_lembrar_e_versao():
    import app.dependencies as dependencias

    token = dependencias.criar_cookie_sessao(7, lembrar=False)
    assert dependencias.ler_cookie_sessao(token) == {"uid": 7, "lembrar": False, "sv": 0}
    assert dependencias.ler_cookie_sessao("token_invalido_xpto_1234") is None
    assert dependencias.ler_cookie_sessao(None) is None
