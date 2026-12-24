import json
import logging
import sqlite3

import httpx
import pytest
from cryptography.fernet import Fernet

from app.repositories import pagamentos as repo
from app.services import financeiro as svc_financeiro
from app.services.pagamentos import crypto
from app.services.pagamentos.asaas import AsaasGateway
from app.settings import settings
from tests.conftest import criar_usuario_com_papel

_PREFIXO = "/api/v1/webhooks/pagamentos/asaas"
_TOKEN = "token-do-webhook-com-mais-de-32-caracteres"
_CHAVE = "chave-que-nunca-aparece"


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    monkeypatch.setattr(settings, "pagamentos_fernet_key", Fernet.generate_key().decode())


def _cifrar(valor):
    return crypto.cifrar(valor.encode()).decode()


def _credencial(db, usuario, publico="w-pf", titular="pf", ativo=0, chave=None):
    empresa = repo.criar_empresa({"nome": f"Asaas {publico}", "provedor": "asaas"}, db)
    dados = {"empresa_id": empresa, "usuario_id": usuario, "titular_tipo": titular, "ambiente": "sandbox"}
    dados |= {"api_key_cifrada": chave or _cifrar(_CHAVE), "webhook_id_publico": publico}
    credencial = repo.criar_credencial(dados, db)
    repo.gravar_token_webhook_credencial(credencial, _cifrar(_TOKEN), db)
    if ativo:
        repo.ativar_credencial(credencial, db)
    db.commit()
    return credencial


def _lancamento(db, credencial, cobranca="pay_1"):
    pessoa = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Pagador')").lastrowid
    lancamento = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, pessoa_id, descricao, valor, data_vencimento, "
        "gateway_nome, gateway_cobranca_id, pagamento_credencial_id, emissor_tipo) "
        "VALUES ('receita', 1, ?, 'Consulta', 100.0, '2026-12-30', 'asaas', ?, ?, 'pf')",
        (pessoa, cobranca, credencial),
    ).lastrowid
    db.commit()
    return lancamento


def _asaas(monkeypatch, status="RECEIVED", forma="PIX", http=200):
    consultas = []

    def handler(request: httpx.Request) -> httpx.Response:
        consultas.append((request.method, request.url.path, request.headers.get("access_token")))
        cobranca = request.url.path.rsplit("/", 1)[1]
        return httpx.Response(http, json={"id": cobranca, "status": status, "billingType": forma})

    def fabrica(credencial):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://asaas.test")
        return AsaasGateway(
            api_key=credencial["api_key"],
            webhook_token=credencial["webhook_token"],
            ambiente=credencial["ambiente"],
            client=client,
        )

    monkeypatch.setattr("app.services.pagamentos_webhook.obter_gateway_da_credencial", fabrica)
    return consultas


def _aviso(client, publico="w-pf", evento="evt_1", cobranca="pay_1", token=_TOKEN, corpo=None):
    if corpo is None:
        corpo = {"id": evento, "event": "PAYMENT_RECEIVED", "payment": {"id": cobranca, "status": "RECEIVED"}}
    headers = {"asaas-access-token": token} if token else {}
    return client.post(f"{_PREFIXO}/{publico}", content=json.dumps(corpo).encode(), headers=headers)


def _linha(db, lancamento):
    linha = db.execute(
        "SELECT status, forma_pagamento, gateway_status_bruto FROM transacoes_financeiras WHERE id = ?", (lancamento,)
    ).fetchone()
    return tuple(linha)


def _eventos(db):
    linhas = db.execute(
        "SELECT gateway_nome, credencial_id, evento_id, checkout_id, erro, processado_em IS NOT NULL "
        "FROM pagamento_webhook_eventos ORDER BY id"
    )
    return [tuple(linha) for linha in linhas]


