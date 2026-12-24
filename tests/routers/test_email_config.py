import httpx
from cryptography.fernet import Fernet

from app.services import email_config as svc_email_config
from app.services.email import brevo as email_brevo
from app.settings import settings


def test_get_config_retorna_html(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_config_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert resp.status_code == 403


def test_get_config_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert resp.status_code == 403


def test_post_config_api_key_ausente_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "no-reply@qion.example", "remetente_nome": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_post_config_remetente_email_ausente_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "xkeysib-fake-1", "remetente_email": "", "remetente_nome": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_post_config_valido_grava_no_banco(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "xkeysib-fake-123", "remetente_email": "no-reply@qion.example", "remetente_nome": "QiON"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT remetente_email, remetente_nome, api_key_cifrada FROM usuario_email_config WHERE usuario_id = 1"
    ).fetchone()
    assert row["remetente_email"] == "no-reply@qion.example"
    assert row["remetente_nome"] == "QiON"
    assert row["api_key_cifrada"]
    assert row["api_key_cifrada"] != "xkeysib-fake-123"


def test_get_config_nunca_expoe_api_key_em_claro(client_autenticado, db_conn_com_dados):
    # T-07: regressão que voltasse a pré-preencher value="{{ api_key }}" no
    # formulário romperia a confidencialidade da API key do Brevo.
    client_autenticado.post(
        "/identity/configuracoes/email",
        data={
            "api_key": "segredo_super_secreto_123",
            "remetente_email": "no-reply@qion.example",
            "remetente_nome": "",
        },
        follow_redirects=False,
    )
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert resp.status_code == 200
    assert "segredo_super_secreto_123" not in resp.text


def test_post_config_erro_422_nao_expoe_api_key_em_claro(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "outro_segredo_em_claro_456", "remetente_email": "", "remetente_nome": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "outro_segredo_em_claro_456" not in resp.text


def test_post_config_api_key_em_branco_mantem_atual(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "api_key_original", "remetente_email": "no-reply@qion.example", "remetente_nome": ""},
        follow_redirects=False,
    )
    cifrada_original = db_conn_com_dados.execute(
        "SELECT api_key_cifrada FROM usuario_email_config WHERE usuario_id = 1"
    ).fetchone()["api_key_cifrada"]

    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "novo@qion.example", "remetente_nome": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT remetente_email, api_key_cifrada FROM usuario_email_config WHERE usuario_id = 1"
    ).fetchone()
    assert row["remetente_email"] == "novo@qion.example"
    assert row["api_key_cifrada"] == cifrada_original


# ── chave ilegível e e-mail de teste (item 1.20) ───────────────────────────────


def _cadastrar(client, monkeypatch) -> None:
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    client.post(
        "/identity/configuracoes/email",
        data={"api_key": "xkeysib-fake-rota", "remetente_email": "no-reply@qion.example", "remetente_nome": ""},
        follow_redirects=False,
    )


def _brevo_responde(monkeypatch, resposta: httpx.Response) -> None:
    cliente = httpx.AsyncClient(base_url="https://api.brevo.com", transport=httpx.MockTransport(lambda r: resposta))
    monkeypatch.setattr(email_brevo, "_get_client", lambda: cliente)


