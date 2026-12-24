import pytest

from app.repositories import pessoas_mesclagem as repo_mesclagem
from tests.services.concorrencia import outro_pedido_na_leitura


def _mesclar_pessoa_2(db) -> None:
    fica = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db.commit()


def _total(db, tabela: str) -> int:
    return db.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


# Item 3.44: POST /whatsapp/fila chama o serviço da fila, que recusa o cadastro que saiu da mesclagem.
def test_whatsapp_fila_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    _mesclar_pessoa_2(db_conn_com_dados)
    antes = _total(db_conn_com_dados, "mensagem_fila")

    resp = client_autenticado.post(
        "/whatsapp/fila",
        json={"pessoa_id": 2, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
    )

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _total(db_conn_com_dados, "mensagem_fila") == antes


def test_optin_revogar_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511999999999', 1, 'manual')"
    )
    _mesclar_pessoa_2(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/optin/revogar", data={"pessoa_id": "2", "numero": "+5511999999999"})

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.json()["erro"]
    assert db_conn_com_dados.execute("SELECT optin FROM wapp_optin WHERE pessoa_id = 2").fetchone()[0] == 1


# A pessoa que sai da mesclagem fica inativa, e o convite só aceita pessoa ativa.
def test_convite_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    _mesclar_pessoa_2(db_conn_com_dados)

    resp = client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "novo@teste.com", "papel": "colaborador", "pessoa_id": "2", "q": "Paciente Teste"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Cadastro não encontrado." in resp.text
    assert _total(db_conn_com_dados, "convites_usuario") == 0


# Item 1.12 do painel Aprendizado Coevolutivo: marcar "não é duplicidade" com quem saiu da mesclagem é recusado.
def test_nao_duplicidade_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    _mesclar_pessoa_2(db_conn_com_dados)
    outra = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Outra')").lastrowid
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        "/pessoas/duplicidades/nao-duplicidade",
        data={"pessoa_a_id": "2", "pessoa_b_id": str(outra)},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Este cadastro já foi mesclado em outro." in resp.text
    assert _total(db_conn_com_dados, "pessoas_nao_duplicadas") == 0


_NUMERO = "+5511999999999"


# Item 1.16: a pessoa é mesclada entre a conferência da rota e a transação do consentimento.
@pytest.mark.parametrize(
    ("url", "pedido"),
    [
        ("/mensageria/optin/conceder", {"data": {"pessoa_id": "2", "numero": _NUMERO}}),
        ("/mensageria/optin/revogar", {"data": {"pessoa_id": "2", "numero": _NUMERO}}),
        ("/pessoas/2/optin", {"data": {"numero": _NUMERO}}),
        ("/pessoas/2/optout", {"data": {"numero": _NUMERO}}),
        ("/whatsapp/optin/2", {"json": {"numero": _NUMERO}}),
        ("/whatsapp/optout/2", {"json": {"numero": _NUMERO}}),
    ],
)
def test_consentimento_confere_a_mesclagem_dentro_da_transacao(
    client_autenticado, db_conn_com_dados, monkeypatch, url, pedido
):
    conn = db_conn_com_dados
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, ?, 1, 'manual')", (_NUMERO,)
    )
    fica = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    conn.commit()
    antes = _total(conn, "log_auditoria")
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2"
    outro_pedido_na_leitura(monkeypatch, repo_mesclagem, "buscar_destino_da_pessoa", conn, sql, (fica,))

    resp = client_autenticado.post(url, **pedido)

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _total(conn, "log_auditoria") == antes
