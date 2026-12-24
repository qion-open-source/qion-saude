import pytest

from app.repositories import mensageria as repo_msg
from app.whatsapp import optin_manager


def _pessoa(conn, telefone="(31) 98429-4661"):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Pessoa Optin', ?)", (telefone,))
    conn.commit()
    return cur.lastrowid


def _optin_antigo(conn, pessoa_id, numero, optin):
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, ?, 'manual')",
        (pessoa_id, numero, optin),
    )
    conn.commit()


def _numeros(conn, pessoa_id):
    linhas = conn.execute("SELECT numero_telefone, optin FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,))
    return [tuple(linha) for linha in linhas.fetchall()]


async def test_optin_concedido_com_telefone_formatado_vale_no_envio(db_conn):
    pessoa_id = _pessoa(db_conn)
    await optin_manager.conceder_optin(pessoa_id, "(31) 98429-4661", "manual", None, db_conn)
    assert await optin_manager.verificar_optin(pessoa_id, "+5531984294661", db_conn) is True


async def test_optin_vale_para_o_numero_sem_o_nono_digito(db_conn):
    pessoa_id = _pessoa(db_conn)
    await optin_manager.conceder_optin(pessoa_id, "+5531984294661", "manual", None, db_conn)
    assert await optin_manager.verificar_optin(pessoa_id, "+553184294661", db_conn) is True


async def test_optin_novo_e_gravado_em_e164(db_conn):
    pessoa_id = _pessoa(db_conn)
    await optin_manager.conceder_optin(pessoa_id, "(31) 98429-4661", "manual", None, db_conn)
    assert _numeros(db_conn, pessoa_id) == [("+5531984294661", 1)]


async def test_revogar_em_outro_formato_revoga_o_registro_antigo(db_conn):
    pessoa_id = _pessoa(db_conn)
    _optin_antigo(db_conn, pessoa_id, "(31) 98429-4661", 1)
    await optin_manager.revogar_optin(pessoa_id, "+5531984294661", "pedido do paciente", db_conn)
    assert await optin_manager.verificar_optin(pessoa_id, "(31) 98429-4661", db_conn) is False


async def test_conceder_em_outro_formato_reaproveita_o_registro_antigo(db_conn):
    pessoa_id = _pessoa(db_conn)
    _optin_antigo(db_conn, pessoa_id, "(31) 98429-4661", 0)
    await optin_manager.conceder_optin(pessoa_id, "+5531984294661", "manual", None, db_conn)
    assert _numeros(db_conn, pessoa_id) == [("(31) 98429-4661", 1)]


def test_status_do_optin_acha_o_registro_em_outro_formato(db_conn):
    pessoa_id = _pessoa(db_conn)
    _optin_antigo(db_conn, pessoa_id, "(31) 98429-4661", 1)
    status = repo_msg.buscar_optin_status(pessoa_id, "+5531984294661", db_conn)
    assert status is not None
    assert status["optin"] == 1


def _mesclar(conn, pessoa_id):
    fica = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, pessoa_id))
    conn.commit()


async def test_conceder_recusa_pessoa_mesclada(db_conn):
    pessoa_id = _pessoa(db_conn)
    _mesclar(db_conn, pessoa_id)
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        await optin_manager.conceder_optin(pessoa_id, "+5531984294661", "manual", None, db_conn)
    assert _numeros(db_conn, pessoa_id) == []


async def test_revogar_recusa_pessoa_mesclada(db_conn):
    pessoa_id = _pessoa(db_conn)
    _optin_antigo(db_conn, pessoa_id, "+5531984294661", 1)
    _mesclar(db_conn, pessoa_id)
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        await optin_manager.revogar_optin(pessoa_id, "+5531984294661", "pedido do paciente", db_conn)
    assert _numeros(db_conn, pessoa_id) == [("+5531984294661", 1)]
