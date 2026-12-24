import bcrypt

# ── GET /identity/alterar-senha ───────────────────────────────────────────────


def test_get_alterar_senha_retorna_200(client_autenticado):
    resp = client_autenticado.get("/identity/alterar-senha")
    assert resp.status_code == 200


def test_get_alterar_senha_exibe_formulario(client_autenticado):
    resp = client_autenticado.get("/identity/alterar-senha")
    assert "Alterar Senha" in resp.text
    assert 'name="senha_atual"' in resp.text
    assert 'name="senha_nova"' in resp.text
    assert 'name="senha_nova_confirm"' in resp.text


def test_get_alterar_senha_requer_autenticacao(client):
    resp = client.get("/identity/alterar-senha", follow_redirects=False)
    assert resp.status_code == 302


# ── POST /identity/alterar-senha — sucesso ────────────────────────────────────


def test_post_alterar_senha_sucesso_redireciona(client_autenticado):
    resp = client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "novaSenha99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/alterar-senha?ok=1"


def test_post_alterar_senha_sucesso_regrava_hash(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "novaSenha99",
        },
    )
    row = db_conn_com_dados.execute("SELECT senha_hash FROM usuarios WHERE id = 1").fetchone()
    assert bcrypt.checkpw(b"novaSenha99", row["senha_hash"].encode())


# ── POST /identity/alterar-senha — erros ─────────────────────────────────────


def test_post_alterar_senha_confirmacao_divergente_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "diferente99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "As senhas não coincidem" in resp.text


def test_post_alterar_senha_atual_incorreta_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "errada",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "novaSenha99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Senha atual incorreta" in resp.text


def test_post_alterar_senha_nova_curta_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "curta7",
            "senha_nova_confirm": "curta7",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "8 caracteres" in resp.text


def test_post_alterar_senha_requer_autenticacao(client):
    resp = client.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "novaSenha99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302


# Item 19.96: a troca de senha mantém esta sessão e derruba as outras cópias do cookie.
def test_post_alterar_senha_mantem_esta_sessao_e_derruba_as_outras(client_autenticado):
    antigo = client_autenticado.cookies.get("qion_session")
    resp = client_autenticado.post(
        "/identity/alterar-senha",
        data={
            "senha_atual": "senha123",
            "senha_nova": "novaSenha99",
            "senha_nova_confirm": "novaSenha99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    novo = resp.cookies.get("qion_session")
    assert novo
    client_autenticado.cookies.clear()
    client_autenticado.cookies.set("qion_session", novo)
    assert client_autenticado.get("/identity/alterar-senha", follow_redirects=False).status_code == 200
    client_autenticado.cookies.clear()
    client_autenticado.cookies.set("qion_session", antigo)
    resp = client_autenticado.get("/identity/alterar-senha", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/identity/login"
