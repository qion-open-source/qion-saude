import pytest

from app.services import pessoas as svc
from tests.services.concorrencia import outro_pedido_na_leitura


def _recebida(conn, wamid, de_numero):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp) "
        "VALUES (?, ?, 'text', 'Oi', '{}', '0')",
        (wamid, de_numero),
    )
    conn.commit()


def test_salvar_contato_cria_pessoa_so_com_nome_e_telefone(db_conn):
    pessoa_id = svc.criar_contato_whatsapp("  maria   souza ", "+551188887777", db_conn)
    pessoa = db_conn.execute("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    assert pessoa["nome_completo"] == "MARIA SOUZA"
    assert pessoa["telefone"] == "+5511988887777"
    assert pessoa["data_nascimento"] is None
    assert pessoa["sexo"] is None


def test_salvar_contato_liga_as_mensagens_ja_recebidas(db_conn):
    _recebida(db_conn, "w1", "+551188887777")
    pessoa_id = svc.criar_contato_whatsapp("Maria Souza", "+551188887777", db_conn)
    row = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'w1'").fetchone()
    assert row["pessoa_id"] == pessoa_id


def test_salvar_contato_nao_registra_consentimento(db_conn):
    pessoa_id = svc.criar_contato_whatsapp("Maria Souza", "+5511988887777", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)).fetchone()[0] == 0


def test_salvar_contato_registra_a_auditoria(db_conn):
    pessoa_id = svc.criar_contato_whatsapp("Maria Souza", "+5511988887777", db_conn)
    row = db_conn.execute(
        "SELECT acao FROM log_auditoria WHERE entidade = 'pessoas' AND entidade_id = ?", (pessoa_id,)
    ).fetchone()
    assert row["acao"] == "CREATE"


def test_salvar_contato_sem_nome_recusa(db_conn):
    with pytest.raises(ValueError, match="Informe o nome do contato"):
        svc.criar_contato_whatsapp("   ", "+5511988887777", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == 0


def test_salvar_contato_de_numero_ja_cadastrado_recusa(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('ANA', '+5511988887777')")
    db_conn.commit()
    with pytest.raises(ValueError, match="já está cadastrado"):
        svc.criar_contato_whatsapp("Maria Souza", "+551188887777", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == 1


def test_salvar_contato_aceita_numero_que_so_o_cadastro_mesclado_tem(db_conn):
    inserir = "INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)"
    sai = db_conn.execute(inserir, ("ANA SAI", "+5511988887777")).lastrowid
    fica = db_conn.execute(inserir, ("ANA FICA", None)).lastrowid
    db_conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, sai))
    db_conn.commit()
    pessoa_id = svc.criar_contato_whatsapp("Maria Souza", "+5511988887777", db_conn)
    assert pessoa_id not in (sai, fica)


def test_salvar_contato_com_numero_invalido_recusa(db_conn):
    with pytest.raises(ValueError, match="Número inválido"):
        svc.criar_contato_whatsapp("Maria Souza", "+55123", db_conn)


def _enviada(conn, numero, status="enviado"):
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('CLINICO')").lastrowid
    usuario = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'c@c.com', 'h')", (pessoa,)
    ).lastrowid
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, numero_destino, status) VALUES (?, 'Oi', ?, ?)",
        (usuario, numero, status),
    )
    conn.commit()
    return cur.lastrowid


def _pessoa_da_enviada(conn, msg_id):
    return conn.execute("SELECT pessoa_id FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()[0]


def test_salvar_contato_liga_a_resposta_enviada_antes_do_cadastro(db_conn):
    _recebida(db_conn, "w1", "+551188887777")
    msg_id = _enviada(db_conn, "+551188887777")
    pessoa_id = svc.criar_contato_whatsapp("Maria Souza", "+551188887777", db_conn)
    assert _pessoa_da_enviada(db_conn, msg_id) == pessoa_id


def test_salvar_contato_nao_liga_a_mensagem_ainda_na_fila(db_conn):
    msg_id = _enviada(db_conn, "+551188887777", status="pendente")
    svc.criar_contato_whatsapp("Maria Souza", "+551188887777", db_conn)
    assert _pessoa_da_enviada(db_conn, msg_id) is None


def test_salvar_contato_confere_o_numero_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    sql = "INSERT INTO pessoas (nome_completo, telefone) VALUES ('OUTRO PEDIDO', ?)"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_id_por_numero", db_conn, sql, ("+5511988887777",))
    erro = None
    try:
        svc.criar_contato_whatsapp("Maria Souza", "+5511988887777", db_conn)
    except ValueError as e:
        erro = str(e)

    assert erro == "Este número já está cadastrado. Feche a janela e abra a conversa de novo."
    assert db_conn.execute("SELECT COUNT(*) FROM pessoas WHERE nome_completo = 'MARIA SOUZA'").fetchone()[0] == 0
