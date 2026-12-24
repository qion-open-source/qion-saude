import pytest

from app.repositories import financeiro as repo
from app.services import financeiro as svc
from app.services.recusas import AcaoNaoPermitidaError
from tests.services.concorrencia import outro_pedido_na_leitura

_DADOS = {"categoria_id": 1, "descricao": "Consulta", "valor": 100.0, "data_vencimento": "2026-12-30"}


@pytest.fixture
def base(db_conn):
    for nome, email in (("Admin", "a@t.com"), ("Pagador", "p@t.com"), ("Outro", "o@t.com")):
        db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES (?, ?)", (nome, email))
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'a@t.com', 'x', 'administrador')"
    )
    db_conn.commit()
    return db_conn


def _lancamento(conn, status_no_asaas="PENDING", parcela=None, cobranca="pay_1"):
    numero, total, grupo = (parcela, 3, "g1") if parcela else (None, None, None)
    lancamento = conn.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, pessoa_id, descricao, valor, data_vencimento, "
        "gateway_nome, gateway_cobranca_id, gateway_status_bruto, parcela_numero, parcela_total, grupo_parcela) "
        "VALUES ('receita', 1, 2, 'Consulta', 100.0, '2026-12-30', 'asaas', ?, ?, ?, ?, ?)",
        (cobranca, status_no_asaas, numero, total, grupo),
    ).lastrowid
    conn.commit()
    return lancamento


def _ler(conn, lancamento):
    return repo.buscar_transacao_por_id(lancamento, conn)


@pytest.mark.parametrize(
    "mudanca", [{"valor": 80.0}, {"data_vencimento": "2027-01-15"}, {"pessoa_id": 3}], ids=["valor", "data", "pagador"]
)
def test_com_cobranca_em_aberto_nao_muda_o_que_foi_cobrado(base, mudanca):
    lancamento = _lancamento(base)
    with pytest.raises(AcaoNaoPermitidaError, match="Limpar cobrança"):
        svc.atualizar_transacao(lancamento, {**_DADOS, **mudanca}, base, 1)
    atual = _ler(base, lancamento)
    assert (atual["valor"], atual["data_vencimento"], atual["pessoa_id"]) == (100.0, "2026-12-30", 2)


def test_com_cobranca_em_aberto_a_descricao_ainda_muda(base):
    lancamento = _lancamento(base)
    svc.atualizar_transacao(lancamento, {**_DADOS, "descricao": "Consulta de retorno"}, base, 1)
    assert _ler(base, lancamento)["descricao"] == "Consulta de retorno"


@pytest.mark.parametrize(
    "status_no_asaas", ["PENDING", "OVERDUE", "CONFIRMED", "DELETED", "CHARGEBACK_REQUESTED", None]
)
def test_com_cobranca_em_aberto_nao_da_baixa_a_mao(base, status_no_asaas):
    lancamento = _lancamento(base, status_no_asaas)
    with pytest.raises(AcaoNaoPermitidaError, match="antes de dar baixa"):
        svc.dar_baixa(lancamento, None, "dinheiro", base, 1)
    assert _ler(base, lancamento)["status"] == "pendente"


def test_com_cobranca_em_aberto_nao_cancela(base):
    lancamento = _lancamento(base)
    with pytest.raises(AcaoNaoPermitidaError, match="antes de cancelar"):
        svc.cancelar(lancamento, base, 1)
    assert _ler(base, lancamento)["status"] == "pendente"


def test_parcela_futura_com_cobranca_em_aberto_recusa_o_cancelamento_inteiro(base):
    primeira = _lancamento(base, None, parcela=1, cobranca=None)
    segunda = _lancamento(base, None, parcela=2, cobranca=None)
    terceira = _lancamento(base, "PENDING", parcela=3)
    with pytest.raises(AcaoNaoPermitidaError, match="A parcela 3/3"):
        svc.cancelar(primeira, base, 1, cancelar_futuras=True)
    assert [_ler(base, p)["status"] for p in (primeira, segunda, terceira)] == ["pendente"] * 3
    svc.cancelar(primeira, base, 1)
    assert _ler(base, primeira)["status"] == "cancelado"


@pytest.mark.parametrize("status_no_asaas", ["RECEIVED", "RECEIVED_IN_CASH", "REFUNDED"])
def test_recebimento_estornado_aqui_ainda_muda_de_valor_e_cancela(base, status_no_asaas):
    lancamento = _lancamento(base, status_no_asaas)
    svc.dar_baixa_na_transacao(lancamento, None, "pix", base, 1, origem="webhook")
    base.commit()
    svc.estornar(lancamento, base, 1, "administrador")
    svc.atualizar_transacao(lancamento, {**_DADOS, "valor": 80.0}, base, 1)
    svc.cancelar(lancamento, base, 1)
    assert (_ler(base, lancamento)["valor"], _ler(base, lancamento)["status"]) == (80.0, "cancelado")


def test_o_aviso_do_asaas_continua_dando_baixa(base):
    lancamento = _lancamento(base)
    svc.dar_baixa_na_transacao(lancamento, None, "pix", base, 1, origem="webhook")
    base.commit()
    assert _ler(base, lancamento)["status"] == "pago"


@pytest.mark.parametrize("acao", ["editar", "baixa", "cancelar"])
def test_cobranca_emitida_por_outro_pedido_e_vista_dentro_da_transacao(base, monkeypatch, acao):
    lancamento = _lancamento(base, None, cobranca=None)
    outro_pedido_na_leitura(
        monkeypatch,
        svc.repo,
        "buscar_transacao_por_id",
        base,
        "UPDATE transacoes_financeiras SET gateway_cobranca_id = 'pay_2' WHERE id = ?",
        (lancamento,),
    )
    with pytest.raises(AcaoNaoPermitidaError, match="Limpar cobrança"):
        if acao == "editar":
            svc.atualizar_transacao(lancamento, {**_DADOS, "valor": 80.0}, base, 1)
        elif acao == "baixa":
            svc.dar_baixa(lancamento, None, "dinheiro", base, 1)
        else:
            svc.cancelar(lancamento, base, 1)
