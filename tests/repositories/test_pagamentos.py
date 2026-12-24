from app.repositories import pagamentos as repo


def _evento(db, cobranca):
    return db.execute(
        "INSERT INTO pagamento_webhook_eventos (gateway_nome, checkout_id, payload_cifrado) VALUES ('asaas', ?, 'cif')",
        (cobranca,),
    ).lastrowid


def _marca(db, evento_id):
    linha = db.execute("SELECT processado_em, erro FROM pagamento_webhook_eventos WHERE id = ?", (evento_id,))
    return tuple(linha.fetchone())


def test_marcar_webhook_processado_sem_erro(db_conn):
    evento_id = _evento(db_conn, "pay_1")
    assert _marca(db_conn, evento_id) == (None, None)

    repo.marcar_webhook_processado(evento_id, db_conn)
    db_conn.commit()

    processado_em, erro = _marca(db_conn, evento_id)
    assert processado_em is not None and erro is None


def test_marcar_webhook_processado_com_erro(db_conn):
    evento_id = _evento(db_conn, "pay_2")

    repo.marcar_webhook_processado(evento_id, db_conn, erro="gateway indisponível")
    db_conn.commit()

    processado_em, erro = _marca(db_conn, evento_id)
    assert processado_em is not None and erro == "gateway indisponível"


def test_cobranca_anterior_registrada_e_achada_pelo_checkout(db_conn):
    tx = db_conn.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', 1, 'Consulta', 100.0, '2026-09-30')"
    ).lastrowid
    cobranca_id = repo.registrar_cobranca_anterior(tx, "asaas", "chk_velho", None, db_conn)
    db_conn.commit()

    anterior = repo.buscar_cobranca_anterior("asaas", "chk_velho", db_conn)
    assert (anterior["id"], anterior["transacao_id"], anterior["resultado"]) == (cobranca_id, tx, None)
    assert repo.buscar_cobranca_anterior("asaas", "chk_outro", db_conn) is None
    assert repo.existe_baixa_por_cobranca_anterior(tx, db_conn) is False

    repo.registrar_pagamento_cobranca_anterior(cobranca_id, "PAID", "baixa_aplicada", db_conn)
    db_conn.commit()
    pago = repo.buscar_cobranca_anterior_por_id(cobranca_id, db_conn)
    assert (pago["gateway_status_bruto"], pago["resultado"]) == ("PAID", "baixa_aplicada")
    assert pago["pago_em"] is not None
    assert repo.existe_baixa_por_cobranca_anterior(tx, db_conn) is True
