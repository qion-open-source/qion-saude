from datetime import UTC, datetime, timedelta

import pytest

from app.services import mensageria as svc


def _ha_horas(horas):
    return (datetime.now(UTC) - timedelta(hours=horas)).strftime("%Y-%m-%d %H:%M:%S")


def _usuario(conn):
    conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Atendente')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@t.com', 'x')")
    conn.commit()


def _recebida(conn, wamid, bsuid, horas=1, tipo="text"):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, "
        "timestamp_wapp, bsuid, criado_em) VALUES (?, '', ?, 'Oi', '{}', '0', ?, ?)",
        (wamid, tipo, bsuid, _ha_horas(horas)),
    )
    conn.commit()


def _fila(conn, msg_id):
    return conn.execute(
        "SELECT pessoa_id, numero_destino, bsuid_destino, pede_numero, finalidade, tipo, corpo, status "
        "FROM mensagem_fila WHERE id = ?",
        (msg_id,),
    ).fetchone()


def test_resposta_sem_numero_na_janela_entra_na_fila_pelo_bsuid(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "US.111")
    msg_id = svc.criar_resposta_sem_numero("US.111", "Olá, Ana", 1, db_conn)
    assert tuple(_fila(db_conn, msg_id)) == (
        None,
        None,
        "US.111",
        0,
        "mensagem_resposta",
        "texto",
        "Olá, Ana",
        "pendente",
    )
    auditoria = db_conn.execute(
        "SELECT acao FROM log_auditoria WHERE entidade = 'mensagem_fila' AND entidade_id = ?", (msg_id,)
    ).fetchone()
    assert auditoria["acao"] == "CREATE"


def test_resposta_sem_numero_fora_da_janela_e_recusada(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "US.111", horas=30)
    _recebida(db_conn, "w2", "US.111", horas=1, tipo="system")
    with pytest.raises(ValueError, match="Fora da janela de 24 horas"):
        svc.criar_resposta_sem_numero("US.111", "Olá", 1, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


# Item 3.64: o BSUID de quem escreveu com número não abre a resposta sem número.
def test_resposta_pelo_bsuid_de_quem_tem_numero_e_recusada(db_conn):
    _usuario(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, "
        "timestamp_wapp, bsuid, criado_em) VALUES ('w1', '+5511977776666', 'text', 'Oi', '{}', '0', 'BR.444', ?)",
        (_ha_horas(1),),
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="Fora da janela de 24 horas"):
        svc.criar_resposta_sem_numero("BR.444", "Olá", 1, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_resposta_sem_numero_vazia_e_recusada(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "US.111")
    with pytest.raises(ValueError, match="Digite a mensagem"):
        svc.criar_resposta_sem_numero("US.111", "   ", 1, db_conn)


def test_pedido_do_numero_usa_o_texto_fixo_e_marca_pede_numero(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "US.111")
    msg_id = svc.criar_resposta_sem_numero("US.111", "", 1, db_conn, pede_numero=True)
    linha = _fila(db_conn, msg_id)
    assert (linha["bsuid_destino"], linha["pede_numero"]) == ("US.111", 1)
    assert linha["corpo"] == svc.TEXTO_PEDIDO_NUMERO


def test_conversa_sem_numero_traz_janela_resposta_e_numero_compartilhado(db_conn):
    _usuario(db_conn)
    _recebida(db_conn, "w1", "US.111", horas=2)
    svc.criar_resposta_sem_numero("US.111", "Olá, Ana", 1, db_conn)
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, "
        "bsuid, numero_compartilhado, criado_em) VALUES ('w2', '', 'contacts', 'Número compartilhado: +5511977776666', "
        "'{}', '0', 'US.111', '+5511977776666', ?)",
        (_ha_horas(1),),
    )
    db_conn.commit()
    conversa = svc.obter_conversa_sem_numero("US.111", db_conn)
    assert conversa["janela_aberta"] is True
    assert conversa.get("numero_compartilhado") == "+5511977776666"
    assert [(m["direcao"], m["preview"]) for m in conversa["mensagens"]] == [
        ("entrada", "Oi"),
        ("entrada", "Número compartilhado: +5511977776666"),
        ("saida", "Olá, Ana"),
    ]


def test_conversa_sem_numero_fora_da_janela_fica_fechada(db_conn):
    _recebida(db_conn, "w1", "US.111", horas=30)
    assert svc.obter_conversa_sem_numero("US.111", db_conn)["janela_aberta"] is False
