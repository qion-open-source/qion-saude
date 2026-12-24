import io
import re

import pytest

from tests.conftest import consentir_whatsapp, senha_hash_teste


def _png_minimo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_login_credenciais_corretas(client, db_conn):
    senha_hash = senha_hash_teste("minhasenha")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'admin@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'admin@test.com', ?)", (senha_hash,)
    )
    db_conn.commit()

    resp = client.post(
        "/identity/login", data={"email": "admin@test.com", "senha": "minhasenha"}, follow_redirects=False
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento"
    assert "qion_session" in resp.cookies


def test_login_senha_errada(client, db_conn):
    senha_hash = senha_hash_teste("minhasenha")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'admin@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'admin@test.com', ?)", (senha_hash,)
    )
    db_conn.commit()

    resp = client.post("/identity/login", data={"email": "admin@test.com", "senha": "errada"})
    assert resp.status_code == 401


def test_logout(client_autenticado):
    resp = client_autenticado.get("/identity/logout", follow_redirects=False)
    assert resp.status_code == 303


def test_login_form_autocomplete_mobile(client):
    resp = client.get("/identity/login")
    assert resp.status_code == 200
    assert 'autocomplete="current-password"' in resp.text
    assert 'autocomplete="username"' in resp.text


_TPL_RECUPERAR_SENHA_COMPONENTES = (
    '[{"type": "BODY", "text": "Seu codigo e {{1}}"}, '
    '{"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Copiar codigo", "url": "https://q.example/{{1}}"}]}]'
)


def _seed_template_recuperar_senha(conn) -> None:
    conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('tpl-rec', 'tpl_recuperar_senha', 'pt_BR', 'AUTHENTICATION', 'APPROVED', ?, 'recuperar_senha')",
        (_TPL_RECUPERAR_SENHA_COMPONENTES,),
    )
    conn.commit()


def test_recuperar_senha_nunca_exibe_segredo_na_resposta(client, db_conn):
    """Regressão do achado ID-04 (auditoria estática 360, 2026-07-22): nenhum segredo
    (senha antiga ou token) pode aparecer em texto puro na resposta HTTP. Com o redesenho
    para código de verificação, a resposta só confirma a etapa de código, nunca um segredo."""
    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Com Telefone', '00000000000', 'comtel@test.com', '+5511999998888')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'comtel@test.com', 'x')")
    db_conn.commit()

    resp = client.post("/identity/recuperar-senha", data={"email": "comtel@test.com"})
    assert resp.status_code == 200
    assert "código de verificação" in resp.text
    assert "senha-temp" not in resp.text


def test_post_recuperar_senha_sempre_exibe_etapa_codigo(client, db_conn):
    """Anti-enumeração (Decisão 2, Ciclo 6): a resposta é idêntica tanto para um e-mail
    inexistente quanto para um e-mail existente sem telefone — em ambos os casos a etapa
    de código é exibida, nunca uma senha ou aviso distinto que revele se a conta existe."""
    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) "
        "VALUES ('Usuario Sem Telefone', '11111111111', 'semtel@test.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'semtel@test.com', 'x')")
    db_conn.commit()

    resp_sem_telefone = client.post("/identity/recuperar-senha", data={"email": "semtel@test.com"})
    resp_inexistente = client.post("/identity/recuperar-senha", data={"email": "naoexiste@test.com"})

    assert resp_sem_telefone.status_code == 200
    assert resp_inexistente.status_code == 200
    assert "código de verificação" in resp_sem_telefone.text
    assert "código de verificação" in resp_inexistente.text
    assert "senha-temp" not in resp_sem_telefone.text
    assert "senha-temp" not in resp_inexistente.text
    assert 'name="codigo"' in resp_sem_telefone.text
    assert 'name="codigo"' in resp_inexistente.text


