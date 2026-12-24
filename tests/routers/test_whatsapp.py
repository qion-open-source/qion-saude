import hashlib
import hmac

import pytest


def _assinatura(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _seed_wapp_config(conn, usuario_id: int = 1, verify_token: str = "", webhook_secret: str = "") -> None:
    conn.execute(
        """
        INSERT INTO usuario_whatsapp_config
            (usuario_id, wapp_phone_id, wapp_verify_token, wapp_webhook_secret)
        VALUES (?, '123456', ?, ?)
        """,
        (usuario_id, verify_token or None, webhook_secret or None),
    )
    conn.commit()


def test_webhook_get_token_correto(client_autenticado, db_conn_com_dados):
    _seed_wapp_config(db_conn_com_dados, verify_token="meu_token")
    resp = client_autenticado.get(
        "/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "meu_token", "hub.challenge": "xyz"},
    )
    assert resp.status_code == 200
    assert resp.text == "xyz"


def test_webhook_get_token_errado(client_autenticado, db_conn_com_dados):
    _seed_wapp_config(db_conn_com_dados, verify_token="meu_token")
    resp = client_autenticado.get(
        "/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "xyz"},
    )
    assert resp.status_code == 403


def test_webhook_post_assinatura_invalida(client_autenticado, db_conn_com_dados):
    _seed_wapp_config(db_conn_com_dados, webhook_secret="segredo")
    body = b'{"object":"whatsapp_business_account"}'
    resp = client_autenticado.post(
        "/whatsapp/webhook",
        content=body,
        headers={"X-Hub-Signature-256": "sha256=invalida"},
    )
    assert resp.status_code == 401


def test_listar_fila_pessoa_id_vazio_200_sem_filtro(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/whatsapp/fila?pessoa_id=")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_listar_fila_pessoa_id_valido_filtra(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/whatsapp/fila",
        json={"pessoa_id": 1, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
    )
    resp = client_autenticado.get("/whatsapp/fila?pessoa_id=1")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    assert all(m["pessoa_id"] == 1 for m in data)


def test_enfileirar_mensagem(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/whatsapp/fila",
        json={
            "pessoa_id": 1,
            "corpo": "Olá",
            "tipo": "texto",
            "numero_destino": "+5511999999999",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "id" in data


def test_cancelar_mensagem_pendente(client_autenticado, db_conn_com_dados):
    r = client_autenticado.post(
        "/whatsapp/fila",
        json={"pessoa_id": 1, "corpo": "Msg", "tipo": "texto", "numero_destino": "+5511999999999"},
    )
    msg_id = r.json()["id"]
    resp = client_autenticado.post(f"/whatsapp/fila/{msg_id}/cancelar")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_cancelar_mensagem_nao_pendente(client_autenticado, db_conn_com_dados):
    r = client_autenticado.post(
        "/whatsapp/fila",
        json={"pessoa_id": 1, "corpo": "Msg", "tipo": "texto", "numero_destino": "+5511999999999"},
    )
    msg_id = r.json()["id"]
    client_autenticado.post(f"/whatsapp/fila/{msg_id}/cancelar")
    resp = client_autenticado.post(f"/whatsapp/fila/{msg_id}/cancelar")
    assert resp.status_code == 409


def test_registrar_optin(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/whatsapp/optin/1",
        json={"numero": "+5511999999999", "origem": "manual"},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_status_endpoint(client_autenticado):
    resp = client_autenticado.get("/whatsapp/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "fila" in data
    assert "tunnel_url" not in data


def test_config_endpoint(client_autenticado):
    resp = client_autenticado.get("/whatsapp/config")
    assert resp.status_code == 200
    data = resp.json()
    assert "wapp_phone_id" in data
    assert "tunnel_enabled" not in data
    assert "tunnel_url" not in data


def test_whatsapp_index_sem_card_de_tunel(client_autenticado):
    resp = client_autenticado.get("/whatsapp/")
    assert resp.status_code == 200
    assert "Tunnel (webhook)" not in resp.text


# ── TC-001: endpoints de gestão exigem autenticação ──────────────────────────


@pytest.fixture
def client_anonimo_wapp(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    from fastapi.testclient import TestClient

    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def _e_redirect_auth(resp) -> bool:
    if resp.status_code not in (302, 307):
        return False
    return "/identity/" in resp.headers.get("location", "")


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/whatsapp/status", None),
        ("GET", "/whatsapp/fila", None),
        ("POST", "/whatsapp/fila", {"pessoa_id": 1, "corpo": "x", "tipo": "texto"}),
        ("POST", "/whatsapp/fila/999/cancelar", None),
        ("GET", "/whatsapp/optin/1", None),
        ("POST", "/whatsapp/optin/1", {"numero": "+5511999999999"}),
        ("POST", "/whatsapp/optout/1", {"numero": "+5511999999999"}),
        ("POST", "/whatsapp/templates/sincronizar", None),
        ("GET", "/whatsapp/config", None),
    ],
)
def test_endpoint_gestao_anonimo_redireciona(client_anonimo_wapp, method, path, body):
    if method == "GET":
        resp = client_anonimo_wapp.get(path)
    else:
        resp = client_anonimo_wapp.post(path, json=body)
    assert _e_redirect_auth(resp), (
        f"{method} {path} sem auth deveria redirecionar para /identity/, "
        f"recebeu {resp.status_code} → {resp.headers.get('location', '(sem location)')}"
    )


def test_webhook_get_publico_sem_autenticacao(client_anonimo_wapp, db_conn):
    """GET /webhook é público — Meta precisa acessá-lo sem cookie."""
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'a@a.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'a@a.com', 'x', 'administrador')"
    )
    _seed_wapp_config(db_conn, verify_token="tok")
    resp = client_anonimo_wapp.get(
        "/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "tok", "hub.challenge": "abc"},
    )
    assert resp.status_code == 200


def test_webhook_post_publico_sem_autenticacao(client_anonimo_wapp, monkeypatch):
    """POST /webhook é público — Meta precisa acessá-lo sem cookie."""
    monkeypatch.setattr("app.settings.settings.wapp_webhook_secret", "segredo")
    body = b'{"object":"whatsapp_business_account","entry":[]}'
    import hashlib
    import hmac as _hmac

    sig = "sha256=" + _hmac.new(b"segredo", body, hashlib.sha256).hexdigest()
    resp = client_anonimo_wapp.post(
        "/whatsapp/webhook",
        content=body,
        headers={"X-Hub-Signature-256": sig},
    )
    assert resp.status_code == 200


# ── item 1.27: o registro do cancelamento vai na mesma transação ────────────


def _criar_mensagem(client_autenticado):
    r = client_autenticado.post(
        "/whatsapp/fila",
        json={"pessoa_id": 1, "corpo": "Msg", "tipo": "texto", "numero_destino": "+5511999999999"},
    )
    return r.json()["id"]


def test_cancelar_mensagem_grava_um_registro_no_log_do_whatsapp(client_autenticado, db_conn_com_dados):
    msg_id = _criar_mensagem(client_autenticado)

    resp = client_autenticado.post(f"/whatsapp/fila/{msg_id}/cancelar")

    assert resp.status_code == 200
    registros = db_conn_com_dados.execute(
        "SELECT detalhe FROM wapp_audit_log WHERE acao = 'mensagem_cancelada' AND mensagem_fila_id = ?", (msg_id,)
    ).fetchall()
    assert [r["detalhe"] for r in registros] == ['{"motivo": "cancelado_manualmente"}']


def test_cancelar_mensagem_com_falha_no_log_nao_cancela(client_autenticado, db_conn_com_dados, monkeypatch):
    msg_id = _criar_mensagem(client_autenticado)

    def _falha(*args, **kwargs):
        raise RuntimeError("log fora do ar")

    monkeypatch.setattr("app.whatsapp.audit_log.registrar_na_transacao", _falha)

    resp = client_autenticado.post(f"/whatsapp/fila/{msg_id}/cancelar")

    assert resp.status_code == 500
    status = db_conn_com_dados.execute("SELECT status FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()
    assert status["status"] == "pendente"
    assert not db_conn_com_dados.in_transaction


# ── item 19.124: falha no processamento pede nova entrega à Meta ────────────


def test_webhook_post_falha_no_processamento_responde_500(client_anonimo_wapp, monkeypatch):
    async def _incompleto(body, signature, conn):
        return {"ok": False, "erro": "processamento_incompleto"}

    monkeypatch.setattr("app.whatsapp.webhook_handler.handle_post_webhook", _incompleto)
    resp = client_anonimo_wapp.post("/whatsapp/webhook", content=b"{}", headers={"X-Hub-Signature-256": "x"})

    assert resp.status_code == 500
    assert resp.json()["detail"] == "processamento_incompleto"