def test_get_config_mostra_botao_de_teste_e_ajuda_da_brevo(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert 'action="/identity/configuracoes/email/teste"' in resp.text
    assert "Enviar e-mail de teste" in resp.text
    assert "IPs autorizados" in resp.text
    assert "90 dias" in resp.text


def test_get_config_chave_ilegivel_mostra_aviso_e_esconde_o_teste(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    resp = client_autenticado.get("/identity/configuracoes/email")
    assert resp.status_code == 200
    assert "Chave cadastrada, mas não pôde ser lida" in resp.text
    assert "Recuperação de senha por e-mail ativa" not in resp.text
    assert 'action="/identity/configuracoes/email/teste"' not in resp.text


def test_configuracoes_mostra_chave_ilegivel_no_cartao_do_email(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Chave não pôde ser lida" in resp.text


def test_post_teste_envia_e_volta_com_aviso_de_sucesso(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    _brevo_responde(monkeypatch, httpx.Response(201, json={"messageId": "msg_r"}))
    resp = client_autenticado.post("/identity/configuracoes/email/teste", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/configuracoes/email?teste=ok"
    pagina = client_autenticado.get(resp.headers["location"])
    assert "E-mail de teste enviado para prof@teste.com" in pagina.text


def test_post_teste_recusa_da_brevo_mostra_o_motivo_sem_a_api_key(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    _brevo_responde(monkeypatch, httpx.Response(401, json={"code": "unauthorized", "message": "Key not found"}))
    resp = client_autenticado.post("/identity/configuracoes/email/teste", follow_redirects=False)
    assert resp.status_code == 422
    assert "Key not found" in resp.text
    assert "401" in resp.text
    assert "xkeysib-fake-rota" not in resp.text


def test_post_teste_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.post("/identity/configuracoes/email/teste", follow_redirects=False)
    assert resp.status_code == 403


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve os campos enviados.
def test_post_config_com_erro_devolve_o_enviado(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "no-reply@x.com", "remetente_nome": "Clinica X"},
    )

    assert resp.status_code == 422
    assert 'value="no-reply@x.com"' in resp.text
    assert 'value="Clinica X"' in resp.text


# Item 1.115 do painel Achados de Uso: a volta com erro mostra o status do canal como a abertura.
def _salvar_recusa(*_args):
    raise ValueError("A configuração foi alterada enquanto você editava. Abra a tela de novo e salve.")


def test_post_config_com_erro_e_chave_ilegivel_mostra_o_aviso_da_abertura(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    monkeypatch.setattr(svc_email_config, "salvar", _salvar_recusa)

    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "no-reply@x.com", "remetente_nome": "Clinica X"},
    )

    assert resp.status_code == 422
    assert "Chave cadastrada, mas não pôde ser lida" in resp.text
    assert "Recuperação de senha por e-mail ativa" not in resp.text
    assert 'action="/identity/configuracoes/email/teste"' not in resp.text
    assert 'value="Clinica X"' in resp.text


def test_post_config_com_erro_mostra_o_endereco_do_teste(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    monkeypatch.setattr(svc_email_config, "salvar", _salvar_recusa)

    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "no-reply@x.com", "remetente_nome": ""},
    )

    assert resp.status_code == 422
    assert "Envia um e-mail para prof@teste.com" in resp.text


def _secao(html, titulo):
    assert titulo in html
    return html.split(titulo, 1)[1].split('<div class="card', 1)[0]


# Item 24.128: cada recusa aparece dentro do card do formulário que a causou.
def test_post_config_com_erro_mostra_a_recusa_no_card_das_credenciais(client_autenticado):
    resp = client_autenticado.post(
        "/identity/configuracoes/email",
        data={"api_key": "", "remetente_email": "no-reply@x.com", "remetente_nome": ""},
    )

    assert resp.status_code == 422
    cartao = _secao(resp.text, '<div class="section-title mb-3">Credenciais Brevo</div>')
    assert '<div class="alert alert-error">A API key do Brevo é obrigatória' in cartao
    assert resp.text.count("alert alert-error") == 1


def test_post_teste_recusa_aparece_no_card_do_status(client_autenticado, monkeypatch):
    _cadastrar(client_autenticado, monkeypatch)
    _brevo_responde(monkeypatch, httpx.Response(401, json={"code": "unauthorized", "message": "Key not found"}))

    resp = client_autenticado.post("/identity/configuracoes/email/teste")

    assert resp.status_code == 422
    cartao = _secao(resp.text, '<div class="section-title">Status do canal de e-mail</div>')
    assert "Key not found" in cartao
    assert resp.text.count("alert alert-error") == 1
