import pytest

from app.services import pessoas as svc
from tests.services.concorrencia import outro_pedido_na_leitura


def _pessoa(conn, nome, telefone=None):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)", (nome, telefone))
    conn.commit()
    return cur.lastrowid


def _recebida(conn, wamid, de_numero):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero),
    )
    conn.commit()


def _telefone(conn, pessoa_id):
    return conn.execute("SELECT telefone FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()[0]


def _pessoa_da_recebida(conn, wamid):
    return conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)).fetchone()[0]


def _consentimentos(conn, pessoa_id):
    return conn.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)).fetchone()[0]


def test_vincular_pessoa_sem_telefone_grava_o_numero_e_liga_as_mensagens(db_conn):
    pid = _pessoa(db_conn, "ANA LIMA")
    _recebida(db_conn, "w1", "+551188887777")
    assert svc.vincular_contato_whatsapp(pid, "+551188887777", db_conn) is True
    assert _telefone(db_conn, pid) == "+5511988887777"
    assert _pessoa_da_recebida(db_conn, "w1") == pid
    assert _consentimentos(db_conn, pid) == 0


def test_vincular_pessoa_com_outro_numero_pede_confirmacao_sem_gravar(db_conn):
    pid = _pessoa(db_conn, "ANA LIMA", "+5511900001111")
    _recebida(db_conn, "w1", "+5511988887777")
    assert svc.vincular_contato_whatsapp(pid, "+5511988887777", db_conn) is False
    assert _telefone(db_conn, pid) == "+5511900001111"
    assert _pessoa_da_recebida(db_conn, "w1") is None


def test_vincular_com_substituir_troca_o_numero_e_registra_a_auditoria(db_conn):
    pid = _pessoa(db_conn, "ANA LIMA", "+5511900001111")
    _recebida(db_conn, "w1", "+5511988887777")
    assert svc.vincular_contato_whatsapp(pid, "+5511988887777", db_conn, substituir=True) is True
    assert _telefone(db_conn, pid) == "+5511988887777"
    assert _pessoa_da_recebida(db_conn, "w1") == pid
    assert _consentimentos(db_conn, pid) == 0
    row = db_conn.execute(
        "SELECT acao FROM log_auditoria WHERE entidade = 'pessoas' AND entidade_id = ?", (pid,)
    ).fetchone()
    assert row["acao"] == "UPDATE"


def test_vincular_mesmo_numero_em_outro_formato_so_liga_as_mensagens(db_conn):
    pid = _pessoa(db_conn, "ANA LIMA", "+5511988887777")
    _recebida(db_conn, "w1", "+551188887777")
    assert svc.vincular_contato_whatsapp(pid, "+551188887777", db_conn) is True
    assert _telefone(db_conn, pid) == "+5511988887777"
    assert _pessoa_da_recebida(db_conn, "w1") == pid


def test_vincular_com_numero_invalido_recusa(db_conn):
    pid = _pessoa(db_conn, "ANA LIMA")
    with pytest.raises(ValueError, match="Número inválido"):
        svc.vincular_contato_whatsapp(pid, "+55123", db_conn)


def test_vincular_pessoa_inexistente_recusa(db_conn):
    with pytest.raises(ValueError, match="Selecione a pessoa"):
        svc.vincular_contato_whatsapp(999, "+5511988887777", db_conn)


def test_vincular_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    pid = _pessoa(db_conn, "ANA LIMA")
    fica = _pessoa(db_conn, "ANA FICA")
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_pessoa_por_id", db_conn, sql, (fica, pid))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.vincular_contato_whatsapp(pid, "+551188887777", db_conn)
    assert _telefone(db_conn, pid) is None


def test_vincular_confere_o_telefone_dentro_da_transacao(db_conn, monkeypatch):
    pid = _pessoa(db_conn, "ANA LIMA")
    sql = "UPDATE pessoas SET telefone = '+5511977776666' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_pessoa_por_id", db_conn, sql, (pid,))
    with pytest.raises(ValueError, match="alterado enquanto você editava"):
        svc.vincular_contato_whatsapp(pid, "+551188887777", db_conn)
    assert _telefone(db_conn, pid) == "+5511977776666"