# Item 25.5: e-mail sem conta também leva um token no campo oculto, sem linha no banco.
def test_post_recuperar_senha_sem_conta_tambem_traz_token(client, db_conn):
    resp = client.post("/identity/recuperar-senha", data={"email": "naoexiste@test.com"})

    token = re.search(r'name="token" value="([^"]*)"', resp.text).group(1)
    assert len(token) >= 32
    assert db_conn.execute("SELECT COUNT(*) FROM codigos_verificacao_whatsapp").fetchone()[0] == 0


def test_post_recuperar_senha_confirmar_sucesso_cria_sessao_e_redireciona(client, db_conn, monkeypatch):
    import app.services.identity as svc_identity

    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Com Telefone', '22222222222', 'confirma@test.com', '+5511999997777')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'confirma@test.com', 'x')")
    consentir_whatsapp(db_conn)
    monkeypatch.setattr(svc_identity, "gerar_codigo_verificacao", lambda: "123456")

    client.post("/identity/recuperar-senha", data={"email": "confirma@test.com"})
    token = db_conn.execute("SELECT token FROM codigos_verificacao_whatsapp ORDER BY id DESC LIMIT 1").fetchone()[
        "token"
    ]

    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={"token": token, "codigo": "123456", "senha_nova": "novasenha123", "senha_nova_confirm": "novasenha123"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento"
    assert "qion_session" in resp.cookies
    usuario_id = db_conn.execute("SELECT id FROM usuarios WHERE email = 'confirma@test.com'").fetchone()["id"]
    row = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    assert row["senha_hash"] != "x"


def test_post_recuperar_senha_confirmar_codigo_errado_incrementa_tentativa_e_retorna_422(client, db_conn, monkeypatch):
    import app.services.identity as svc_identity

    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Com Telefone', '33333333333', 'errado@test.com', '+5511999996666')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'errado@test.com', 'x')")
    consentir_whatsapp(db_conn)
    monkeypatch.setattr(svc_identity, "gerar_codigo_verificacao", lambda: "123456")

    client.post("/identity/recuperar-senha", data={"email": "errado@test.com"})
    row = db_conn.execute("SELECT id, token FROM codigos_verificacao_whatsapp ORDER BY id DESC LIMIT 1").fetchone()

    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "token": row["token"],
            "codigo": "000000",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "novasenha123",
        },
    )

    assert resp.status_code == 422
    tentativas = db_conn.execute(
        "SELECT tentativas FROM codigos_verificacao_whatsapp WHERE id = ?", (row["id"],)
    ).fetchone()["tentativas"]
    assert tentativas == 1


def test_post_recuperar_senha_confirmar_token_invalido_retorna_422_mensagem_generica(client, db_conn):
    resp_vazio = client.post(
        "/identity/recuperar-senha/confirmar",
        data={"token": "", "codigo": "123456", "senha_nova": "novasenha123", "senha_nova_confirm": "novasenha123"},
    )
    resp_inexistente = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "token": "token-que-nao-existe",
            "codigo": "123456",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "novasenha123",
        },
    )

    assert resp_vazio.status_code == 422
    assert resp_inexistente.status_code == 422
    assert "Código inválido ou expirado" in resp_vazio.text
    assert "Código inválido ou expirado" in resp_inexistente.text


def test_post_recuperar_senha_confirmar_senhas_nao_coincidem_422(client, db_conn):
    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "token": "qualquer-token",
            "codigo": "123456",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "outrasenha456",
        },
    )
    assert resp.status_code == 422
    assert "não coincidem" in resp.text


def test_fechar_servidor_rota_removida(client_autenticado, monkeypatch):
    import app.routers.identity as identity_router

    async def _fake_desligar():
        pass

    monkeypatch.setattr(identity_router, "_desligar_servidor", _fake_desligar, raising=False)
    resp = client_autenticado.post("/identity/fechar", follow_redirects=False)
    assert resp.status_code in (404, 405)


