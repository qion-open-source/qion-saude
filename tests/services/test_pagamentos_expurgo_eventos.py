import pytest

from app.repositories import pagamentos as repo
from app.services import pagamentos_webhook as svc


def _evento(db, idade: str, processado: bool, erro: str | None = None) -> int:
    evento = db.execute(
        "INSERT INTO pagamento_webhook_eventos (gateway_nome, checkout_id, payload_cifrado, processado_em, erro, "
        "criado_em) VALUES ('asaas', 'pay_1', 'x', CASE WHEN ? THEN datetime('now', ?) END, ?, datetime('now', ?))",
        (processado, idade, erro, idade),
    ).lastrowid
    db.commit()
    return evento


def _restantes(db) -> list[int]:
    return [linha[0] for linha in db.execute("SELECT id FROM pagamento_webhook_eventos ORDER BY id")]


# Item 14.7 (decisão de Augusto, 11/12/2026): o tratado há mais de 90 dias sai; o não tratado fica sempre.
def test_expurgo_apaga_so_os_tratados_com_mais_de_90_dias(db_conn):
    _evento(db_conn, "-91 days", processado=True)
    _evento(db_conn, "-91 days", processado=True, erro="CONFERIR: estorno ou contestação no Asaas (REFUNDED)")
    recente = _evento(db_conn, "-10 days", processado=True)
    sem_tratamento = _evento(db_conn, "-91 days", processado=False)

    assert svc.expurgar_eventos_tratados(db_conn) == 2

    assert _restantes(db_conn) == [recente, sem_tratamento]
    assert not db_conn.in_transaction


def test_expurgo_com_falha_desfaz_e_nao_deixa_transacao_aberta(db_conn, monkeypatch):
    evento = _evento(db_conn, "-91 days", processado=True)

    def _falha(conn):
        conn.execute("DELETE FROM pagamento_webhook_eventos")
        raise RuntimeError("falha no meio")

    monkeypatch.setattr(repo, "apagar_eventos_webhook_tratados_antigos", _falha, raising=False)

    with pytest.raises(RuntimeError):
        svc.expurgar_eventos_tratados(db_conn)
    assert _restantes(db_conn) == [evento]
    assert not db_conn.in_transaction
