from app.settings import settings
from tests.routers.test_financeiro import _ativar_gateway, _seed_cobranca


def test_configuracoes_esconde_o_cartao_da_cobranca(client_autenticado):
    html = client_autenticado.get("/identity/configuracoes").text
    assert "Cobrança por link de pagamento" not in html
    assert 'href="/identity/pagamentos/credenciais/"' not in html


def test_financeiro_esconde_o_bloco_e_as_rotas_respondem_404(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    _ativar_gateway(db_conn_com_dados, tx)
    html = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    assert "Cobrança por link de pagamento" not in html
    assert "/cobranca-whatsapp" not in html
    assert "/limpar-cobranca" not in html
    for acao in ("cobranca-whatsapp", "limpar-cobranca"):
        resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/{acao}", follow_redirects=False)
        assert resp.status_code == 404, acao


def test_com_o_interruptor_ligado_o_cartao_leva_as_credenciais_do_asaas(client_autenticado, monkeypatch):
    monkeypatch.setattr(settings, "cobranca_habilitada", True)
    cartao = client_autenticado.get("/identity/configuracoes").text
    assert '<div class="section-title">Cobrança por link de pagamento</div>' in cartao
    assert 'href="/identity/pagamentos/credenciais/"' in cartao
    assert "SumUp" not in cartao and "/identity/configuracoes/pagamentos" not in cartao


def test_a_tela_antiga_de_credenciais_nao_existe_mais(client_autenticado, monkeypatch):
    monkeypatch.setattr(settings, "cobranca_habilitada", True)
    assert client_autenticado.get("/identity/configuracoes/pagamentos").status_code == 404
    resp = client_autenticado.post("/identity/configuracoes/pagamentos", data={"api_key": "k"}, follow_redirects=False)
    assert resp.status_code == 404
