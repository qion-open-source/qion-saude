import hashlib

import bcrypt
import pytest

from app.repositories import mensageria as repo_msg
from app.services import identity as svc
from app.services import identity_usuarios as svc_usuarios
from app.whatsapp import optin_manager
from tests.conftest import senha_hash_teste

_CODIGO = "ABCD-EFGH-JKMN-P234"
_HASH = hashlib.sha256(b"ABCDEFGHJKMNP234").hexdigest()


@pytest.fixture(autouse=True)
def _bcrypt_barato(monkeypatch):
    gensalt_real = bcrypt.gensalt
    monkeypatch.setattr(bcrypt, "gensalt", lambda *_a, **_k: gensalt_real(rounds=4))


def _optin(conn, pessoa_id, numero):
    status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    return (status["optin"], status["origem"]) if status else None


def _revogado(conn, pessoa_id, numero):
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 0, 'manual')",
        (pessoa_id, numero),
    )
    conn.commit()


def _pessoa_do_usuario(conn, usuario_id):
    return conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[0]


def _usuario_com_telefone(conn, telefone):
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) VALUES ('Fulano', '11111111111', 'f@t.com', ?)",
        (telefone,),
    )
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'f@t.com', ?)", (senha_hash_teste(),))
    conn.commit()
    return 1


def _perfil(telefone):
    return {"nome_completo": "Fulano de Tal", "email": "f@t.com", "telefone": telefone}


def test_primeiro_usuario_com_telefone_registra_o_consentimento(db_conn):
    usuario_id = svc.registrar_primeiro_usuario(
        cpf="52998224725",
        nome_completo="Admin Teste",
        email="admin@teste.com",
        telefone="11988887777",
        senha="senha1234",
        codigo_primeiro_acesso=_CODIGO,
        hash_configurado=_HASH,
        conn=db_conn,
    )
    assert _optin(db_conn, _pessoa_do_usuario(db_conn, usuario_id), "+5511988887777") == (1, "sistema")


def test_aceitar_convite_com_telefone_registra_o_consentimento(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'a@t.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'a@t.com', 'x', 'administrador')"
    )
    db_conn.commit()
    token = svc_usuarios.convidar("novo@teste.com", "colaborador", 1, db_conn)
    usuario_id = svc_usuarios.aceitar_convite(token, "52998224725", "Novo Usuario", "11988887777", "senha1234", db_conn)
    assert _optin(db_conn, _pessoa_do_usuario(db_conn, usuario_id), "+5511988887777") == (1, "sistema")


def test_trocar_o_telefone_no_perfil_registra_o_consentimento_do_numero_novo(db_conn):
    usuario_id = _usuario_com_telefone(db_conn, "+5511900001111")
    svc.atualizar_perfil(usuario_id, _perfil("11988887777"), db_conn, senha_atual="senha123")
    assert _optin(db_conn, 1, "+5511988887777") == (1, "sistema")


def test_perfil_sem_trocar_o_numero_nao_desfaz_a_revogacao(db_conn):
    usuario_id = _usuario_com_telefone(db_conn, "+5511988887777")
    _revogado(db_conn, 1, "+5511988887777")
    svc.atualizar_perfil(usuario_id, _perfil("11988887777"), db_conn)
    assert _optin(db_conn, 1, "+5511988887777") == (0, "manual")


def test_perfil_voltar_para_um_numero_revogado_mantem_a_revogacao(db_conn):
    usuario_id = _usuario_com_telefone(db_conn, "+5511900001111")
    _revogado(db_conn, 1, "+5511988887777")
    svc.atualizar_perfil(usuario_id, _perfil("11988887777"), db_conn, senha_atual="senha123")
    assert _optin(db_conn, 1, "+5511988887777") == (0, "manual")


def test_registrar_optin_numero_novo_fica_no_optin_manager(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Ana')")
    optin_manager.registrar_optin_numero_novo(1, None, "+5511988887777", db_conn)
    assert _optin(db_conn, 1, "+5511988887777") == (1, "sistema")