def test_pagamento_recebido_da_baixa_pela_conta_do_emissor(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial)
    consultas = _asaas(monkeypatch)

    resp = _aviso(client)

    assert (resp.status_code, resp.json()) == (200, {"status": "ok"})
    assert consultas == [("GET", "/v3/payments/pay_1", _CHAVE)]
    assert _linha(db_conn, lancamento) == ("pago", "pix", "RECEIVED")
    assert _eventos(db_conn) == [("asaas", credencial, "evt_1", "pay_1", None, 1)]
    payload = db_conn.execute("SELECT payload_cifrado FROM pagamento_webhook_eventos").fetchone()[0]
    assert "pay_1" not in payload and "pay_1" in crypto.decifrar(payload.encode()).decode()
    auditoria = db_conn.execute(
        "SELECT origem FROM log_auditoria WHERE entidade = 'transacao_financeira' AND entidade_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (lancamento,),
    ).fetchone()
    assert auditoria["origem"] == "webhook"


@pytest.mark.parametrize(
    ("status", "forma", "esperado"),
    [
        ("CONFIRMED", "PIX", ("pendente", None, "CONFIRMED")),
        ("CONFIRMED", "CREDIT_CARD", ("pago", "credito", "CONFIRMED")),
        ("RECEIVED_IN_CASH", "UNDEFINED", ("pago", "dinheiro", "RECEIVED_IN_CASH")),
        ("OVERDUE", "UNDEFINED", ("pendente", None, "OVERDUE")),
    ],
)
def test_so_da_baixa_nas_situacoes_da_d12(client, db_conn, monkeypatch, status, forma, esperado):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _asaas(monkeypatch, status, forma)

    assert _aviso(client).status_code == 200
    assert _linha(db_conn, lancamento) == esperado


