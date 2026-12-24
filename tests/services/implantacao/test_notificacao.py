import httpx
import pytest
from cryptography.fernet import Fernet

from app.services import email_config
from app.services.implantacao import notificacao
from app.settings import settings


@pytest.fixture
def fernet_key(monkeypatch):
    chave = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "email_fernet_key", chave)
    return chave


@pytest.fixture
def suporte_email_configurado(monkeypatch):
    monkeypatch.setattr(settings, "implantacao_suporte_email", "suporte@qion.example")
    return "suporte@qion.example"


def _criar_admin(db, email: str) -> int:
    cur = db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', ?, ?)", (email, email))
    cur2 = db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', 'administrador')",
        (cur.lastrowid, email),
    )
    db.commit()
    return cur2.lastrowid


def _configurar_email_ativo(db_conn, fernet_key) -> None:
    admin_id = _criar_admin(db_conn, "admin-notif@t.com")
    email_config.salvar(admin_id, {"api_key": "xkeysib-fake", "remetente_email": "no-reply@qion.example"}, db_conn)


def _mock_client_factory(monkeypatch, handler):
    cliente_original = httpx.AsyncClient

    def _factory(*args, **kwargs):
        return cliente_original(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(notificacao.httpx, "AsyncClient", _factory)


def test_notificar_inicio_sem_suporte_email_configurado_nao_envia(db_conn, fernet_key, monkeypatch):
    chamado = {"vezes": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        chamado["vezes"] += 1
        return httpx.Response(201, json={"messageId": "x"})

    _mock_client_factory(monkeypatch, handler)
    # settings.implantacao_suporte_email vazio por padrão -- nada deve ser enviado.
    notificacao.notificar_inicio(1, db_conn)
    assert chamado["vezes"] == 0


def test_notificar_inicio_envia_email_ao_suporte(db_conn, fernet_key, suporte_email_configurado, monkeypatch):
    _configurar_email_ativo(db_conn, fernet_key)
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturado["url"] = str(request.url)
        import json

        capturado["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "msg_1"})

    _mock_client_factory(monkeypatch, handler)
    notificacao.notificar_inicio(42, db_conn)

    assert capturado["body"]["to"] == [{"email": "suporte@qion.example", "name": "Suporte QiON"}]
    assert "42" in capturado["body"]["subject"]
    assert "iniciada" in capturado["body"]["subject"]


def test_notificar_inicio_usa_nome_da_marca_e_do_suporte(db_conn, fernet_key, suporte_email_configurado, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    monkeypatch.setattr(settings, "suporte_nome", "Fornecedor X")
    _configurar_email_ativo(db_conn, fernet_key)
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        capturado["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "msg_1"})

    _mock_client_factory(monkeypatch, handler)
    notificacao.notificar_inicio(42, db_conn)

    assert capturado["body"]["to"][0]["name"] == "Suporte Fornecedor X"
    assert capturado["body"]["subject"].startswith("Clínica Exemplo — Implantação #")


def test_notificar_sucesso_envia_com_contagens(db_conn, fernet_key, suporte_email_configurado, monkeypatch):
    _configurar_email_ativo(db_conn, fernet_key)
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        capturado["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "msg_2"})

    _mock_client_factory(monkeypatch, handler)
    notificacao.notificar_sucesso(42, {"erros": 0, "avisos": 2}, db_conn)

    assert "concluída" in capturado["body"]["subject"]
    assert "0 erro(s)" in capturado["body"]["textContent"]
    assert "2 aviso(s)" in capturado["body"]["textContent"]


def test_notificar_falha_envia_com_mensagem_de_erro(db_conn, fernet_key, suporte_email_configurado, monkeypatch):
    _configurar_email_ativo(db_conn, fernet_key)
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        capturado["body"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "msg_3"})

    _mock_client_factory(monkeypatch, handler)
    notificacao.notificar_falha(42, "arquivo corrompido", db_conn)

    assert "falhou" in capturado["body"]["subject"]
    assert "arquivo corrompido" in capturado["body"]["textContent"]


def test_notificar_sem_credencial_de_email_e_nao_fatal(db_conn, fernet_key, suporte_email_configurado):
    # Nenhuma configuração de e-mail ativa -- obter_gateway_email levanta
    # CredencialAusenteError internamente; notificar_* nunca propaga.
    notificacao.notificar_inicio(1, db_conn)


def test_notificar_falha_de_envio_e_nao_fatal(db_conn, fernet_key, suporte_email_configurado, monkeypatch):
    _configurar_email_ativo(db_conn, fernet_key)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"message": "erro interno"})

    _mock_client_factory(monkeypatch, handler)
    notificacao.notificar_inicio(1, db_conn)
