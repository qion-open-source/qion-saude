import hashlib
import importlib.util
from pathlib import Path

import bcrypt
import pytest

from app.services import identity as svc

_CODIGO = "ABCD-EFGH-JKMN-P234"
_HASH = hashlib.sha256(b"ABCDEFGHJKMNP234").hexdigest()
_DEPLOY = Path(__file__).parent.parent.parent / "deploy" / "codigo_primeiro_acesso.py"


@pytest.fixture(autouse=True)
def _bcrypt_barato(monkeypatch):
    gensalt_real = bcrypt.gensalt
    monkeypatch.setattr(bcrypt, "gensalt", lambda *_a, **_k: gensalt_real(rounds=4))


def _registrar(
    conn, codigo=_CODIGO, hash_configurado=_HASH, cpf="52998224725", email="admin@teste.com", telefone="11999999999"
):
    return svc.registrar_primeiro_usuario(
        cpf=cpf,
        nome_completo="Admin Teste",
        email=email,
        telefone=telefone,
        senha="senha1234",
        codigo_primeiro_acesso=codigo,
        hash_configurado=hash_configurado,
        conn=conn,
    )


def _ativos(conn):
    return conn.execute("SELECT COUNT(*) FROM usuarios WHERE ativo = 1").fetchone()[0]


def test_hash_codigo_primeiro_acesso_ignora_hifen_espaco_e_caixa():
    assert svc.hash_codigo_primeiro_acesso(" abcd-efgh jkmn-p234 ") == _HASH


def test_codigo_gerado_pelo_provisionador_e_aceito_pelo_app():
    spec = importlib.util.spec_from_file_location("codigo_primeiro_acesso_app", _DEPLOY)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    codigo, hash_codigo = modulo.gerar()

    assert svc.hash_codigo_primeiro_acesso(codigo) == hash_codigo


def test_registrar_primeiro_usuario_com_codigo_valido_cria_administrador(db_conn):
    usuario_id = _registrar(db_conn)

    papel = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[0]
    assert papel == "administrador"


def test_registrar_primeiro_usuario_grava_o_uso_do_codigo(db_conn):
    usuario_id = _registrar(db_conn)

    linha = db_conn.execute(
        "SELECT usuario_id FROM primeiro_acesso_codigos_usados WHERE hash_codigo = ?", (_HASH,)
    ).fetchone()
    assert linha[0] == usuario_id


def test_registrar_primeiro_usuario_recusa_codigo_errado(db_conn):
    with pytest.raises(ValueError, match="Código de primeiro acesso inválido"):
        _registrar(db_conn, codigo="ZZZZ-ZZZZ-ZZZZ-ZZZZ")

    assert _ativos(db_conn) == 0


def test_registrar_primeiro_usuario_recusa_sem_hash_configurado(db_conn):
    with pytest.raises(ValueError, match="Código de primeiro acesso inválido"):
        _registrar(db_conn, hash_configurado="")

    assert _ativos(db_conn) == 0


def test_registrar_primeiro_usuario_recusa_codigo_ja_usado(db_conn):
    usuario_id = _registrar(db_conn)
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (usuario_id,))
    db_conn.commit()

    with pytest.raises(ValueError, match="Código de primeiro acesso inválido"):
        _registrar(db_conn, cpf="11144477735", email="outro@teste.com")

    assert _ativos(db_conn) == 0


def test_registrar_primeiro_usuario_grava_telefone_em_e164_e_liga_recebidas(db_conn):
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-setup', '+553184294661', 'text', '{}', '0')"
    )
    db_conn.commit()
    usuario_id = _registrar(db_conn, telefone="(31) 98429-4661")
    pessoa = db_conn.execute(
        "SELECT p.id, p.telefone FROM pessoas p JOIN usuarios u ON u.pessoa_id = p.id WHERE u.id = ?", (usuario_id,)
    ).fetchone()
    assert pessoa["telefone"] == "+5531984294661"
    recebida = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'w-setup'").fetchone()
    assert recebida["pessoa_id"] == pessoa["id"]


def test_registrar_primeiro_usuario_telefone_invalido_rejeita(db_conn):
    with pytest.raises(ValueError, match="Telefone inválido"):
        _registrar(db_conn, telefone="123")