def test_endereco_desconhecido_e_token_errado_respondem_igual_e_nada_e_gravado(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    consultas = _asaas(monkeypatch)

    respostas = [
        _aviso(client, publico="nao-existe"),
        _aviso(client, token="token-errado"),
        _aviso(client, token=""),
    ]

    assert {(r.status_code, r.text) for r in respostas} == {(401, '{"status":"erro","erro":"token_invalido"}')}
    assert consultas == [] and _eventos(db_conn) == []
    assert _linha(db_conn, lancamento) == ("pendente", None, None)


def test_evento_sem_id_e_recusado_antes_de_gravar(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    consultas = _asaas(monkeypatch)
    sem_id = {"event": "PAYMENT_RECEIVED", "payment": {"id": "pay_1"}}

    respostas = [_aviso(client, corpo=sem_id), _aviso(client, corpo=sem_id | {"id": "  "}), _aviso(client, corpo=[])]

    assert [r.status_code for r in respostas] == [400] * 3
    assert {r.json()["erro"] for r in respostas} == {"evento_sem_id"}
    assert consultas == [] and _eventos(db_conn) == []
    assert _linha(db_conn, lancamento) == ("pendente", None, None)


def test_evento_repetido_nao_e_tratado_de_novo(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial)
    consultas = _asaas(monkeypatch, "OVERDUE", "UNDEFINED")

    primeiro = _aviso(client)
    repetido = _aviso(client)

    assert (primeiro.status_code, repetido.status_code) == (200, 200)
    assert len(consultas) == 1
    assert _eventos(db_conn) == [("asaas", credencial, "evt_1", "pay_1", None, 1)]
    assert _linha(db_conn, lancamento) == ("pendente", None, "OVERDUE")


def test_evento_que_falhou_no_meio_e_tratado_na_nova_entrega(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial)
    consultas = _asaas(monkeypatch)

    def banco_ocupado(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as falha:
        falha.setattr("app.services.financeiro.dar_baixa_na_transacao", banco_ocupado)
        primeira = _aviso(client)

    assert primeira.status_code == 500
    assert _eventos(db_conn) == [("asaas", credencial, "evt_1", "pay_1", None, 0)]
    assert _linha(db_conn, lancamento) == ("pendente", None, None)

    segunda = _aviso(client)

    assert (segunda.status_code, segunda.json()) == (200, {"status": "ok"})
    assert _linha(db_conn, lancamento) == ("pago", "pix", "RECEIVED")
    assert _eventos(db_conn) == [("asaas", credencial, "evt_1", "pay_1", None, 1)]
    assert len(consultas) == 2

    terceira = _aviso(client)

    assert terceira.status_code == 200
    assert len(consultas) == 2
    assert _eventos(db_conn) == [("asaas", credencial, "evt_1", "pay_1", None, 1)]


def test_falha_na_consulta_responde_200_e_deixa_o_erro_no_evento(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial)
    _asaas(monkeypatch, http=500)

    resp = _aviso(client)

    assert resp.status_code == 200
    assert _linha(db_conn, lancamento) == ("pendente", None, None)
    (evento,) = _eventos(db_conn)
    assert evento[:4] == ("asaas", credencial, "evt_1", "pay_1")
    assert evento[4].startswith("consulta de status falhou") and _CHAVE not in evento[4]


def test_aviso_de_uma_conta_nao_mexe_em_lancamento_de_outra(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    da_pf = _credencial(db_conn, adm, "w-pf", "pf")
    pj = db_conn.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'CLÍNICA')",
        (adm,),
    ).lastrowid
    empresa = repo.criar_empresa({"nome": "Asaas PJ", "provedor": "asaas"}, db_conn)
    dados = {"empresa_id": empresa, "usuario_id": adm, "titular_tipo": "pj", "pessoa_juridica_id": pj}
    da_pj = repo.criar_credencial(dados | {"api_key_cifrada": _cifrar(_CHAVE), "webhook_id_publico": "w-pj"}, db_conn)
    repo.gravar_token_webhook_credencial(da_pj, _cifrar(_TOKEN), db_conn)
    db_conn.commit()
    lancamento = _lancamento(db_conn, da_pj)
    consultas = _asaas(monkeypatch)

    resp = _aviso(client, publico="w-pf")

    assert resp.status_code == 200 and consultas == []
    assert _linha(db_conn, lancamento) == ("pendente", None, None)
    assert _eventos(db_conn) == [("asaas", da_pf, "evt_1", "pay_1", "sem transacao correspondente", 1)]

    assert _aviso(client, publico="w-pj").status_code == 200
    assert _linha(db_conn, lancamento) == ("pago", "pix", "RECEIVED")


def test_estorno_so_fica_registrado(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial)
    _asaas(monkeypatch, "REFUNDED", "PIX")

    assert _aviso(client).status_code == 200
    assert _linha(db_conn, lancamento) == ("pendente", None, "REFUNDED")
    assert _eventos(db_conn)[0][4] == "CONFERIR: estorno ou contestação no Asaas (REFUNDED)"


def test_evento_sem_cobranca_fica_registrado_sem_consulta(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    consultas = _asaas(monkeypatch)

    resp = _aviso(client, corpo={"id": "evt_9", "event": "OUTRO"})

    assert resp.status_code == 200 and consultas == []
    assert _eventos(db_conn) == [("asaas", credencial, "evt_9", "?", "evento sem cobrança", 1)]


def test_cobranca_que_o_lancamento_ja_limpou_ainda_da_baixa(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    credencial = _credencial(db_conn, adm)
    lancamento = _lancamento(db_conn, credencial, cobranca="pay_2")
    repo.registrar_cobranca_anterior(lancamento, "asaas", "pay_1", adm, db_conn)
    db_conn.commit()
    _asaas(monkeypatch)

    assert _aviso(client).status_code == 200
    assert _linha(db_conn, lancamento)[0] == "pago"
    anterior = repo.buscar_cobranca_anterior("asaas", "pay_1", db_conn)
    assert (anterior["resultado"], anterior["gateway_status_bruto"]) == ("baixa_aplicada", "RECEIVED")


def test_aviso_de_remocao_depois_da_limpeza_atualiza_o_status_da_cobranca_anterior(client, db_conn, monkeypatch):
    # Item 22.18: "Limpar cobrança" guarda o status que o lançamento tinha; o aviso que chega depois o atualiza.
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    db_conn.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = NULL, gateway_cobranca_id = NULL WHERE id = ?", (lancamento,)
    )
    repo.registrar_cobranca_anterior(lancamento, "asaas", "pay_1", adm, db_conn, gateway_status_bruto="PENDING")
    db_conn.commit()
    _asaas(monkeypatch, status="DELETED")
    corpo = {"id": "evt_1", "event": "PAYMENT_DELETED", "payment": {"id": "pay_1", "status": "PENDING"}}

    assert _aviso(client, corpo=corpo).status_code == 200

    anterior = repo.buscar_cobranca_anterior("asaas", "pay_1", db_conn)
    assert (anterior["gateway_status_bruto"], anterior["resultado"]) == ("DELETED", None)
    assert _linha(db_conn, lancamento)[0] == "pendente"


def test_credencial_sem_chave_legivel_responde_igual_ao_endereco_desconhecido(client, db_conn, caplog):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm, chave="nao-e-um-valor-cifrado"))

    with caplog.at_level(logging.WARNING, logger="app.services.pagamentos_webhook"):
        resp = _aviso(client)
    desconhecido = _aviso(client, publico="w-nao-existe")

    assert (resp.status_code, resp.json()) == (401, {"status": "erro", "erro": "token_invalido"})
    assert (desconhecido.status_code, desconhecido.json()) == (resp.status_code, resp.json())
    assert "chave ou token ilegível" in caplog.text
    assert "nao-e-um-valor-cifrado" not in caplog.text
    assert _eventos(db_conn) == [] and _linha(db_conn, lancamento) == ("pendente", None, None)


# ── tratamento do pagamento: casos que só o teste do webhook antigo cobria (item 22.7) ──


def _com_agendamento(db, adm, lancamento):
    pessoa = db.execute("SELECT pessoa_id FROM transacoes_financeiras WHERE id = ?", (lancamento,)).fetchone()[0]
    db.execute("INSERT INTO profissional (usuario_id, ocupacao, percentual_comissao) VALUES (?, 'Dent', 30)", (adm,))
    paciente = db.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa,)).lastrowid
    servico = db.execute(
        "INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('S1', 'Limpeza', 100)"
    ).lastrowid
    agendamento = db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo) "
        "VALUES (?, ?, '2026-07-01T10:00:00', '2026-07-01T10:30:00', 'concluido', 'atendimento')",
        (adm, paciente),
    ).lastrowid
    db.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, ?, 1, 100)",
        (agendamento, servico),
    )
    db.execute(
        "INSERT INTO transacao_agendamentos (transacao_id, agendamento_id) VALUES (?, ?)", (lancamento, agendamento)
    )
    db.commit()