def test_encerrar_producao_faz_logout(client_autenticado, monkeypatch):
    import app.routers.identity as identity_router

    monkeypatch.setattr(identity_router.settings, "secure_cookies", True)
    resp = client_autenticado.post("/identity/encerrar", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/login"
    assert "qion_session" not in resp.cookies


def test_encerrar_desenvolvimento_faz_logout_sem_desligar_servidor(client_autenticado, monkeypatch):
    import app.routers.identity as identity_router

    chamou = {"desligou": False}

    async def _fake_desligar():
        chamou["desligou"] = True

    monkeypatch.setattr(identity_router, "_desligar_servidor", _fake_desligar, raising=False)
    resp = client_autenticado.post("/identity/encerrar", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/login"
    assert "qion_session" not in resp.cookies
    assert chamou["desligou"] is False


def test_horarios_requer_autenticacao(client):
    resp = client.get("/identity/horarios", follow_redirects=False)
    assert resp.status_code == 302


def test_get_horarios_pendencia_agendamento_exibe_aviso(client_autenticado):
    resp = client_autenticado.get("/identity/horarios?pendencia=agendamento")
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert "necessário cadastrar seus dados profissionais" in resp.text


def test_get_horarios_sem_pendencia_nao_exibe_aviso(client_autenticado):
    resp = client_autenticado.get("/identity/horarios")
    assert "necessário cadastrar seus dados profissionais" not in resp.text


def test_salvar_horarios(client_autenticado):
    resp = client_autenticado.post(
        "/identity/horarios",
        data={
            "dia_semana": ["1", "2"],
            "hora_inicio": ["08:00", "08:00"],
            "hora_fim": ["17:00", "17:00"],
            "duracao_padrao_minutos": ["30", "30"],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303


# ── POST /identity/configuracoes/perfil/logomarca ───────────────────────────────


def test_post_perfil_logomarca_jpeg_valida_redireciona(client_autenticado, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    resp = client_autenticado.post(
        "/identity/configuracoes/perfil/logomarca",
        files={"logomarca_foto": ("logo.jpg", _png_minimo(), "image/jpeg")},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/configuracoes/perfil?ok=1"
    assert next(tmp_path.iterdir()).suffix == ".png"


# ── GET /identity/configuracoes/perfil/logomarca/{nome_arquivo} ────────────────


def test_get_perfil_logomarca_apos_upload_retorna_200(client_autenticado, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    client_autenticado.post(
        "/identity/configuracoes/perfil/logomarca",
        files={"logomarca_foto": ("logo.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name
    resp = client_autenticado.get(f"/identity/configuracoes/perfil/logomarca/{nome_arquivo}")
    assert resp.status_code == 200


def test_get_perfil_logomarca_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes/perfil/logomarca/nao-existe.png")
    assert resp.status_code == 404


def test_get_perfil_logomarca_de_outro_usuario_retorna_404(
    client_autenticado, db_conn_com_dados, tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient

    from app.dependencies import criar_cookie_sessao
    from app.main import app
    from tests.conftest import criar_usuario_com_papel

    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    client_autenticado.post(
        "/identity/configuracoes/perfil/logomarca",
        files={"logomarca_foto": ("logo.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name

    outro_uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "outro@teste.com")
    token = criar_cookie_sessao(outro_uid)
    with TestClient(app, raise_server_exceptions=False) as c2:
        c2.cookies.set("qion_session", token)
        resp = c2.get(f"/identity/configuracoes/perfil/logomarca/{nome_arquivo}")
    assert resp.status_code == 404


def test_get_recuperar_senha_codigo_abre_a_tela_sem_o_email_da_url(client):
    resp = client.get("/identity/recuperar-senha/codigo", params={"email": "fulano@test.com"})

    assert resp.status_code == 200
    assert 'name="email" value=""' in resp.text
    assert "fulano@test.com" not in resp.text
    assert 'name="codigo"' in resp.text


def test_post_recuperar_senha_confirmar_pelo_email_sem_token(client, db_conn, monkeypatch):
    import app.services.identity as svc_identity

    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Email', '44444444444', 'pelo-email@test.com', '+5511999995555')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'pelo-email@test.com', 'x')")
    consentir_whatsapp(db_conn)
    monkeypatch.setattr(svc_identity, "gerar_codigo_verificacao", lambda: "123456")
    client.post("/identity/recuperar-senha", data={"email": "pelo-email@test.com"})

    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "email": "pelo-email@test.com",
            "codigo": "123456",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "novasenha123",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento"
    assert "qion_session" in resp.cookies


def test_post_perfil_erro_reexibe_o_digitado(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    criar_usuario_com_papel(db_conn_com_dados, "colaborador", "outro@teste.com")

    resp = client_autenticado.post(
        "/identity/configuracoes/perfil",
        data={
            "nome_completo": "Nome Digitado",
            "email": "outro@teste.com",
            "cidade": "Cidade Digitada",
            "complemento": "Sala digitada",
            "senha_atual": "senha123",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "já está em uso por outro usuário" in resp.text
    assert 'value="Nome Digitado"' in resp.text
    assert 'value="outro@teste.com"' in resp.text
    assert 'value="Cidade Digitada"' in resp.text
    assert 'value="Sala digitada"' in resp.text


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado; senha e código não voltam.
@pytest.mark.parametrize("lembrar", [{"lembrar_de_mim": "1"}, {}])
def test_login_com_erro_devolve_o_email_e_a_caixa(client, db_conn_com_dados, lembrar):
    resp = client.post("/identity/login", data={"email": "prof@teste.com", "senha": "errada-x", **lembrar})

    assert resp.status_code == 401
    assert 'value="prof@teste.com"' in resp.text
    assert bool(re.search(r'name="lembrar_de_mim" value="1"\s+checked', resp.text)) == bool(lembrar)
    assert "errada-x" not in resp.text


def _enviar_horarios(client, inicio: str, fim: str):
    dados = {"dia_semana": [str(d) for d in range(1, 8)], "ativo_1": ["0", "1"]}
    dados.update({f"ativo_{d}": "0" for d in range(2, 8)})
    dados.update({"hora_inicio": [inicio], "hora_fim": [fim], "duracao_padrao_minutos": ["20"]})
    resp = client.post("/identity/horarios", data=dados, follow_redirects=False)
    assert resp.status_code == 422
    return resp.text


@pytest.mark.parametrize(("inicio", "fim"), [("18:00", "09:00"), ("", "17:00")])
def test_horarios_com_erro_devolve_o_enviado(client_autenticado, db_conn_com_dados, inicio, fim):
    db_conn_com_dados.execute(
        "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos, ativo)"
        " VALUES (1, 2, '09:00', '12:00', 45, 1)"
    )
    db_conn_com_dados.commit()

    html = _enviar_horarios(client_autenticado, inicio, fim)

    horas_inicio = re.findall(r'name="hora_inicio" value="([^"]*)"', html)
    horas_fim = re.findall(r'name="hora_fim" value="([^"]*)"', html)
    duracoes = re.findall(r'name="duracao_padrao_minutos"\s+value="([^"]*)"', html)
    # Domingo é o enviado; segunda, desmarcada e desabilitada, mostra o gravado.
    assert (horas_inicio[0], horas_fim[0], duracoes[0]) == (inicio, fim, "20")
    assert (horas_inicio[1], horas_fim[1], duracoes[1]) == ("09:00", "12:00", "45")
    marcados = [d for d in range(1, 8) if re.search(rf'name="ativo_{d}" value="1"\s+checked', html)]
    assert marcados == [1]


def test_recuperar_senha_confirmar_com_erro_devolve_o_email(client, db_conn):
    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "token": "",
            "email": "fulano@test.com",
            "codigo": "654321",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "outra456789",
        },
    )

    assert resp.status_code == 422
    assert re.search(r'name="email"[^>]*value="fulano@test.com"', resp.text)
    assert "654321" not in resp.text
    assert "novasenha123" not in resp.text


# Item 1.105 do painel Achados de Uso: o dia desmarcado não envia os horários e mantém os gravados.
def test_horarios_dia_desmarcado_mantem_o_gravado(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    db.execute("DELETE FROM usuario_horarios WHERE usuario_id = 1")
    db.execute(
        "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos, ativo)"
        " VALUES (1, 2, '09:00', '12:00', 45, 1)"
    )
    db.commit()
    dados = {"dia_semana": [str(d) for d in range(1, 8)], "ativo_1": ["0", "1"]}
    dados.update({f"ativo_{d}": "0" for d in range(2, 8)})
    dados.update({"hora_inicio": ["08:00"], "hora_fim": ["17:00"], "duracao_padrao_minutos": ["20"]})

    resp = client_autenticado.post("/identity/horarios", data=dados, follow_redirects=False)

    assert resp.status_code == 303
    linha = db.execute(
        "SELECT hora_inicio, hora_fim, duracao_padrao_minutos, ativo FROM usuario_horarios"
        " WHERE usuario_id = 1 AND dia_semana = 2"
    ).fetchone()
    assert tuple(linha) == ("09:00", "12:00", 45, 0)


# Item 19.96: Sair, Encerrar e a troca de senha derrubam as cópias antigas do cookie.
def _usar_cookie(client, token):
    client.cookies.clear()
    client.cookies.set("qion_session", token)


def _entra(client):
    return client.get("/identity/alterar-senha", follow_redirects=False)


def test_logout_derruba_a_copia_do_cookie(client_autenticado):
    antigo = client_autenticado.cookies.get("qion_session")
    client_autenticado.get("/identity/logout", follow_redirects=False)
    _usar_cookie(client_autenticado, antigo)
    resp = _entra(client_autenticado)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/identity/login"


def test_encerrar_derruba_a_copia_do_cookie(client_autenticado):
    antigo = client_autenticado.cookies.get("qion_session")
    client_autenticado.post("/identity/encerrar", follow_redirects=False)
    _usar_cookie(client_autenticado, antigo)
    resp = _entra(client_autenticado)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/identity/login"


def test_login_depois_de_encerrar_entra_de_novo(client_autenticado):
    client_autenticado.post("/identity/encerrar", follow_redirects=False)
    resp = client_autenticado.post(
        "/identity/login", data={"email": "prof@teste.com", "senha": "senha123"}, follow_redirects=False
    )
    assert resp.status_code == 303
    _usar_cookie(client_autenticado, resp.cookies["qion_session"])
    assert _entra(client_autenticado).status_code == 200


def test_logout_com_copia_ja_derrubada_nao_derruba_a_sessao_nova(client_autenticado):
    antigo = client_autenticado.cookies.get("qion_session")
    client_autenticado.post("/identity/encerrar", follow_redirects=False)
    resp = client_autenticado.post(
        "/identity/login", data={"email": "prof@teste.com", "senha": "senha123"}, follow_redirects=False
    )
    novo = resp.cookies["qion_session"]
    _usar_cookie(client_autenticado, antigo)
    client_autenticado.get("/identity/logout", follow_redirects=False)
    _usar_cookie(client_autenticado, novo)
    assert _entra(client_autenticado).status_code == 200


def test_redefinir_senha_mantem_esta_sessao_e_derruba_as_outras(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE usuarios SET requer_troca_senha = 1 WHERE id = 1")
    db_conn_com_dados.commit()
    antigo = client_autenticado.cookies.get("qion_session")
    resp = client_autenticado.post(
        "/identity/redefinir-senha",
        data={"senha_nova": "novaSenha99", "senha_nova_confirm": "novaSenha99"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    _usar_cookie(client_autenticado, resp.cookies["qion_session"])
    assert _entra(client_autenticado).status_code == 200
    _usar_cookie(client_autenticado, antigo)
    resp = _entra(client_autenticado)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/identity/login"


def test_recuperar_senha_confirmar_entra_com_a_versao_nova(client, db_conn, monkeypatch):
    import app.services.identity as svc_identity

    _seed_template_recuperar_senha(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Versao', '55555555555', 'versao@test.com', '+5511999996666')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'versao@test.com', 'x')")
    consentir_whatsapp(db_conn)
    monkeypatch.setattr(svc_identity, "gerar_codigo_verificacao", lambda: "123456")
    client.post("/identity/recuperar-senha", data={"email": "versao@test.com"})

    resp = client.post(
        "/identity/recuperar-senha/confirmar",
        data={
            "email": "versao@test.com",
            "codigo": "123456",
            "senha_nova": "novasenha123",
            "senha_nova_confirm": "novasenha123",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert _entra(client).status_code == 200


# Item 25.5: atrás do nginx o app só vê 127.0.0.1; o endereço de quem pediu vem no X-Real-IP.
@pytest.mark.parametrize(
    ("cliente", "cabecalhos", "esperado"),
    [
        (("127.0.0.1", 50000), [(b"x-real-ip", b"203.0.113.9")], "203.0.113.9"),
        (("::1", 50000), [(b"x-real-ip", b"2001:db8::1")], "2001:db8::1"),
        (("127.0.0.1", 50000), [], "127.0.0.1"),
        (("198.51.100.7", 50000), [(b"x-real-ip", b"203.0.113.9")], "198.51.100.7"),
    ],
    ids=["nginx-ipv4", "nginx-ipv6", "sem-nginx", "direto-ignora-cabecalho"],
)
def test_origem_do_pedido(cliente, cabecalhos, esperado):
    from starlette.requests import Request

    from app import dependencies

    pedido = Request({"type": "http", "method": "POST", "headers": cabecalhos, "client": cliente})
    assert dependencies.origem_do_pedido(pedido) == esperado


def test_post_login_bloqueado_num_endereco_responde_com_a_mensagem_do_limite(client, db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('U', '44444444444', 'limite@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'limite@test.com', ?)",
        (senha_hash_teste("certa"),),
    )
    db_conn.commit()
    for _ in range(5):
        client.post("/identity/login", data={"email": "limite@test.com", "senha": "errada"})

    resp = client.post("/identity/login", data={"email": "limite@test.com", "senha": "certa"}, follow_redirects=False)

    assert resp.status_code == 401
    assert "Muitas tentativas" in resp.text


# Item 25.6 (F2-05): sessão emprestada não troca a senha nem o e-mail de login.


def _hash_do_admin(db):
    return db.execute("SELECT senha_hash FROM usuarios WHERE id = 1").fetchone()["senha_hash"]


def test_post_redefinir_senha_sem_troca_obrigatoria_vai_para_alterar_senha(client_autenticado, db_conn_com_dados):
    antes = _hash_do_admin(db_conn_com_dados)
    resp = client_autenticado.post(
        "/identity/redefinir-senha",
        data={"senha_nova": "novaSenha99", "senha_nova_confirm": "novaSenha99"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/alterar-senha"
    assert _hash_do_admin(db_conn_com_dados) == antes


def test_get_redefinir_senha_sem_troca_obrigatoria_vai_para_alterar_senha(client_autenticado):
    resp = client_autenticado.get("/identity/redefinir-senha", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/alterar-senha"


def test_cookie_com_troca_ja_feita_sai_da_redefinicao_sem_voltar_para_ela(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    _usar_cookie(client_autenticado, criar_cookie_sessao(1, requer_troca=True, versao=0))
    resp = client_autenticado.get("/identity/redefinir-senha", follow_redirects=False)
    assert resp.status_code == 303
    _usar_cookie(client_autenticado, resp.cookies["qion_session"])
    assert _entra(client_autenticado).status_code == 200


def test_post_perfil_troca_de_email_sem_a_senha_atual_volta_com_erro(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/configuracoes/perfil",
        data={"nome_completo": "Profissional Teste", "email": "meu-novo@teste.com"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "informe a senha atual" in resp.text
    email = db_conn_com_dados.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"]
    assert email == "prof@teste.com"


def test_post_perfil_troca_de_email_com_a_senha_atual_grava(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/configuracoes/perfil",
        data={"nome_completo": "Profissional Teste", "email": "meu-novo@teste.com", "senha_atual": "senha123"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    email = db_conn_com_dados.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"]
    assert email == "meu-novo@teste.com"
    assert "senha123" not in resp.text


# Item 25.21: o telefone do perfil também recebe o código de recuperação (por WhatsApp).
def test_post_perfil_troca_de_telefone_sem_a_senha_atual_volta_com_erro(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/configuracoes/perfil",
        data={"nome_completo": "Profissional Teste", "email": "prof@teste.com", "telefone": "(11) 91234-5678"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Para trocar o telefone, informe a senha atual." in resp.text
    assert db_conn_com_dados.execute("SELECT telefone FROM pessoas WHERE id = 1").fetchone()["telefone"] is None


# Item 25.20: o código sai depois da resposta, para o tempo dela não dizer se o e-mail tem conta.
async def test_recuperar_senha_responde_antes_de_procurar_o_email(client, monkeypatch):
    import app.services.identity as svc_identity
    from app.main import app

    ordem, recebido, tamanho = [], [], []

    def _procurar(email, conn):
        ordem.append("procura")

    async def _receber():
        return {"type": "http.request", "body": b"email=fulano%40test.com", "more_body": False}

    async def _enviar(mensagem):
        if mensagem["type"] == "http.response.start":
            tamanho.append(int(dict(mensagem["headers"])[b"content-length"]))
        elif mensagem.get("body"):
            recebido.append(mensagem["body"])
            if len(b"".join(recebido)) == tamanho[0]:
                ordem.append("resposta")

    monkeypatch.setattr(svc_identity.repo, "buscar_usuario_por_email", _procurar)
    escopo = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/identity/recuperar-senha",
        "raw_path": b"/identity/recuperar-senha",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"testserver"), (b"content-type", b"application/x-www-form-urlencoded")],
        "client": ("198.51.100.7", 50000),
        "server": ("testserver", 80),
    }
    await app(escopo, _receber, _enviar)

    assert ordem == ["resposta", "procura"]


def test_recuperar_senha_com_falha_no_pedido_responde_igual_e_vai_ao_log(client, monkeypatch, caplog):
    import app.services.identity as svc_identity

    async def _falha(email, conn, **_kwargs):
        raise RuntimeError("banco ocupado")

    monkeypatch.setattr(svc_identity, "recuperar_senha", _falha)
    resp = client.post("/identity/recuperar-senha", data={"email": "fulano@test.com"})

    assert resp.status_code == 200
    assert 'name="codigo"' in resp.text
    assert "pedido de recuperação de senha não atendido: RuntimeError" in caplog.text
    assert "fulano@test.com" not in caplog.text


# Item 25.20: em produção get_db fecha a conexão no fim do pedido; ela tem de seguir aberta no segundo plano.
def test_recuperar_senha_grava_o_codigo_com_a_conexao_de_producao(client, db_conn_wal, monkeypatch):
    from app import database

    _seed_template_recuperar_senha(db_conn_wal)
    db_conn_wal.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Usuario Real', '66666666666', 'real@test.com', '+5511999994444')"
    )
    db_conn_wal.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'real@test.com', 'x')")
    consentir_whatsapp(db_conn_wal)
    caminho = db_conn_wal.execute("PRAGMA database_list").fetchone()["file"]

    # Sem a troca do get_db pelo do teste: get_connection abre o arquivo de db_conn_wal, nunca o banco real.
    monkeypatch.setattr(database, "caminho_banco", lambda: caminho)
    client.app.dependency_overrides.clear()
    resp = client.post("/identity/recuperar-senha", data={"email": "real@test.com"})

    token = re.search(r'name="token" value="([^"]*)"', resp.text).group(1)
    gravados = db_conn_wal.execute("SELECT token FROM codigos_verificacao_whatsapp").fetchall()
    assert [r["token"] for r in gravados] == [token]
