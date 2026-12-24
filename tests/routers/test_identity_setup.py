import hashlib

import bcrypt
import pytest

from app.settings import settings

_CODIGO = "ABCD-EFGH-JKMN-P234"
_HASH = hashlib.sha256(b"ABCDEFGHJKMNP234").hexdigest()


@pytest.fixture(autouse=True)
def _bcrypt_barato(monkeypatch):
    gensalt_real = bcrypt.gensalt
    monkeypatch.setattr(bcrypt, "gensalt", lambda *_a, **_k: gensalt_real(rounds=4))


def _configurar_hash(monkeypatch, valor):
    monkeypatch.setattr(settings, "primeiro_acesso_hash", valor, raising=False)


def _form(codigo=_CODIGO, cpf="52998224725", email="admin@teste.com"):
    dados = {
        "cpf": cpf,
        "nome_completo": "Admin Teste",
        "email": email,
        "telefone": "11999999999",
        "senha": "senha1234",
        "senha_confirm": "senha1234",
    }
    if codigo is not None:
        dados["codigo_primeiro_acesso"] = codigo
    return dados


def _ativos(conn):
    return conn.execute("SELECT COUNT(*) FROM usuarios WHERE ativo = 1").fetchone()[0]


def test_get_setup_sem_hash_configurado_responde_403_sem_formulario(client, monkeypatch):
    _configurar_hash(monkeypatch, "")

    resp = client.get("/identity/setup")

    assert resp.status_code == 403
    assert 'name="codigo_primeiro_acesso"' not in resp.text
    assert "código de primeiro acesso configurado" in resp.text


def test_get_setup_com_hash_mostra_o_campo_do_codigo(client, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)

    resp = client.get("/identity/setup")

    assert resp.status_code == 200
    assert 'name="codigo_primeiro_acesso"' in resp.text


def test_post_setup_sem_hash_configurado_responde_403_e_nao_cadastra(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, "")

    resp = client.post("/identity/setup", data=_form(), follow_redirects=False)

    assert resp.status_code == 403
    assert _ativos(db_conn) == 0


def test_post_setup_com_codigo_errado_responde_422_e_nao_cadastra(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)

    resp = client.post("/identity/setup", data=_form("ZZZZ-ZZZZ-ZZZZ-ZZZZ"), follow_redirects=False)

    assert resp.status_code == 422
    assert "Código de primeiro acesso inválido" in resp.text
    assert _ativos(db_conn) == 0


def test_post_setup_sem_o_campo_do_codigo_responde_422_e_nao_cadastra(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)

    resp = client.post("/identity/setup", data=_form(None), follow_redirects=False)

    assert resp.status_code == 422
    assert _ativos(db_conn) == 0


def test_post_setup_com_codigo_certo_cria_administrador_e_entra(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)

    resp = client.post("/identity/setup", data=_form(" abcd-efgh-jkmn-p234 "), follow_redirects=False)

    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento"
    assert _ativos(db_conn) == 1


def test_post_setup_nao_reaproveita_o_codigo_quando_todos_ficam_inativos(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)
    assert client.post("/identity/setup", data=_form(), follow_redirects=False).status_code == 303
    db_conn.execute("UPDATE usuarios SET ativo = 0")
    db_conn.commit()

    resp = client.post(
        "/identity/setup", data=_form(cpf="11144477735", email="outro@teste.com"), follow_redirects=False
    )

    assert resp.status_code == 422
    assert _ativos(db_conn) == 0


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi digitado; senha e código não voltam.
def test_post_setup_com_erro_devolve_o_enviado(client, db_conn, monkeypatch):
    _configurar_hash(monkeypatch, _HASH)

    resp = client.post("/identity/setup", data={**_form(), "senha_confirm": "outra999999"}, follow_redirects=False)

    assert resp.status_code == 422
    for digitado in ('value="Admin Teste"', 'value="52998224725"', 'value="admin@teste.com"', 'value="11999999999"'):
        assert digitado in resp.text
    assert "senha1234" not in resp.text
    assert _CODIGO not in resp.text
    assert _ativos(db_conn) == 0
