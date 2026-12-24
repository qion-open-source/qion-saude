import json

import httpx
import pytest
from cryptography.fernet import Fernet

from app.repositories import email_config as repo_email
from app.services import email_config
from app.services.email import brevo as email_brevo
from app.services.email import crypto
from app.settings import settings
from tests.services.concorrencia import outro_pedido_na_leitura


@pytest.fixture
def fernet_key(monkeypatch):
    chave = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "email_fernet_key", chave)
    return chave


def _criar_usuario(db, papel: str, email: str) -> int:
    cur = db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)", (f"U {papel}", email, email))
    cur2 = db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'x', ?)",
        (cur.lastrowid, email, papel),
    )
    db.commit()
    return cur2.lastrowid


# ── crypto ──────────────────────────────────────────────────────────────────


def test_crypto_round_trip(fernet_key):
    claro = b"xkeysib-fake-credencial"
    assert crypto.decifrar(crypto.cifrar(claro)) == claro


def test_crypto_token_nao_e_texto_puro(fernet_key):
    claro = b"segredo"
    assert crypto.cifrar(claro) != claro


def test_crypto_gera_e_persiste_chave_quando_ausente(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    monkeypatch.setattr(crypto, "_ENV_PATH", env)
    monkeypatch.setattr(settings, "email_fernet_key", "")

    f = crypto.get_fernet()
    assert settings.email_fernet_key
    assert "QUION_EMAIL_FERNET_KEY=" in env.read_text(encoding="utf-8")
    assert f.decrypt(f.encrypt(b"x")) == b"x"


def test_crypto_chave_propria_nao_e_a_de_pagamentos_nem_whatsapp(monkeypatch, tmp_path):
    monkeypatch.setattr(crypto, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(settings, "email_fernet_key", "")
    monkeypatch.setattr(settings, "pagamentos_fernet_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "wapp_fernet_key", Fernet.generate_key().decode())

    crypto.get_fernet()
    assert settings.email_fernet_key != settings.pagamentos_fernet_key
    assert settings.email_fernet_key != settings.wapp_fernet_key


# ── email_config service ─────────────────────────────────────────────────────


def test_salvar_exige_administrador(db_conn, fernet_key):
    colab = _criar_usuario(db_conn, "colaborador", "colab@t.com")
    with pytest.raises(ValueError, match="exclusiva do administrador"):
        email_config.salvar(colab, {"api_key": "xkeysib-fake-1", "remetente_email": "a@a.com"}, db_conn)


def test_salvar_cria_config_e_obter_ativa_decifra(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(
        adm,
        {"api_key": "xkeysib-fake-abc", "remetente_email": "no-reply@qion.example", "remetente_nome": "QiON"},
        db_conn,
    )

    ativa = email_config.obter_ativa(db_conn)
    assert ativa["api_key"] == "xkeysib-fake-abc"
    assert ativa["remetente_email"] == "no-reply@qion.example"
    assert ativa["remetente_nome"] == "QiON"
    row = repo_email.buscar_config_por_usuario(adm, db_conn)
    assert row["api_key_cifrada"] != "xkeysib-fake-abc"


def test_salvar_sem_api_key_no_primeiro_cadastro_falha(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    with pytest.raises(ValueError, match="API key do Brevo é obrigatória"):
        email_config.salvar(adm, {"remetente_email": "no-reply@qion.example"}, db_conn)


def test_salvar_sem_remetente_email_no_primeiro_cadastro_falha(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    with pytest.raises(ValueError, match="e-mail do remetente é obrigatório"):
        email_config.salvar(adm, {"api_key": "xkeysib-fake-1"}, db_conn)


def test_salvar_api_key_em_branco_mantem_a_anterior(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-orig", "remetente_email": "no-reply@qion.example"}, db_conn)
    email_config.salvar(adm, {"api_key": "", "remetente_email": "novo@qion.example"}, db_conn)

    ativa = email_config.obter_ativa(db_conn)
    assert ativa["api_key"] == "xkeysib-fake-orig"
    assert ativa["remetente_email"] == "novo@qion.example"


def test_salvar_grava_auditoria_sem_credencial_em_texto_puro(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-secreta", "remetente_email": "no-reply@qion.example"}, db_conn)

    linhas = db_conn.execute(
        "SELECT dados_depois FROM log_auditoria WHERE entidade = 'usuario_email_config'"
    ).fetchall()
    assert linhas
    blob = " ".join(r["dados_depois"] or "" for r in linhas)
    assert "xkeysib-fake-secreta" not in blob


# ── chave ilegível e e-mail de teste (item 1.20) ───────────────────────────────


def _mock_brevo(monkeypatch, resposta: httpx.Response) -> dict:
    capturado = {}

    def handler(request: httpx.Request) -> httpx.Response:
        capturado["body"] = json.loads(request.content)
        return resposta

    cliente = httpx.AsyncClient(base_url="https://api.brevo.com", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(email_brevo, "_get_client", lambda: cliente)
    return capturado


def test_obter_usuario_marca_chave_ilegivel_quando_a_fernet_mudou(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "no-reply@qion.example"}, db_conn)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())

    config = email_config.obter_usuario(adm, db_conn)
    assert config.get("api_key_ilegivel") is True
    assert config["api_key"] == ""


def test_obter_usuario_chave_legivel_nao_marca_ilegivel(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "no-reply@qion.example"}, db_conn)

    assert email_config.obter_usuario(adm, db_conn).get("api_key_ilegivel") is False


async def test_enviar_email_teste_envia_para_o_email_do_administrador(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "no-reply@qion.example"}, db_conn)
    capturado = _mock_brevo(monkeypatch, httpx.Response(201, json={"messageId": "msg_t"}))

    destino = await email_config.enviar_email_teste(adm, db_conn)
    assert destino == "adm@t.com"
    assert capturado["body"]["to"][0]["email"] == "adm@t.com"
    assert capturado["body"]["sender"]["email"] == "no-reply@qion.example"


async def test_enviar_email_teste_recusa_da_brevo_vira_valueerror_com_o_motivo(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "no-reply@qion.example"}, db_conn)
    _mock_brevo(monkeypatch, httpx.Response(401, json={"code": "unauthorized", "message": "Key not found"}))

    with pytest.raises(ValueError, match="Key not found") as exc_info:
        await email_config.enviar_email_teste(adm, db_conn)
    assert "xkeysib-fake-1" not in str(exc_info.value)


async def test_enviar_email_teste_sem_configuracao_vira_valueerror(db_conn, fernet_key):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    with pytest.raises(ValueError, match="Cadastre a API key"):
        await email_config.enviar_email_teste(adm, db_conn)


async def test_enviar_email_teste_com_chave_ilegivel_vira_valueerror(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "no-reply@qion.example"}, db_conn)
    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())

    with pytest.raises(ValueError, match="não pôde ser lida"):
        await email_config.enviar_email_teste(adm, db_conn)


def test_salvar_confere_o_papel_dentro_da_transacao(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    sql = "UPDATE usuarios SET papel = 'colaborador' WHERE id = ?"
    outro_pedido_na_leitura(
        monkeypatch, email_config.repo_identity, "buscar_usuario_com_papel_por_id", db_conn, sql, (adm,)
    )
    with pytest.raises(ValueError, match="exclusiva do administrador"):
        email_config.salvar(adm, {"api_key": "xkeysib-fake-1", "remetente_email": "a@a.com"}, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuario_email_config").fetchone()[0] == 0


def test_salvar_confere_a_configuracao_dentro_da_transacao(db_conn, fernet_key, monkeypatch):
    adm = _criar_usuario(db_conn, "administrador", "adm@t.com")
    email_config.salvar(adm, {"api_key": "xkeysib-fake-orig", "remetente_email": "orig@qion.example"}, db_conn)
    sql = "UPDATE usuario_email_config SET remetente_email = 'outro@qion.example' WHERE usuario_id = ?"
    outro_pedido_na_leitura(monkeypatch, email_config.repo, "buscar_config_por_usuario", db_conn, sql, (adm,))
    with pytest.raises(ValueError, match="alterada enquanto você editava"):
        email_config.salvar(adm, {"api_key": "", "remetente_email": ""}, db_conn)
    row = db_conn.execute("SELECT remetente_email FROM usuario_email_config WHERE usuario_id = ?", (adm,)).fetchone()
    assert row["remetente_email"] == "outro@qion.example"
