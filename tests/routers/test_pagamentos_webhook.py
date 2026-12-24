def _criar_transacao(db, *, token=None, link=None):
    tx = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', 1, 'Consulta', 100.0, '2026-09-30')"
    ).lastrowid
    if token is not None or link is not None:
        db.execute(
            "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_link_token = ?, "
            "gateway_link_pagamento = ? WHERE id = ?",
            (token, link, tx),
        )
    db.commit()
    return tx


def test_redirect_token_valido_307(client, db_conn):
    _criar_transacao(db_conn, token="tok_ok", link="https://sandbox.asaas.com/i/abc")
    resp = client.get("/pagamentos/r/tok_ok", follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"] == "https://sandbox.asaas.com/i/abc"


def test_redirect_token_inexistente_404(client, db_conn):
    resp = client.get("/pagamentos/r/nao_existe", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json() == {"erro": "Link de pagamento não encontrado."}


def test_redirect_token_valido_mas_sem_link_404_identico(client, db_conn):
    _criar_transacao(db_conn, token="tok_sem_link", link=None)
    resp = client.get("/pagamentos/r/tok_sem_link", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json() == {"erro": "Link de pagamento não encontrado."}


def test_resposta_404_e_identica_nos_dois_casos(client, db_conn):
    _criar_transacao(db_conn, token="tok_sem_link2", link=None)
    r_inexistente = client.get("/pagamentos/r/qualquer_coisa", follow_redirects=False)
    r_sem_link = client.get("/pagamentos/r/tok_sem_link2", follow_redirects=False)
    assert (r_inexistente.status_code, r_inexistente.text) == (r_sem_link.status_code, r_sem_link.text)


def test_link_inexistente_aberto_pelo_paciente_mostra_pagina_sem_menu(client, db_conn):
    resp = client.get("/pagamentos/r/nao_existe", headers={"sec-fetch-mode": "navigate"}, follow_redirects=False)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Link de pagamento não encontrado." in resp.text
    assert 'id="sidebar"' not in resp.text


def test_redirect_nao_exige_sessao(client, db_conn):
    _criar_transacao(db_conn, token="tok_publico", link="https://sandbox.asaas.com/i/pub")
    # client sem cookie de sessão
    resp = client.get("/pagamentos/r/tok_publico", follow_redirects=False)
    assert resp.status_code == 307