def _limpar(db, lancamento, adm, cobranca="pay_1"):
    db.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = NULL, gateway_cobranca_id = NULL, "
        "gateway_status_bruto = NULL WHERE id = ?",
        (lancamento,),
    )
    repo.registrar_cobranca_anterior(lancamento, "asaas", cobranca, adm, db)
    db.commit()


def _comissoes(db, lancamento):
    return db.execute(
        "SELECT COUNT(*) FROM transacoes_financeiras WHERE tipo = 'despesa' AND transacao_origem_id = ?",
        (lancamento,),
    ).fetchone()[0]


def _baixas_pelo_webhook(db, lancamento):
    return db.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'transacao_financeira' AND entidade_id = ? "
        "AND acao = 'UPDATE' AND origem = 'webhook'",
        (lancamento,),
    ).fetchone()[0]


def _ultimo_erro(db):
    return db.execute("SELECT erro FROM pagamento_webhook_eventos ORDER BY id DESC LIMIT 1").fetchone()[0]


def test_dois_eventos_do_mesmo_pagamento_dao_uma_baixa_e_uma_comissao(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _com_agendamento(db_conn, adm, lancamento)
    _asaas(monkeypatch)

    respostas = [_aviso(client, evento="evt_1"), _aviso(client, evento="evt_2")]

    assert [r.status_code for r in respostas] == [200, 200]
    assert _linha(db_conn, lancamento) == ("pago", "pix", "RECEIVED")
    assert (_comissoes(db_conn, lancamento), _baixas_pelo_webhook(db_conn, lancamento)) == (1, 1)
    assert _ultimo_erro(db_conn) == "baixa ignorada (idempotente): lançamento já pago"


def test_cobranca_limpa_com_lancamento_ja_baixado_so_registra_o_aviso(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _limpar(db_conn, lancamento, adm)
    db_conn.execute(
        "UPDATE transacoes_financeiras SET status = 'pago', data_pagamento = '2026-09-01', "
        "forma_pagamento = 'dinheiro' WHERE id = ?",
        (lancamento,),
    )
    db_conn.commit()
    _asaas(monkeypatch)

    assert _aviso(client).status_code == 200
    assert repo.buscar_cobranca_anterior("asaas", "pay_1", db_conn)["resultado"] == "conferir"
    assert _ultimo_erro(db_conn).startswith("CONFERIR:")
    assert _baixas_pelo_webhook(db_conn, lancamento) == 0


def test_evento_novo_na_cobranca_limpa_nao_repete_a_baixa(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _com_agendamento(db_conn, adm, lancamento)
    _limpar(db_conn, lancamento, adm)
    _asaas(monkeypatch)

    _aviso(client, evento="evt_1")
    _aviso(client, evento="evt_2")

    assert _comissoes(db_conn, lancamento) == 1
    assert repo.buscar_cobranca_anterior("asaas", "pay_1", db_conn)["resultado"] == "baixa_aplicada"
    assert "idempotente" in _ultimo_erro(db_conn)


def test_pago_na_cobranca_atual_depois_da_baixa_pela_anterior_registra_o_aviso(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _limpar(db_conn, lancamento, adm)
    db_conn.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_cobranca_id = 'pay_2' WHERE id = ?",
        (lancamento,),
    )
    db_conn.commit()
    _asaas(monkeypatch)

    _aviso(client, evento="evt_1", cobranca="pay_1")
    resp = _aviso(client, evento="evt_2", cobranca="pay_2")

    assert resp.status_code == 200
    assert _linha(db_conn, lancamento)[0] == "pago"
    assert _ultimo_erro(db_conn).startswith("CONFERIR:")


def test_cobranca_limpa_durante_a_consulta_da_baixa_pela_anterior(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _asaas(monkeypatch)
    consultar = AsaasGateway.consultar_status

    async def limpar_e_consultar(self, cobranca_id):
        _limpar(db_conn, lancamento, adm, cobranca_id)
        return await consultar(self, cobranca_id)

    monkeypatch.setattr(AsaasGateway, "consultar_status", limpar_e_consultar)

    assert _aviso(client).status_code == 200
    assert _linha(db_conn, lancamento) == ("pago", "pix", None)
    assert repo.buscar_cobranca_anterior("asaas", "pay_1", db_conn)["resultado"] == "baixa_aplicada"


def test_aviso_grava_so_em_transacao_explicita(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _com_agendamento(db_conn, adm, lancamento)
    _asaas(monkeypatch)
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    resp = _aviso(client)

    db_conn.set_trace_callback(None)
    assert resp.status_code == 200
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


def test_forma_de_pagamento_fora_da_lista_grava_outros(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _asaas(monkeypatch, "RECEIVED", "UNDEFINED")

    assert _aviso(client).status_code == 200
    assert _linha(db_conn, lancamento) == ("pago", "outros", "RECEIVED")


# ── item 25.3: estorno feito no Asaas e depois no sistema ───────────────────


def test_recebimento_estornado_no_asaas_e_aqui_pode_ser_cancelado(client, db_conn, monkeypatch):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    lancamento = _lancamento(db_conn, _credencial(db_conn, adm))
    _asaas(monkeypatch)
    _aviso(client)
    _asaas(monkeypatch, "REFUNDED")
    _aviso(client, evento="evt_2")
    assert _linha(db_conn, lancamento) == ("pago", "pix", "REFUNDED")
    svc_financeiro.estornar(lancamento, db_conn, adm, "administrador")
    svc_financeiro.cancelar(lancamento, db_conn, adm)
    assert _linha(db_conn, lancamento)[0] == "cancelado"
