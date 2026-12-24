import json
import logging
import threading
from datetime import UTC, datetime, timedelta

import bcrypt
import httpx
import pytest
from cryptography.fernet import Fernet

from app.services import email_config
from app.services import identity as svc
from app.services.email import brevo as email_brevo
from app.services.email.exceptions import EmailGatewayIndisponivelError
from app.settings import settings
from tests.conftest import consentir_whatsapp, senha_hash_teste
from tests.services.concorrencia import outro_pedido_na_leitura

_TPL_CODIGO_COMPONENTES = json.dumps(
    [
        {"type": "BODY", "text": "Seu codigo de verificacao e {{1}}"},
        {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Copiar codigo", "url": "https://q.example/{{1}}"}]},
    ]
)


def _seed_template_codigo(conn, finalidade):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES (?, ?, 'pt_BR', 'AUTHENTICATION', 'APPROVED', ?, ?)
        """,
        (f"tpl-{finalidade}", f"tpl_{finalidade}", _TPL_CODIGO_COMPONENTES, finalidade),
    )
    conn.commit()


def _seed_usuario(conn, *, email="fulano@t.com", telefone="+5511999998888", senha="senhaantiga", cpf="00000000000"):
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) VALUES ('Fulano de Tal', ?, ?, ?)",
        (cpf, email, telefone),
    )
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, ?, ?)",
        (pessoa_id, email, senha_hash_teste(senha)),
    )
    consentir_whatsapp(conn)
    return conn.execute("SELECT id FROM usuarios WHERE email = ?", (email,)).fetchone()["id"]


# ── gerar_codigo_verificacao ──────────────────────────────────────────────────


def test_gerar_codigo_verificacao_seis_digitos_numericos():
    for _ in range(50):
        codigo = svc.gerar_codigo_verificacao()
        assert len(codigo) == 6
        assert codigo.isdigit()


def _configurar_email_ativo(conn, monkeypatch, api_key="xkeysib-fake-1"):
    # T1/T5: nenhum teste toca rede — o cliente httpx do BrevoEmailGateway é
    # trocado por um MockTransport antes de qualquer envio real ser tentado.
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"messageId": "msg_test"})

    mock_client = httpx.AsyncClient(base_url="https://api.brevo.com", transport=httpx.MockTransport(_handler))
    monkeypatch.setattr(email_brevo, "_get_client", lambda: mock_client)

    monkeypatch.setattr(settings, "email_fernet_key", Fernet.generate_key().decode())
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin Email', '99999999999', 'admemail@t.com')"
    )
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, 'admemail@t.com', 'x', 'administrador')",
        (pessoa_id,),
    )
    conn.commit()
    admin_id = conn.execute("SELECT id FROM usuarios WHERE email = 'admemail@t.com'").fetchone()["id"]
    email_config.salvar(admin_id, {"api_key": api_key, "remetente_email": "no-reply@qion.example"}, conn)


# ── solicitar_codigo_redefinicao_senha ────────────────────────────────────────


async def test_solicitar_codigo_sem_telefone_sem_email_configurado_levanta_valueerror(db_conn):
    uid = _seed_usuario(db_conn, telefone=None)
    with pytest.raises(ValueError, match="[Nn]enhum canal"):
        await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    # a linha do código não fica órfã quando nenhum canal está disponível
    assert db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0


async def test_solicitar_codigo_sem_template_sem_email_configurado_levanta_valueerror(db_conn):
    uid = _seed_usuario(db_conn)
    with pytest.raises(ValueError, match="[Nn]enhum canal"):
        await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    # a linha do código não fica órfã quando o enfileiramento falha
    assert db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0


async def test_solicitar_codigo_sem_telefone_com_email_configurado_cai_para_email(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    uid = _seed_usuario(db_conn, telefone=None)

    token = await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    assert token
    row = db_conn.execute("SELECT usuario_id FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()
    assert row["usuario_id"] == uid
    # não enfileira nada no WhatsApp — foi entregue por e-mail
    assert db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"] == 0


async def test_solicitar_codigo_whatsapp_indisponivel_email_falha_vira_valueerror(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    uid = _seed_usuario(db_conn, telefone=None)

    async def _falha(*args, **kwargs):
        raise EmailGatewayIndisponivelError("boom")

    monkeypatch.setattr(svc, "enviar_codigo_via_email", _falha)
    with pytest.raises(ValueError, match="[Ff]alha ao enviar"):
        await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    # a linha do código não fica órfã quando o envio por e-mail falha de fato
    assert db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0


async def test_solicitar_codigo_com_whatsapp_disponivel_prefere_whatsapp_a_email(db_conn, monkeypatch):
    _seed_template_codigo(db_conn, "recuperar_senha")
    _configurar_email_ativo(db_conn, monkeypatch)
    uid = _seed_usuario(db_conn)

    token = await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    assert token
    assert db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"] == 1


@pytest.mark.parametrize("consentimento", [None, 0], ids=["sem_registro", "revogado"])
async def test_solicitar_codigo_sem_consentimento_no_whatsapp_vai_por_email(db_conn, monkeypatch, consentimento):
    _seed_template_codigo(db_conn, "recuperar_senha")
    _configurar_email_ativo(db_conn, monkeypatch)
    uid = _seed_usuario(db_conn)
    if consentimento is None:
        db_conn.execute("DELETE FROM wapp_optin")
    else:
        db_conn.execute("UPDATE wapp_optin SET optin = ?", (consentimento,))
    db_conn.commit()

    _token, canal = await svc.solicitar_codigo_com_canal(uid, "recuperar_senha", db_conn)

    assert canal == "email"
    assert db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"] == 0


async def test_solicitar_codigo_caminho_feliz_grava_hash_enfileira_e_retorna_token(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid = _seed_usuario(db_conn)
    hash_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]

    token = await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    assert token
    row = db_conn.execute(
        "SELECT usuario_id, finalidade, token, codigo_hash, tentativas, usado_em FROM codigos_verificacao_whatsapp"
    ).fetchone()
    assert row["usuario_id"] == uid
    assert row["finalidade"] == "recuperar_senha"
    assert row["token"] == token
    assert row["tentativas"] == 0
    assert row["usado_em"] is None
    # nunca grava o código em texto puro — só o hash bcrypt
    assert not row["codigo_hash"].isdigit()
    assert len(row["codigo_hash"]) > 20

    msg = db_conn.execute("SELECT tipo, template_nome, finalidade, template_params FROM mensagem_fila").fetchone()
    assert msg["tipo"] == "template"
    assert msg["template_nome"] == "tpl_recuperar_senha"
    assert msg["finalidade"] == "recuperar_senha"
    params = json.loads(msg["template_params"])
    body = next(c for c in params["componentes"] if c["type"] == "body")
    botao = next(c for c in params["componentes"] if c["type"] == "button")
    assert len(body["parameters"]) == 1
    codigo_body = body["parameters"][0]["text"]
    assert codigo_body.isdigit() and len(codigo_body) == 6
    assert botao["parameters"][0]["text"] == codigo_body  # código também no botão "Copiar código"

    # a senha do usuário NÃO muda ao solicitar o código
    hash_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    assert hash_depois == hash_antes


# ── verificar_codigo_e_redefinir_senha ────────────────────────────────────────


def _codigo_real_para_token(db_conn, token, hashed):
    # helper: sobrescreve o codigo_hash da linha por um hash de código conhecido,
    # já que solicitar_codigo_redefinicao_senha nunca devolve o código em si.
    db_conn.execute("UPDATE codigos_verificacao_whatsapp SET codigo_hash = ? WHERE token = ?", (hashed, token))
    db_conn.commit()


async def _preparar_codigo(
    db_conn, finalidade="recuperar_senha", codigo="123456", email="fulano@t.com", cpf="00000000000"
):
    _seed_template_codigo(db_conn, finalidade)
    uid = _seed_usuario(db_conn, email=email, cpf=cpf)
    token = await svc.solicitar_codigo_redefinicao_senha(uid, finalidade, db_conn)
    _codigo_real_para_token(db_conn, token, bcrypt.hashpw(codigo.encode(), bcrypt.gensalt(rounds=4)).decode())
    return uid, token


async def test_verificar_codigo_correto_troca_senha_e_marca_usado(db_conn):
    uid, token = await _preparar_codigo(db_conn)
    svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)

    row = db_conn.execute("SELECT senha_hash, requer_troca_senha FROM usuarios WHERE id = ?", (uid,)).fetchone()
    assert bcrypt.checkpw(b"nova_senha_ok", row["senha_hash"].encode())
    assert row["requer_troca_senha"] == 0
    cod = db_conn.execute("SELECT usado_em FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()
    assert cod["usado_em"] is not None


async def test_verificar_codigo_errado_incrementa_tentativas_e_nao_troca_senha(db_conn):
    uid, token = await _preparar_codigo(db_conn)
    hash_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "000000", "nova_senha_ok", db_conn)
    row = db_conn.execute(
        "SELECT tentativas, usado_em FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)
    ).fetchone()
    assert row["tentativas"] == 1
    assert row["usado_em"] is None
    hash_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    assert hash_depois == hash_antes


async def test_verificar_codigo_expirado_rejeitado(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    passado = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    db_conn.execute("UPDATE codigos_verificacao_whatsapp SET expira_em = ? WHERE token = ?", (passado, token))
    db_conn.commit()
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)


async def test_verificar_codigo_ja_usado_rejeitado(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "outra_senha_ok", db_conn)


async def test_verificar_codigo_limite_de_tentativas_bloqueia_mesmo_com_codigo_certo(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    for _ in range(5):
        with pytest.raises(ValueError, match="inválido ou expirado"):
            svc.verificar_codigo_e_redefinir_senha(token, "000000", "nova_senha_ok", db_conn)
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)


async def test_verificar_codigo_senha_curta_rejeitada_e_codigo_nao_consumido(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    with pytest.raises(ValueError, match="8 caracteres"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "curta", db_conn)
    row = db_conn.execute(
        "SELECT tentativas, usado_em FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)
    ).fetchone()
    assert row["usado_em"] is None
    assert row["tentativas"] == 0


def test_verificar_token_inexistente_rejeitado(db_conn):
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha("token-que-nao-existe", "123456", "nova_senha_ok", db_conn)


async def test_senha_antiga_continua_valida_entre_solicitar_e_verificar(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid = _seed_usuario(db_conn, senha="senhaantiga")
    token = await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    _codigo_real_para_token(db_conn, token, bcrypt.hashpw(b"654321", bcrypt.gensalt(rounds=4)).decode())

    # a senha antiga ainda autentica enquanto o código não foi confirmado
    assert svc.autenticar("fulano@t.com", "senhaantiga", db_conn)["id"] == uid

    svc.verificar_codigo_e_redefinir_senha(token, "654321", "senha_nova_123", db_conn)
    with pytest.raises(ValueError):
        svc.autenticar("fulano@t.com", "senhaantiga", db_conn)
    assert svc.autenticar("fulano@t.com", "senha_nova_123", db_conn)["id"] == uid


# ── recuperar_senha (contrato novo: WhatsApp com fallback de e-mail) ───────────


async def test_recuperar_senha_email_inexistente_retorna_false_vazio(db_conn):
    assert await svc.recuperar_senha("naoexiste@t.com", db_conn) == (False, "")


async def test_recuperar_senha_sem_telefone_com_email_configurado_retorna_true_e_token(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    _seed_usuario(db_conn, email="semtel@t.com", telefone=None, cpf="11111111111")

    enfileirado, token = await svc.recuperar_senha("semtel@t.com", db_conn)
    assert enfileirado is True
    assert token


async def test_recuperar_senha_com_telefone_e_template_retorna_true_e_token(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid = _seed_usuario(db_conn)
    hash_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]

    enfileirado, token = await svc.recuperar_senha("fulano@t.com", db_conn)
    assert enfileirado is True
    assert token
    row = db_conn.execute(
        "SELECT token, finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (uid,)
    ).fetchone()
    assert row["token"] == token
    assert row["finalidade"] == "recuperar_senha"
    # não grava senha nem requer_troca_senha neste passo
    depois = db_conn.execute("SELECT senha_hash, requer_troca_senha FROM usuarios WHERE id = ?", (uid,)).fetchone()
    assert depois["senha_hash"] == hash_antes
    assert depois["requer_troca_senha"] == 0


async def test_recuperar_senha_sem_whatsapp_e_sem_email_configurado_retorna_false_vazio(db_conn):
    _seed_usuario(db_conn)
    assert await svc.recuperar_senha("fulano@t.com", db_conn) == (False, "")


async def test_recuperar_senha_gateway_email_indisponivel_nao_propaga_e_retorna_false_vazio(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    _seed_usuario(db_conn)

    async def _falha(*args, **kwargs):
        raise EmailGatewayIndisponivelError("boom")

    monkeypatch.setattr(svc, "enviar_codigo_via_email", _falha)
    # ValueError interna (conversão de EmailGatewayIndisponivelError) é absorvida
    # pelo except ValueError já existente em recuperar_senha — nunca um 500.
    assert await svc.recuperar_senha("fulano@t.com", db_conn) == (False, "")


# Item 19.122: o log leva só o tipo do erro; o motivo da Brevo aparece no e-mail de teste da configuração.
async def test_solicitar_codigo_recusa_da_brevo_registra_log_so_com_o_tipo_do_erro(db_conn, monkeypatch, caplog):
    _configurar_email_ativo(db_conn, monkeypatch)

    def _recusa(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": "unauthorized", "message": "unrecognised IP address 203.0.113.7"})

    recusa = httpx.AsyncClient(base_url="https://api.brevo.com", transport=httpx.MockTransport(_recusa))
    monkeypatch.setattr(email_brevo, "_get_client", lambda: recusa)
    uid = _seed_usuario(db_conn, telefone=None)
    caplog.set_level(logging.WARNING, logger="app.services.identity")

    with pytest.raises(ValueError):
        await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)
    assert "canal=email" in caplog.text
    assert "EmailGatewayIndisponivelError" in caplog.text
    assert "unrecognised IP address 203.0.113.7" not in caplog.text
    assert "xkeysib-fake-1" not in caplog.text
    assert "fulano@t.com" not in caplog.text


async def test_recuperar_senha_sem_canal_registra_log_sem_o_email(db_conn, caplog):
    _seed_usuario(db_conn, telefone=None)
    caplog.set_level(logging.WARNING, logger="app.services.identity")

    assert await svc.recuperar_senha("fulano@t.com", db_conn) == (False, "")
    assert "sem canal de entrega" in caplog.text
    assert "fulano@t.com" not in caplog.text


def test_autenticar_sucesso(db_conn):
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'a@a.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@a.com', ?)", (senha_hash,))
    db_conn.commit()

    usuario = svc.autenticar("a@a.com", "senha123", db_conn)
    assert usuario["email"] == "a@a.com"


def test_autenticar_senha_errada(db_conn):
    senha_hash = senha_hash_teste("certa")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'b@b.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'b@b.com', ?)", (senha_hash,))
    db_conn.commit()

    with pytest.raises(ValueError, match="E-mail ou senha incorretos"):
        svc.autenticar("b@b.com", "errada", db_conn)


def test_alterar_senha_correta(db_conn):
    senha_hash = senha_hash_teste("antiga")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'c@c.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', ?)", (senha_hash,))
    db_conn.commit()

    svc.alterar_senha(1, "antiga", "nova_senha123", db_conn)
    usuario = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id=1").fetchone()
    assert bcrypt.checkpw(b"nova_senha123", usuario["senha_hash"].encode())


# ── lockout automático ────────────────────────────────────────────────────────


def _criar_usuario(db_conn, email="lock@test.com"):
    senha_hash = senha_hash_teste("certa")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('U', '00000000001', ?)", (email,))
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, ?, ?)", (email, senha_hash))
    db_conn.commit()


def test_lockout_ativado_apos_5_tentativas_falhas(db_conn):
    _criar_usuario(db_conn)
    for _ in range(5):
        with pytest.raises(ValueError):
            svc.autenticar("lock@test.com", "errada", db_conn)
    row = db_conn.execute("SELECT bloqueado_ate, tentativas FROM tentativas_login").fetchone()
    assert row["bloqueado_ate"] is not None
    assert row["tentativas"] == 0  # zerado após ativar lockout


def test_autenticar_usuario_bloqueado_retorna_mensagem_especifica(db_conn):
    _criar_usuario(db_conn)
    for _ in range(5):
        with pytest.raises(ValueError):
            svc.autenticar("lock@test.com", "errada", db_conn)
    with pytest.raises(ValueError, match="Muitas tentativas"):
        svc.autenticar("lock@test.com", "certa", db_conn)


def test_autenticar_apos_expiracao_lockout_permite_login(db_conn):
    from datetime import datetime, timedelta

    _criar_usuario(db_conn)
    passado = (datetime.now(UTC) - timedelta(minutes=20)).isoformat()
    db_conn.execute(
        "INSERT INTO tentativas_login (chave, tentativas, bloqueado_ate) VALUES (?, 0, ?)",
        (svc._chave_tentativas("lock@test.com", ""), passado),
    )
    db_conn.commit()
    usuario = svc.autenticar("lock@test.com", "certa", db_conn)
    assert usuario["email"] == "lock@test.com"


def test_autenticar_usuario_requer_troca_senha_retorna_flag(db_conn):
    _criar_usuario(db_conn)
    db_conn.execute("UPDATE usuarios SET requer_troca_senha=1 WHERE email='lock@test.com'")
    db_conn.commit()
    usuario = svc.autenticar("lock@test.com", "certa", db_conn)
    assert usuario["requer_troca_senha"] == 1


# ── redefinir_senha ───────────────────────────────────────────────────────────


def test_redefinir_senha_curta_rejeitada(db_conn):
    _criar_usuario(db_conn)
    with pytest.raises(ValueError, match="8 caracteres"):
        svc.redefinir_senha(1, "123", db_conn)


def test_redefinir_senha_zera_flag_requer_troca(db_conn):
    _criar_usuario(db_conn)
    db_conn.execute("UPDATE usuarios SET requer_troca_senha=1 WHERE email='lock@test.com'")
    db_conn.commit()
    svc.redefinir_senha(1, "nova_senha_ok", db_conn)
    row = db_conn.execute("SELECT requer_troca_senha FROM usuarios WHERE id=1").fetchone()
    assert row["requer_troca_senha"] == 0


# ── atualizar_perfil ──────────────────────────────────────────────────────────


def _perfil_dados(**overrides):
    dados = {
        "nome_completo": "Fulano de Tal",
        "email": "fulano@test.com",
        "data_nascimento": None,
        "sexo": None,
        "telefone": None,
        "cep": None,
        "logradouro": None,
        "numero": None,
        "complemento": None,
        "bairro": None,
        "cidade": None,
        "estado": None,
    }
    dados.update(overrides)
    return dados


def test_atualizar_perfil_email_duplicado_lanca_erro(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'a@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@test.com', 'hash')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('B', '22222222222', 'b@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (2, 'b@test.com', 'hash')")
    db_conn.commit()

    with pytest.raises(ValueError, match="e-mail"):
        svc.atualizar_perfil(2, _perfil_dados(email="a@test.com"), db_conn)


def test_atualizar_perfil_mesmo_email_do_proprio_usuario_permitido(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'a@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@test.com', 'hash')")
    db_conn.commit()

    svc.atualizar_perfil(1, _perfil_dados(email="a@test.com", nome_completo="A Atualizado"), db_conn)
    row = db_conn.execute("SELECT nome_completo FROM pessoas WHERE id=1").fetchone()
    assert row["nome_completo"] == "A ATUALIZADO"


def _seed_perfil_usuario(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'a@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@test.com', ?)", (senha_hash_teste("certa"),)
    )
    db_conn.commit()


def test_atualizar_perfil_email_invalido_rejeita(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="E-mail inválido"):
        svc.atualizar_perfil(1, _perfil_dados(email="nao-e-um-email"), db_conn)


def test_atualizar_perfil_nome_curto_rejeita(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="ao menos 2 caracteres"):
        svc.atualizar_perfil(1, _perfil_dados(nome_completo="X"), db_conn)


def test_atualizar_perfil_data_nascimento_invalida_rejeita(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError):
        svc.atualizar_perfil(1, _perfil_dados(data_nascimento="31/02/2000"), db_conn)


def test_atualizar_perfil_telefone_invalido_rejeita(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="Telefone inválido"):
        svc.atualizar_perfil(1, _perfil_dados(telefone="abc"), db_conn)


def test_atualizar_perfil_caminho_feliz_atualiza_todos_campos(db_conn):
    _seed_perfil_usuario(db_conn)
    svc.atualizar_perfil(
        1,
        _perfil_dados(
            nome_completo="Fulano Completo",
            email="novo@test.com",
            data_nascimento="1990-05-15",
            telefone="(11) 91234-5678",
            cep="01310-100",
            logradouro="Av. Paulista",
            numero="1000",
            bairro="Bela Vista",
            cidade="São Paulo",
            estado="SP",
        ),
        db_conn,
        senha_atual="certa",
    )
    row = db_conn.execute("SELECT nome_completo, email, telefone, cidade FROM pessoas WHERE id=1").fetchone()
    assert row["nome_completo"] == "FULANO COMPLETO"
    assert row["email"] == "novo@test.com"
    assert row["telefone"] == "+5511912345678"
    assert row["cidade"] == "SÃO PAULO"


def test_atualizar_perfil_com_telefone_liga_as_mensagens_ja_recebidas(db_conn):
    _seed_perfil_usuario(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-perfil', '+5511912345678', 'text', '{}', '0')"
    )
    db_conn.commit()
    svc.atualizar_perfil(1, _perfil_dados(email="a@test.com", telefone="(11) 91234-5678"), db_conn, senha_atual="certa")
    row = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'w-perfil'").fetchone()
    assert row["pessoa_id"] == 1


# ── atualizar_horarios ────────────────────────────────────────────────────────


def test_horario_invalido_dia_semana_fora_de_range(db_conn):
    _criar_usuario(db_conn)
    with pytest.raises(ValueError, match="dia_semana"):
        svc.atualizar_horarios(
            1,
            [{"dia_semana": 8, "hora_inicio": "08:00", "hora_fim": "17:00", "ativo": True}],
            db_conn,
        )


def test_horario_invalido_inicio_maior_que_fim(db_conn):
    _criar_usuario(db_conn)
    with pytest.raises(ValueError, match="hora_inicio"):
        svc.atualizar_horarios(
            1,
            [{"dia_semana": 2, "hora_inicio": "18:00", "hora_fim": "08:00", "ativo": True}],
            db_conn,
        )


# ── canal real e e-mail do código (achados 1.3 e 1.4) ─────────────────────────


async def test_solicitar_codigo_com_canal_devolve_o_canal_usado(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    uid_email = _seed_usuario(db_conn, telefone=None)
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid_wapp = _seed_usuario(db_conn, email="wapp@t.com", cpf="22222222222")

    _token, canal_email = await svc.solicitar_codigo_com_canal(uid_email, "recuperar_senha", db_conn)
    _token, canal_wapp = await svc.solicitar_codigo_com_canal(uid_wapp, "recuperar_senha", db_conn)

    assert canal_email == "email"
    assert canal_wapp == "whatsapp"


def test_email_do_codigo_tem_link_instrucoes_validade_e_html(monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    usuario = {"email": "fulano@t.com", "nome_completo": "Fulano de Tal"}

    assunto, texto, corpo_html = svc.montar_email_codigo("enviar_nova_senha", usuario, "123456")

    link = "https://clinica.example/identity/recuperar-senha/codigo"
    assert "código de verificação" in assunto
    for corpo in (texto, corpo_html):
        assert "123456" in corpo
        assert link in corpo
        assert "Fulano" in corpo
        assert "criar a sua senha de acesso" in corpo
        assert "10 minutos" in corpo
        assert "Se você não pediu este código" in corpo
    assert f'<a href="{link}">' in corpo_html
    assert "?email=" not in texto + corpo_html


async def test_solicitar_codigo_por_email_envia_versao_html(db_conn, monkeypatch):
    enviados = []

    async def _enviar(self, **kwargs):
        enviados.append(kwargs)
        return {}

    _configurar_email_ativo(db_conn, monkeypatch)
    monkeypatch.setattr(email_brevo.BrevoEmailGateway, "enviar", _enviar)
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    uid = _seed_usuario(db_conn, telefone=None)

    await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)

    assert len(enviados) == 1
    corpo_html = enviados[0].get("corpo_html") or ""
    assert 'href="https://clinica.example/identity/recuperar-senha/codigo"' in corpo_html


async def test_verificar_codigo_pelo_email_sem_token(db_conn):
    uid, _token = await _preparar_codigo(db_conn)

    usuario_id = svc.verificar_codigo_e_redefinir_senha("", "123456", "nova_senha_ok", db_conn, "Fulano@T.com")

    assert usuario_id == uid
    row = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()
    assert bcrypt.checkpw(b"nova_senha_ok", row["senha_hash"].encode())


async def test_verificar_codigo_pelo_email_desconhecido_rejeitado(db_conn):
    await _preparar_codigo(db_conn)
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha("", "123456", "nova_senha_ok", db_conn, "outro@t.com")


async def test_verificar_codigo_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    uid, token = await _preparar_codigo(db_conn)
    hash_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    sql = "UPDATE codigos_verificacao_whatsapp SET tentativas = 5 WHERE token = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_codigo_verificacao_por_token", db_conn, sql, (token,))
    with pytest.raises(ValueError, match="Código inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)
    hash_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    assert hash_depois == hash_antes
    cod = db_conn.execute("SELECT usado_em FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()
    assert cod["usado_em"] is None


def test_atualizar_perfil_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'a@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@test.com', 'hash')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('B', '22222222222', 'b@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (2, 'b@test.com', ?)", (senha_hash_teste("certa"),)
    )
    db_conn.commit()
    sql = "UPDATE usuarios SET email = 'novo@test.com' WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_email", db_conn, sql, ())
    with pytest.raises(ValueError, match="Este e-mail já está em uso por outro usuário"):
        svc.atualizar_perfil(2, _perfil_dados(email="novo@test.com"), db_conn, senha_atual="certa")
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 2").fetchone()["email"] == "b@test.com"


def _contar_na_comparacao(monkeypatch, conn, sql, params):
    vistos = []
    original = svc.bcrypt.checkpw

    def comparar(*args):
        # o que já está gravado no banco no momento em que a senha ou o código é comparado
        vistos.append(conn.execute(sql, params).fetchone()[0])
        return original(*args)

    monkeypatch.setattr(svc.bcrypt, "checkpw", comparar)
    return vistos


def test_autenticar_conta_a_tentativa_antes_de_conferir_a_senha(db_conn, monkeypatch):
    _criar_usuario(db_conn)
    sql = "SELECT COALESCE(MAX(tentativas), 0) FROM tentativas_login WHERE ? = ?"
    vistos = _contar_na_comparacao(monkeypatch, db_conn, sql, (1, 1))
    with pytest.raises(ValueError, match="E-mail ou senha incorretos"):
        svc.autenticar("lock@test.com", "errada", db_conn)
    assert vistos == [1]


# Item 1.16 (refeito no 25.5): o contador é lido e gravado na mesma transação; logins ao mesmo tempo não passam.
def test_autenticar_le_o_contador_dentro_da_transacao(db_conn, monkeypatch):
    _criar_usuario(db_conn)
    original = svc.repo.buscar_tentativas_login
    em_transacao = []

    def leitura(chave, conn):
        em_transacao.append(conn.in_transaction)
        return original(chave, conn)

    monkeypatch.setattr(svc.repo, "buscar_tentativas_login", leitura)
    with pytest.raises(ValueError, match="E-mail ou senha incorretos"):
        svc.autenticar("lock@test.com", "errada", db_conn)
    assert em_transacao == [True]


async def test_verificar_codigo_reserva_a_tentativa_antes_de_comparar(db_conn, monkeypatch):
    _uid, token = await _preparar_codigo(db_conn)
    sql = "SELECT tentativas FROM codigos_verificacao_whatsapp WHERE token = ?"
    vistos = _contar_na_comparacao(monkeypatch, db_conn, sql, (token,))
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "000000", "nova_senha_ok", db_conn)
    assert vistos == [1]


async def test_verificar_codigo_palpite_depois_do_limite_nao_e_comparado(db_conn, monkeypatch):
    _uid, token = await _preparar_codigo(db_conn)
    sql = "UPDATE codigos_verificacao_whatsapp SET tentativas = 5 WHERE token = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_codigo_verificacao_por_token", db_conn, sql, (token,))
    with pytest.raises(ValueError, match="Código inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "000000", "nova_senha_ok", db_conn)
    row = db_conn.execute("SELECT tentativas FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()
    assert row["tentativas"] == 5


async def test_verificar_codigo_consome_e_troca_a_senha_na_mesma_transacao(db_conn, monkeypatch):
    _uid, token = await _preparar_codigo(db_conn)

    def falha(*args, **kwargs):
        raise RuntimeError("falha simulada ao gravar a senha")

    monkeypatch.setattr(svc.repo, "atualizar_senha", falha)
    with pytest.raises(RuntimeError, match="falha simulada"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)
    cod = db_conn.execute("SELECT usado_em FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()
    assert cod["usado_em"] is None


async def test_verificar_codigo_de_usuario_desativado_rejeitado(db_conn):
    uid, token = await _preparar_codigo(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (uid,))
    db_conn.commit()
    hash_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    with pytest.raises(ValueError, match="Código inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn)
    hash_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,)).fetchone()["senha_hash"]
    assert hash_depois == hash_antes


async def test_recuperar_senha_usuario_inativo_nao_recebe_codigo(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid = _seed_usuario(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (uid,))
    db_conn.commit()
    assert await svc.recuperar_senha("fulano@t.com", db_conn) == (False, "")
    assert db_conn.execute("SELECT COUNT(*) FROM codigos_verificacao_whatsapp").fetchone()[0] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


async def test_solicitar_codigo_confere_usuario_ativo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_template_codigo(db_conn, "recuperar_senha")
    uid = _seed_usuario(db_conn)
    sql = "UPDATE usuarios SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_com_papel_por_id", db_conn, sql, (uid,))
    with pytest.raises(ValueError, match="inativo"):
        await svc.solicitar_codigo_com_canal(uid, "recuperar_senha", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM codigos_verificacao_whatsapp").fetchone()[0] == 0


def test_alterar_senha_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'c@c.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', ?)", (senha_hash_teste("antiga"),)
    )
    db_conn.commit()
    outra = senha_hash_teste("trocada_por_outro_pedido")
    sql = "UPDATE usuarios SET senha_hash = ? WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_id", db_conn, sql, (outra,))
    with pytest.raises(ValueError, match="Senha atual incorreta"):
        svc.alterar_senha(1, "antiga", "nova_senha123", db_conn)
    assert db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = 1").fetchone()["senha_hash"] == outra


def test_atualizar_perfil_usa_a_pessoa_relida_dentro_da_transacao(db_conn, monkeypatch):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'a@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@test.com', 'hash')")
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('B', '22222222222', 'b@test.com')")
    db_conn.commit()
    # a mesclagem feita por outro pedido liga o usuário ao cadastro que fica
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_perfil_usuario", db_conn, "UPDATE usuarios SET pessoa_id = 2 WHERE id = 1", ()
    )
    svc.atualizar_perfil(1, _perfil_dados(email="a@test.com"), db_conn)
    nomes = [r["nome_completo"] for r in db_conn.execute("SELECT nome_completo FROM pessoas ORDER BY id")]
    assert nomes == ["A", "FULANO DE TAL"]


# ── item 1.21: o e-mail do código sai sem a transação de escrita aberta ─────


async def test_solicitar_codigo_envia_o_email_sem_transacao_aberta(db_conn, monkeypatch):
    _configurar_email_ativo(db_conn, monkeypatch)
    uid = _seed_usuario(db_conn, telefone=None)
    transacao_aberta = []

    async def _envio(finalidade, usuario, codigo, conn):
        transacao_aberta.append(conn.in_transaction)
        return True

    monkeypatch.setattr(svc, "enviar_codigo_via_email", _envio)

    token, canal = await svc.solicitar_codigo_com_canal(uid, "recuperar_senha", db_conn)

    assert (canal, transacao_aberta) == ("email", [False])
    assert (
        db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()[
            "n"
        ]
        == 1
    )


async def test_solicitar_codigo_sem_canal_de_email_apaga_o_codigo_ja_gravado(db_conn, monkeypatch):
    uid = _seed_usuario(db_conn, telefone=None)

    async def _sem_credencial(finalidade, usuario, codigo, conn):
        return False

    monkeypatch.setattr(svc, "enviar_codigo_via_email", _sem_credencial)

    with pytest.raises(ValueError, match="[Nn]enhum canal"):
        await svc.solicitar_codigo_com_canal(uid, "recuperar_senha", db_conn)
    assert db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0
    assert not db_conn.in_transaction


# Item 1.105 do painel Achados de Uso: o perfil mostra o e-mail de login; sem troca dele, o do cadastro fica.
def test_atualizar_perfil_sem_trocar_o_login_mantem_o_email_do_cadastro(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'casa@test.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'login@test.com', 'hash')")
    db_conn.commit()

    svc.atualizar_perfil(1, _perfil_dados(email="login@test.com", nome_completo="A Atualizado"), db_conn)

    assert db_conn.execute("SELECT email FROM pessoas WHERE id = 1").fetchone()["email"] == "casa@test.com"
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"] == "login@test.com"


def test_atualizar_perfil_trocando_o_login_grava_os_dois(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('A', '11111111111', 'casa@test.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'login@test.com', ?)",
        (senha_hash_teste("certa"),),
    )
    db_conn.commit()

    svc.atualizar_perfil(1, _perfil_dados(email="novo@test.com"), db_conn, senha_atual="certa")

    assert db_conn.execute("SELECT email FROM pessoas WHERE id = 1").fetchone()["email"] == "novo@test.com"
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"] == "novo@test.com"


# Item 1.117 do painel Achados de Uso: a duração do horário segue o limite da tela (10 a 240 minutos).


def test_horario_duracao_acima_de_240_recusada_pelo_servico(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 300}
    with pytest.raises((ValueError, db_conn.IntegrityError)) as exc:
        svc.atualizar_horarios(1, [{**horario, "ativo": True}], db_conn)
    assert exc.type is ValueError
    assert "entre 10 e 240" in str(exc.value)


def test_horario_duracao_abaixo_de_10_recusada_pelo_servico(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 5}
    with pytest.raises(ValueError, match="entre 10 e 240"):
        svc.atualizar_horarios(1, [{**horario, "ativo": True}], db_conn)


def test_horario_duracao_nos_limites_10_e_240_aceita(db_conn):
    _criar_usuario(db_conn)
    horarios = [
        {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 10, "ativo": True},
        {"dia_semana": 3, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 240, "ativo": True},
    ]
    svc.atualizar_horarios(1, horarios, db_conn)
    gravadas = db_conn.execute(
        "SELECT duracao_padrao_minutos FROM usuario_horarios WHERE usuario_id = 1 ORDER BY dia_semana"
    ).fetchall()
    assert [r[0] for r in gravadas] == [10, 240]


# Item 1.119 do painel Achados de Uso: o dia desmarcado também é gravado e segue os mesmos limites.


def test_horario_dia_desmarcado_com_inicio_depois_do_fim_recusado_pelo_servico(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "18:00", "hora_fim": "08:00", "duracao_padrao_minutos": 30}
    with pytest.raises((ValueError, db_conn.IntegrityError)) as exc:
        svc.atualizar_horarios(1, [{**horario, "ativo": False}], db_conn)
    assert exc.type is ValueError
    assert "hora_inicio" in str(exc.value)


def test_horario_dia_desmarcado_com_duracao_acima_de_240_recusado_pelo_servico(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 300}
    with pytest.raises((ValueError, db_conn.IntegrityError)) as exc:
        svc.atualizar_horarios(1, [{**horario, "ativo": False}], db_conn)
    assert exc.type is ValueError
    assert "entre 10 e 240" in str(exc.value)


def test_horario_dia_desmarcado_com_duracao_abaixo_de_10_recusado_pelo_servico(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 5}
    with pytest.raises(ValueError, match="entre 10 e 240"):
        svc.atualizar_horarios(1, [{**horario, "ativo": False}], db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuario_horarios WHERE usuario_id = 1").fetchone()[0] == 0


def test_horario_dia_desmarcado_valido_e_gravado_como_desmarcado(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "18:00", "duracao_padrao_minutos": 30}
    svc.atualizar_horarios(1, [{**horario, "ativo": False}], db_conn)
    gravado = db_conn.execute(
        "SELECT hora_inicio, hora_fim, duracao_padrao_minutos, ativo FROM usuario_horarios WHERE usuario_id = 1"
    ).fetchone()
    assert tuple(gravado) == ("08:00", "18:00", 30, 0)


# Item 1.120 do painel Achados de Uso: o serviço confere o formato HH:MM que a migration 026 promete.


def test_horario_hora_sem_zero_a_esquerda_recusada_pelo_formato(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "8:00", "hora_fim": "18:00", "duracao_padrao_minutos": 30}
    with pytest.raises(ValueError, match="formato HH:MM"):
        svc.atualizar_horarios(1, [{**horario, "ativo": True}], db_conn)


def test_horario_hora_com_segundos_recusada_pelo_formato(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00:00", "hora_fim": "18:00:00", "duracao_padrao_minutos": 30}
    with pytest.raises(ValueError, match="formato HH:MM"):
        svc.atualizar_horarios(1, [{**horario, "ativo": True}], db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuario_horarios WHERE usuario_id = 1").fetchone()[0] == 0


def test_horario_hora_fora_do_dia_recusada_pelo_formato(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "25:00", "duracao_padrao_minutos": 30}
    with pytest.raises(ValueError, match="formato HH:MM"):
        svc.atualizar_horarios(1, [{**horario, "ativo": False}], db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM usuario_horarios WHERE usuario_id = 1").fetchone()[0] == 0


def test_horario_limites_do_dia_no_formato_aceitos(db_conn):
    _criar_usuario(db_conn)
    horario = {"dia_semana": 2, "hora_inicio": "00:00", "hora_fim": "23:59", "duracao_padrao_minutos": 30}
    svc.atualizar_horarios(1, [{**horario, "ativo": True}], db_conn)
    gravado = db_conn.execute("SELECT hora_inicio, hora_fim FROM usuario_horarios WHERE usuario_id = 1").fetchone()
    assert tuple(gravado) == ("00:00", "23:59")


# ── item 1.37: o código de verificação só é pedido fora de transação ─────────


async def test_solicitar_codigo_com_transacao_aberta_recusa_sem_gravar(db_conn, monkeypatch):
    uid = _seed_usuario(db_conn, telefone=None)

    async def _envio(finalidade, usuario, codigo, conn):
        return True

    monkeypatch.setattr(svc, "enviar_codigo_via_email", _envio)
    db_conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(RuntimeError, match="fora de transação"):
        await svc.solicitar_codigo_com_canal(uid, "recuperar_senha", db_conn)

    db_conn.rollback()
    assert db_conn.execute("SELECT COUNT(*) AS n FROM codigos_verificacao_whatsapp").fetchone()["n"] == 0


# Item 19.96: Sair e Encerrar somam 1 na versão da sessão.
def test_encerrar_sessoes_soma_um_na_versao(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '00000000000', 'e@e.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'e@e.com', 'x')")
    db_conn.commit()

    svc.encerrar_sessoes(1, db_conn)
    assert db_conn.execute("SELECT sessao_versao FROM usuarios WHERE id = 1").fetchone()["sessao_versao"] == 1


# ── Item 25.5: pedidos de código sem sessão ────────────────────────────────────


def _contar(conn, tabela):
    return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


async def test_novo_codigo_invalida_o_anterior(db_conn):
    _uid, token_antigo = await _preparar_codigo(db_conn)
    await svc.solicitar_codigo_redefinicao_senha(_uid, "recuperar_senha", db_conn)

    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token_antigo, "123456", "nova_senha_ok", db_conn)


# Item 25.5: no Windows o relógio anda em passos de 15,6 ms; com o relógio parado o código antigo também vence.
async def test_novo_codigo_invalida_o_anterior_com_o_relogio_parado(db_conn, monkeypatch):
    agora = datetime.now(UTC)

    class _RelogioParado(datetime):
        @classmethod
        def now(cls, tz=None):
            return agora

    monkeypatch.setattr(svc, "datetime", _RelogioParado)
    _uid, token_antigo = await _preparar_codigo(db_conn)
    await svc.solicitar_codigo_redefinicao_senha(_uid, "recuperar_senha", db_conn)

    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token_antigo, "123456", "nova_senha_ok", db_conn)


async def test_recuperar_senha_acima_do_limite_por_hora_nao_cria_codigo_nem_mensagem(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    _seed_usuario(db_conn)

    respostas = [await svc.recuperar_senha("fulano@t.com", db_conn) for _ in range(4)]

    assert [enviado for enviado, _token in respostas] == [True, True, True, False]
    assert _contar(db_conn, "codigos_verificacao_whatsapp") == 3
    assert _contar(db_conn, "mensagem_fila") == 3


async def test_limite_por_hora_nao_conta_pedido_de_mais_de_uma_hora(db_conn):
    _seed_template_codigo(db_conn, "recuperar_senha")
    _seed_usuario(db_conn)
    for _ in range(3):
        await svc.recuperar_senha("fulano@t.com", db_conn)
    db_conn.execute("UPDATE codigos_verificacao_whatsapp SET criado_em = datetime('now', '-61 minutes')")
    db_conn.commit()

    enviado, _token = await svc.recuperar_senha("fulano@t.com", db_conn)

    assert enviado is True


async def test_codigo_pedido_pelo_administrador_nao_tem_limite_por_hora(db_conn):
    _seed_template_codigo(db_conn, "enviar_nova_senha")
    uid = _seed_usuario(db_conn)

    for _ in range(4):
        await svc.solicitar_codigo_com_canal(uid, "enviar_nova_senha", db_conn)

    assert _contar(db_conn, "codigos_verificacao_whatsapp") == 4


async def test_codigos_de_mais_de_um_dia_sao_apagados_no_pedido_seguinte(db_conn):
    uid, token_antigo = await _preparar_codigo(db_conn)
    db_conn.execute("UPDATE codigos_verificacao_whatsapp SET criado_em = datetime('now', '-25 hours')")
    db_conn.commit()

    await svc.solicitar_codigo_redefinicao_senha(uid, "recuperar_senha", db_conn)

    restantes = db_conn.execute("SELECT token FROM codigos_verificacao_whatsapp").fetchall()
    assert token_antigo not in [r["token"] for r in restantes]
    assert len(restantes) == 1


async def test_codigo_errado_e_token_inexistente_tem_a_mesma_mensagem(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    with pytest.raises(ValueError) as errado:
        svc.verificar_codigo_e_redefinir_senha(token, "000000", "nova_senha_ok", db_conn)
    with pytest.raises(ValueError) as inexistente:
        svc.verificar_codigo_e_redefinir_senha("token-que-nao-existe", "000000", "nova_senha_ok", db_conn)

    assert str(errado.value) == str(inexistente.value)


def test_senha_curta_e_recusada_antes_de_procurar_o_codigo(db_conn):
    with pytest.raises(ValueError, match="8 caracteres"):
        svc.verificar_codigo_e_redefinir_senha("token-que-nao-existe", "123456", "curta", db_conn)


# ── Item 25.5: login contado por e-mail e endereço de origem ──────────────────


def _falhar(db_conn, email, origem, vezes=5):
    for _ in range(vezes):
        with pytest.raises(ValueError):
            svc.autenticar(email, "errada", db_conn, origem=origem)


def test_login_bloqueado_num_endereco_entra_por_outro(db_conn):
    _criar_usuario(db_conn)
    _falhar(db_conn, "lock@test.com", "203.0.113.9")

    with pytest.raises(ValueError, match="Muitas tentativas"):
        svc.autenticar("lock@test.com", "certa", db_conn, origem="203.0.113.9")
    assert svc.autenticar("lock@test.com", "certa", db_conn, origem="198.51.100.7")["email"] == "lock@test.com"


def test_email_sem_conta_bloqueia_do_mesmo_jeito(db_conn):
    _falhar(db_conn, "ninguem@test.com", "203.0.113.9")

    with pytest.raises(ValueError, match="Muitas tentativas"):
        svc.autenticar("ninguem@test.com", "errada", db_conn, origem="203.0.113.9")


def test_login_certo_zera_as_tentativas_do_endereco(db_conn):
    _criar_usuario(db_conn)
    _falhar(db_conn, "lock@test.com", "203.0.113.9", vezes=4)
    svc.autenticar("lock@test.com", "certa", db_conn, origem="203.0.113.9")
    _falhar(db_conn, "lock@test.com", "203.0.113.9", vezes=4)

    assert svc.autenticar("lock@test.com", "certa", db_conn, origem="203.0.113.9")["email"] == "lock@test.com"


def test_mensagem_de_falha_e_a_mesma_para_sem_conta_inativo_e_senha_errada(db_conn):
    _criar_usuario(db_conn)
    pessoa = db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('I', '00000000002')").lastrowid
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (?, 'inativo@test.com', ?, 0)",
        (pessoa, senha_hash_teste("certa")),
    )
    db_conn.commit()
    mensagens = []
    for email, senha in (("ninguem@test.com", "certa"), ("inativo@test.com", "certa"), ("lock@test.com", "errada")):
        with pytest.raises(ValueError) as erro:
            svc.autenticar(email, senha, db_conn)
        mensagens.append(str(erro.value))

    assert mensagens == ["E-mail ou senha incorretos."] * 3


def test_bloqueio_antigo_da_conta_nao_vale_mais(db_conn):
    _criar_usuario(db_conn)
    futuro = (datetime.now(UTC) + timedelta(minutes=15)).isoformat()
    db_conn.execute("UPDATE usuarios SET bloqueado_ate = ? WHERE email = 'lock@test.com'", (futuro,))
    db_conn.commit()

    assert svc.autenticar("lock@test.com", "certa", db_conn)["email"] == "lock@test.com"


def test_tentativas_nao_guardam_email_nem_endereco_em_claro(db_conn):
    with pytest.raises(ValueError):
        svc.autenticar("ninguem@test.com", "errada", db_conn)
    chaves = [r["chave"] for r in db_conn.execute("SELECT chave FROM tentativas_login")]

    assert len(chaves) == 1
    assert "ninguem" not in chaves[0]
    assert len(chaves[0]) == 64


# Item 25.6 (F2-05): sem a troca obrigatória, a senha só muda com a senha atual; o e-mail de login também.


def test_redefinir_senha_sem_troca_obrigatoria_e_recusada(db_conn):
    _criar_usuario(db_conn)
    antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = 1").fetchone()["senha_hash"]
    with pytest.raises(ValueError, match="troca obrigatória de senha já foi feita"):
        svc.redefinir_senha(1, "nova_senha_ok", db_conn)
    assert db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = 1").fetchone()["senha_hash"] == antes


def test_atualizar_perfil_troca_de_email_sem_a_senha_atual_e_recusada(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="novo@test.com"), db_conn)
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"] == "a@test.com"


def test_atualizar_perfil_troca_de_email_com_a_senha_errada_e_recusada(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="novo@test.com"), db_conn, senha_atual="errada")
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"] == "a@test.com"


def test_atualizar_perfil_confere_o_email_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_perfil_usuario(db_conn)
    sql = "UPDATE usuarios SET email = 'outro@test.com' WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_email", db_conn, sql, ())
    with pytest.raises(ValueError, match="informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="a@test.com"), db_conn)
    assert db_conn.execute("SELECT email FROM usuarios WHERE id = 1").fetchone()["email"] == "outro@test.com"


# Item 25.21: o telefone do perfil também recebe o código de recuperação (por WhatsApp).
def _telefone_da_pessoa(db_conn):
    return db_conn.execute("SELECT telefone FROM pessoas WHERE id = 1").fetchone()["telefone"]


def test_atualizar_perfil_troca_de_telefone_sem_a_senha_atual_e_recusada(db_conn):
    _seed_perfil_usuario(db_conn)
    with pytest.raises(ValueError, match="Para trocar o telefone, informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="a@test.com", telefone="(11) 91234-5678"), db_conn)
    assert _telefone_da_pessoa(db_conn) is None


def test_atualizar_perfil_apagar_o_telefone_sem_a_senha_atual_e_recusado(db_conn):
    _seed_perfil_usuario(db_conn)
    db_conn.execute("UPDATE pessoas SET telefone = '+5511912345678' WHERE id = 1")
    db_conn.commit()
    with pytest.raises(ValueError, match="Para trocar o telefone, informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="a@test.com"), db_conn, senha_atual="errada")
    assert _telefone_da_pessoa(db_conn) == "+5511912345678"


def test_atualizar_perfil_troca_de_telefone_com_a_senha_atual_grava(db_conn):
    _seed_perfil_usuario(db_conn)
    svc.atualizar_perfil(1, _perfil_dados(email="a@test.com", telefone="(11) 91234-5678"), db_conn, senha_atual="certa")
    assert _telefone_da_pessoa(db_conn) == "+5511912345678"


def test_atualizar_perfil_com_o_mesmo_telefone_gravado_fora_do_padrao_nao_pede_a_senha(db_conn):
    _seed_perfil_usuario(db_conn)
    db_conn.execute("UPDATE pessoas SET telefone = '(11) 91234-5678' WHERE id = 1")
    db_conn.commit()
    svc.atualizar_perfil(1, _perfil_dados(email="a@test.com", telefone="11912345678", cidade="Recife"), db_conn)
    assert db_conn.execute("SELECT cidade FROM pessoas WHERE id = 1").fetchone()["cidade"] == "RECIFE"


def test_atualizar_perfil_confere_o_telefone_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_perfil_usuario(db_conn)
    sql = "UPDATE pessoas SET telefone = '+5511900001111' WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_usuario_por_email", db_conn, sql, ())
    with pytest.raises(ValueError, match="Para trocar o telefone, informe a senha atual"):
        svc.atualizar_perfil(1, _perfil_dados(email="a@test.com"), db_conn)
    assert _telefone_da_pessoa(db_conn) == "+5511900001111"


# ── Item 25.20: o tempo de resposta não diz se o e-mail tem conta ─────────────


@pytest.mark.parametrize("caso", ["sem_conta", "inativo", "com_conta"])
async def test_recuperar_senha_faz_o_mesmo_bcrypt_fora_do_laco(db_conn, monkeypatch, caso):
    _seed_template_codigo(db_conn, "recuperar_senha")
    if caso != "sem_conta":
        uid = _seed_usuario(db_conn)
        db_conn.execute("UPDATE usuarios SET ativo = ? WHERE id = ?", (int(caso == "com_conta"), uid))
        db_conn.commit()
    feitos = []

    def _hashpw(senha, salt):
        feitos.append((salt[:7], threading.get_ident() != laco))
        return b"$2b$04$hash"

    laco = threading.get_ident()
    monkeypatch.setattr(svc.bcrypt, "hashpw", _hashpw)
    enviado, _token = await svc.recuperar_senha("fulano@t.com", db_conn)

    assert enviado is (caso == "com_conta")
    assert feitos == [(b"$2b$12$", True)]


@pytest.mark.parametrize("caso", ["token_inexistente", "email_sem_conta", "vencido", "usado", "sem_tentativas"])
async def test_confirmacao_sem_codigo_pendente_faz_o_mesmo_bcrypt(db_conn, monkeypatch, caso):
    _uid, token = await _preparar_codigo(db_conn)
    mudanca = {
        "vencido": "expira_em = '2000-01-01T00:00:00+00:00'",
        "usado": "usado_em = CURRENT_TIMESTAMP",
        "sem_tentativas": "tentativas = 5",
    }.get(caso)
    if mudanca:
        db_conn.execute(f"UPDATE codigos_verificacao_whatsapp SET {mudanca}")
        db_conn.commit()
    if caso == "token_inexistente":
        token = "token-que-nao-existe"
    if caso == "email_sem_conta":
        token = ""
    custos = []

    def _checkpw(senha, senha_hash):
        custos.append(senha_hash[:7])
        return False

    monkeypatch.setattr(svc.bcrypt, "checkpw", _checkpw)
    with pytest.raises(ValueError, match="inválido ou expirado"):
        svc.verificar_codigo_e_redefinir_senha(token, "123456", "nova_senha_ok", db_conn, "naoexiste@t.com")

    assert custos == [b"$2b$12$"]


# O bcrypt 5 recusa texto acima de 72 bytes; sem o corte, a mensagem dele só apareceria com código pendente.
async def test_codigo_muito_longo_tem_a_mesma_mensagem_com_e_sem_codigo_pendente(db_conn):
    _uid, token = await _preparar_codigo(db_conn)
    for um in (token, "token-que-nao-existe"):
        with pytest.raises(ValueError, match="inválido ou expirado"):
            svc.verificar_codigo_e_redefinir_senha(um, "1" * 80, "nova_senha_ok", db_conn)
