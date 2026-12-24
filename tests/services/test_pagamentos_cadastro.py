import json
import logging

import httpx
import pytest
from cryptography.fernet import Fernet

from app.repositories import pagamentos as repo
from app.services.pagamentos import crypto
from app.services.pagamentos.exceptions import GatewayIndisponivelError
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.settings import settings
from tests.conftest import criar_usuario_com_papel
from tests.services.concorrencia import outro_pedido_na_leitura

_BASE = "https://clinica.example"


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    monkeypatch.setattr(settings, "pagamentos_fernet_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "public_base_url", _BASE)


def _svc():
    from app.services import pagamentos_cadastro

    return pagamentos_cadastro


def _adm(db):
    return criar_usuario_com_papel(db, "administrador", "adm@t.com")


def _pj(db, usuario_id, cnpj="11222333000181", ativo=1):
    pj = db.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia, ativo) VALUES (?, ?, 'CLÍNICA SOL', ?)",
        (usuario_id, cnpj, ativo),
    ).lastrowid
    db.commit()
    return pj


def _empresa(db, adm, nome="Asaas"):
    return _svc().criar_empresa(adm, {"nome": nome, "provedor": "asaas"}, db)


def _credencial(db, adm, empresa, titular_tipo="pf", pj=None, ambiente="sandbox"):
    dados = {
        "empresa_id": empresa,
        "titular_tipo": titular_tipo,
        "pessoa_juridica_id": pj,
        "api_key": "chave-secreta-1",
        "ambiente": ambiente,
    }
    return _svc().criar_credencial(adm, dados, db)


def _asaas(monkeypatch, respostas=None):
    from app.services.pagamentos.asaas import AsaasGateway

    pedidos = []
    respostas = respostas or {
        ("GET", "/v3/webhooks"): (200, {"data": []}),
        ("POST", "/v3/webhooks"): (200, {"id": "wh_1"}),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        corpo = json.loads(request.content) if request.content else None
        pedidos.append((request.method, request.url.path, corpo, request.headers.get("access_token")))
        status, dados = respostas[(request.method, request.url.path)]
        return httpx.Response(status, json=dados)

    def fabrica(credencial):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://asaas.test")
        return AsaasGateway(api_key=credencial["api_key"], ambiente=credencial["ambiente"], client=client)

    monkeypatch.setattr(_svc(), "obter_gateway_da_credencial", fabrica)
    return pedidos


def _auditoria(db, entidade):
    linhas = db.execute("SELECT acao FROM log_auditoria WHERE entidade = ? ORDER BY id", (entidade,)).fetchall()
    return [linha["acao"] for linha in linhas]


def test_empresa_so_o_administrador_cadastra(db_conn):
    colaborador = criar_usuario_com_papel(db_conn, "colaborador", "col@t.com")

    with pytest.raises(AcessoNegadoError):
        _svc().criar_empresa(colaborador, {"nome": "Asaas", "provedor": "asaas"}, db_conn)
    assert repo.listar_empresas_ativas(db_conn) == []


def test_empresa_criada_com_dados_limpos_e_auditoria(db_conn):
    adm = _adm(db_conn)
    dados = {"nome": "  Asaas   Pagamentos ", "provedor": "asaas", "cnpj": "19.540.550/0001-21", "site": " "}

    empresa = _svc().buscar_empresa(_svc().criar_empresa(adm, dados, db_conn), db_conn)

    assert (empresa["nome"], empresa["cnpj"], empresa["site"], empresa["ativo"]) == (
        "Asaas Pagamentos",
        "19540550000121",
        None,
        1,
    )
    assert _auditoria(db_conn, "pagamento_empresas") == ["CREATE"]


@pytest.mark.parametrize(
    "dados",
    [
        {"nome": " ", "provedor": "asaas"},
        {"nome": "Asaas", "provedor": "sumup"},
        {"nome": "Asaas", "provedor": "asaas", "cnpj": "123"},
    ],
)
def test_empresa_com_dado_invalido_e_recusada(db_conn, dados):
    adm = _adm(db_conn)

    with pytest.raises(ValueError):
        _svc().criar_empresa(adm, dados, db_conn)
    assert repo.listar_empresas_ativas(db_conn) == []


def test_editar_empresa_desativada_nao_religa(db_conn):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    _svc().desativar_empresa(empresa, adm, db_conn)

    _svc().atualizar_empresa(empresa, adm, {"nome": "Asaas IP"}, db_conn)

    atual = _svc().buscar_empresa(empresa, db_conn)
    assert (atual["nome"], atual["ativo"]) == ("Asaas IP", 0)
    with pytest.raises(RegistroNaoEncontradoError):
        _svc().atualizar_empresa(empresa + 99, adm, {"nome": "X"}, db_conn)


async def test_empresa_com_credencial_ativa_nao_e_desativada(db_conn, monkeypatch):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    credencial = _credencial(db_conn, adm, empresa)
    _asaas(monkeypatch)
    await _svc().ativar_credencial(credencial, adm, db_conn)

    with pytest.raises(AcaoNaoPermitidaError, match="credencial ativa"):
        _svc().desativar_empresa(empresa, adm, db_conn)
    assert _svc().buscar_empresa(empresa, db_conn)["ativo"] == 1

    _svc().desativar_credencial(credencial, adm, db_conn)
    _svc().desativar_empresa(empresa, adm, db_conn)
    assert _svc().buscar_empresa(empresa, db_conn)["ativo"] == 0
    _svc().reativar_empresa(empresa, adm, db_conn)
    assert _svc().buscar_empresa(empresa, db_conn)["ativo"] == 1


def test_credencial_nasce_inativa_com_a_chave_cifrada(db_conn):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))

    linha = repo.buscar_credencial(credencial, db_conn)
    assert (linha["ativo"], linha["titular_tipo"], linha["pessoa_juridica_id"], linha["ambiente"]) == (
        0,
        "pf",
        None,
        "sandbox",
    )
    assert "chave-secreta-1" not in linha["api_key_cifrada"]
    assert crypto.decifrar(linha["api_key_cifrada"].encode()).decode() == "chave-secreta-1"
    assert len(linha["webhook_id_publico"]) >= 32
    assert linha["webhook_token_cifrado"] is None
    assert _auditoria(db_conn, "pagamento_credenciais") == ["CREATE"]


def test_credencial_pj_so_com_empresa_ativa_do_proprio_administrador(db_conn):
    adm = _adm(db_conn)
    outro = criar_usuario_com_papel(db_conn, "colaborador", "outro@t.com")
    empresa = _empresa(db_conn, adm)
    pj_do_outro = _pj(db_conn, outro, "11222333000181")
    pj_inativa = _pj(db_conn, adm, "22333444000181", ativo=0)
    pj_propria = _pj(db_conn, adm, "33444555000181")

    for pj in (pj_do_outro, pj_inativa, None):
        with pytest.raises(AcaoNaoPermitidaError, match="pessoa jurídica"):
            _credencial(db_conn, adm, empresa, "pj", pj)
    assert repo.listar_credenciais_do_usuario(adm, db_conn) == []

    credencial = _credencial(db_conn, adm, empresa, "pj", pj_propria)
    assert repo.buscar_credencial(credencial, db_conn)["pessoa_juridica_id"] == pj_propria
    resumo = _svc().listar_credenciais(adm, db_conn)[0]
    assert (resumo["titular_nome"], resumo["webhook_registrado"]) == ("CLÍNICA SOL", False)
    assert not {"api_key", "api_key_cifrada", "webhook_token", "webhook_token_cifrado"} & set(resumo)


def test_credencial_recusada_sem_empresa_ativa_chave_ou_ambiente(db_conn):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    inativa = _empresa(db_conn, adm, "Outra")
    _svc().desativar_empresa(inativa, adm, db_conn)
    base = {"empresa_id": empresa, "titular_tipo": "pf", "api_key": "k", "ambiente": "producao"}

    with pytest.raises(RegistroNaoEncontradoError):
        _svc().criar_credencial(adm, {**base, "empresa_id": 999}, db_conn)
    with pytest.raises(AcaoNaoPermitidaError, match="inativa"):
        _svc().criar_credencial(adm, {**base, "empresa_id": inativa}, db_conn)
    for invalido in ({"api_key": "  "}, {"ambiente": "homologacao"}, {"titular_tipo": "mei"}):
        with pytest.raises(ValueError):
            _svc().criar_credencial(adm, {**base, **invalido}, db_conn)
    assert repo.listar_credenciais_do_usuario(adm, db_conn) == []


async def test_ativar_registra_o_webhook_e_guarda_o_token_cifrado(db_conn, monkeypatch):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    antiga = _credencial(db_conn, adm, empresa)
    nova = _credencial(db_conn, adm, empresa)
    pedidos = _asaas(monkeypatch)

    await _svc().ativar_credencial(antiga, adm, db_conn)
    await _svc().ativar_credencial(nova, adm, db_conn)

    linha = repo.buscar_credencial(nova, db_conn)
    corpo = pedidos[-1][2]
    assert (pedidos[-1][0], pedidos[-1][1], pedidos[-1][3]) == ("POST", "/v3/webhooks", "chave-secreta-1")
    assert corpo["url"] == f"{_BASE}/api/v1/webhooks/pagamentos/asaas/{linha['webhook_id_publico']}"
    assert corpo["email"] == "adm@t.com"
    assert len(corpo["authToken"]) >= 32 and " " not in corpo["authToken"]
    assert corpo["authToken"] not in linha["webhook_token_cifrado"]
    assert crypto.decifrar(linha["webhook_token_cifrado"].encode()).decode() == corpo["authToken"]
    assert (linha["gateway_webhook_id"], linha["ativo"]) == ("wh_1", 1)
    assert repo.buscar_credencial(antiga, db_conn)["ativo"] == 0
    assert repo.buscar_credencial_ativa(adm, "pf", db_conn)["id"] == nova
    assert _svc().listar_credenciais(adm, db_conn)[1]["webhook_registrado"] is True


async def test_ativar_credencial_que_nao_existe_ou_de_outro_usuario_nao_chama_o_asaas(db_conn, monkeypatch):
    adm = _adm(db_conn)
    outro = criar_usuario_com_papel(db_conn, "colaborador", "outro@t.com")
    dados = {"empresa_id": _empresa(db_conn, adm), "usuario_id": outro, "titular_tipo": "pf"}
    do_outro = repo.criar_credencial(dados | {"api_key_cifrada": "cif", "webhook_id_publico": "w-outro"}, db_conn)
    db_conn.commit()
    pedidos = _asaas(monkeypatch)

    for credencial, recusa_esperada in ((999, RegistroNaoEncontradoError), (do_outro, AcessoNegadoError)):
        with pytest.raises(ValueError) as recusa:
            await _svc().ativar_credencial(credencial, adm, db_conn)
        assert type(recusa.value) is recusa_esperada
    assert pedidos == []
    assert repo.buscar_credencial(do_outro, db_conn)["ativo"] == 0


async def test_credencial_de_outro_usuario_e_acesso_negado_e_nada_muda(db_conn):
    adm = _adm(db_conn)
    outro = criar_usuario_com_papel(db_conn, "colaborador", "outro@t.com")
    dados = {"empresa_id": _empresa(db_conn, adm), "usuario_id": outro, "titular_tipo": "pf"}
    do_outro = repo.criar_credencial(dados | {"api_key_cifrada": "cif", "webhook_id_publico": "w-outro"}, db_conn)
    db_conn.commit()
    antes = dict(repo.buscar_credencial(do_outro, db_conn))
    acoes = (
        lambda: _svc().buscar_credencial(do_outro, adm, db_conn),
        lambda: _svc().desativar_credencial(do_outro, adm, db_conn),
    )

    for acao in acoes:
        with pytest.raises(ValueError) as recusa:
            acao()
        assert type(recusa.value) is AcessoNegadoError
        assert str(recusa.value) == "Esta credencial é de outro usuário."
    with pytest.raises(AcessoNegadoError, match="Esta credencial é de outro usuário."):
        await _svc().trocar_chave(do_outro, adm, {"api_key": "chave-secreta-2"}, db_conn)
    assert dict(repo.buscar_credencial(do_outro, db_conn)) == antes
    with pytest.raises(RegistroNaoEncontradoError):
        _svc().buscar_credencial(999, adm, db_conn)


async def test_ativar_recusa_empresa_inativa_pj_desativada_e_sistema_sem_endereco(db_conn, monkeypatch):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    pj = _pj(db_conn, adm)
    da_pj = _credencial(db_conn, adm, empresa, "pj", pj)
    da_pf = _credencial(db_conn, adm, empresa)
    pedidos = _asaas(monkeypatch)

    db_conn.execute("UPDATE pessoas_juridicas SET ativo = 0 WHERE id = ?", (pj,))
    db_conn.commit()
    with pytest.raises(AcaoNaoPermitidaError, match="pessoa jurídica"):
        await _svc().ativar_credencial(da_pj, adm, db_conn)

    monkeypatch.setattr(settings, "public_base_url", "")
    with pytest.raises(ValueError, match="QUION_PUBLIC_BASE_URL"):
        await _svc().ativar_credencial(da_pf, adm, db_conn)

    monkeypatch.setattr(settings, "public_base_url", _BASE)
    _svc().desativar_empresa(empresa, adm, db_conn)
    with pytest.raises(AcaoNaoPermitidaError, match="inativa"):
        await _svc().ativar_credencial(da_pf, adm, db_conn)

    assert pedidos == []
    assert [c["ativo"] for c in repo.listar_credenciais_do_usuario(adm, db_conn)] == [0, 0]


async def test_falha_do_asaas_deixa_a_credencial_inativa_e_a_nova_tentativa_usa_o_mesmo_token(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _asaas(monkeypatch, {("GET", "/v3/webhooks"): (401, {})})

    with pytest.raises(GatewayIndisponivelError, match="recusou a chave"):
        await _svc().ativar_credencial(credencial, adm, db_conn)

    linha = repo.buscar_credencial(credencial, db_conn)
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (0, None)
    assert linha["webhook_token_cifrado"] is not None
    guardado = crypto.decifrar(linha["webhook_token_cifrado"].encode()).decode()
    assert len(guardado) >= 32
    assert _svc().listar_credenciais(adm, db_conn)[0]["webhook_registrado"] is False

    pedidos = _asaas(monkeypatch)
    await _svc().ativar_credencial(credencial, adm, db_conn)

    linha = repo.buscar_credencial(credencial, db_conn)
    assert pedidos[-1][2]["authToken"] == guardado
    assert crypto.decifrar(linha["webhook_token_cifrado"].encode()).decode() == guardado
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (1, "wh_1")


async def test_ativar_de_novo_reusa_o_token_ja_gravado(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    pedidos = _asaas(monkeypatch)

    await _svc().ativar_credencial(credencial, adm, db_conn)
    cifrado = repo.buscar_credencial(credencial, db_conn)["webhook_token_cifrado"]
    _svc().desativar_credencial(credencial, adm, db_conn)
    await _svc().ativar_credencial(credencial, adm, db_conn)

    tokens = [corpo["authToken"] for metodo, _, corpo, _ in pedidos if metodo == "POST"]
    assert len(tokens) == 2 and tokens[0] == tokens[1]
    linha = repo.buscar_credencial(credencial, db_conn)
    assert (linha["webhook_token_cifrado"], linha["ativo"]) == (cifrado, 1)


async def test_banco_travado_depois_de_registrar_o_webhook_avisa_e_pede_para_ativar_de_novo(
    db_conn_wal, travar_banco, monkeypatch, caplog
):
    adm = _adm(db_conn_wal)
    credencial = _credencial(db_conn_wal, adm, _empresa(db_conn_wal, adm))
    pedidos = _asaas(monkeypatch)
    fabrica = _svc().obter_gateway_da_credencial

    def fabrica_que_trava(dados):
        gateway = fabrica(dados)
        registrar = gateway.registrar_webhook

        async def registrar_e_travar(url, token, email):
            webhook_id = await registrar(url, token, email)
            travar_banco()
            return webhook_id

        gateway.registrar_webhook = registrar_e_travar
        return gateway

    monkeypatch.setattr(_svc(), "obter_gateway_da_credencial", fabrica_que_trava)

    with caplog.at_level(logging.ERROR), pytest.raises(AcaoNaoPermitidaError, match="registrado no Asaas.*de novo"):
        await _svc().ativar_credencial(credencial, adm, db_conn_wal)

    linha = repo.buscar_credencial(credencial, db_conn_wal)
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (0, None)
    assert [metodo for metodo, _, _, _ in pedidos] == ["GET", "POST"]
    assert "webhook wh_1 foi registrado no Asaas e a ativação não foi gravada" in caplog.text
    assert pedidos[-1][2]["authToken"] not in caplog.text and "chave-secreta-1" not in caplog.text


async def test_trocar_a_chave_da_credencial_ativa_desliga_e_esquece_o_registro_do_webhook(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _asaas(monkeypatch)
    await _svc().ativar_credencial(credencial, adm, db_conn)
    antes = repo.buscar_credencial(credencial, db_conn)

    desligada = await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    depois = repo.buscar_credencial(credencial, db_conn)
    assert desligada is True
    assert crypto.decifrar(depois["api_key_cifrada"].encode()).decode() == "chave-secreta-2"
    campos = ("webhook_token_cifrado", "webhook_id_publico", "ambiente")
    assert [depois[c] for c in campos] == [antes[c] for c in campos]
    assert depois["webhook_token_cifrado"]
    assert (depois["ativo"], depois["gateway_webhook_id"]) == (0, None)
    assert _svc().listar_credenciais(adm, db_conn)[0]["webhook_registrado"] is False
    assert repo.buscar_credencial_ativa(adm, "pf", db_conn) is None
    assert await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-3"}, db_conn) is False
    with pytest.raises(ValueError, match="obrigatória"):
        await _svc().trocar_chave(credencial, adm, {"api_key": ""}, db_conn)


def _cobranca_em_aberto(db, credencial, cobranca="pay_1"):
    lancamento = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, gateway_nome, "
        "gateway_cobranca_id) VALUES ('receita', 1, 'Consulta', 100.0, '2026-12-30', 'asaas', ?)",
        (cobranca,),
    ).lastrowid
    repo.definir_emissor_transacao(lancamento, credencial, db)
    db.commit()
    return lancamento


def _chave_gravada(db, credencial):
    return crypto.decifrar(repo.buscar_credencial(credencial, db)["api_key_cifrada"].encode()).decode()


async def test_trocar_chave_com_cobranca_em_aberto_confere_a_conta_com_a_chave_nova(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _cobranca_em_aberto(db_conn, credencial, "pay_velha")
    _cobranca_em_aberto(db_conn, credencial, "pay_1")
    pedidos = _asaas(monkeypatch, {("GET", "/v3/payments/pay_1"): (200, {"id": "pay_1", "status": "PENDING"})})

    await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    assert pedidos == [("GET", "/v3/payments/pay_1", None, "chave-secreta-2")]
    assert _chave_gravada(db_conn, credencial) == "chave-secreta-2"


async def test_trocar_chave_por_a_de_outra_conta_e_recusado_com_cobranca_em_aberto(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _cobranca_em_aberto(db_conn, credencial)
    antes = dict(repo.buscar_credencial(credencial, db_conn))
    _asaas(monkeypatch, {("GET", "/v3/payments/pay_1"): (404, {})})

    with pytest.raises(AcaoNaoPermitidaError, match="A chave informada é de outra conta do Asaas") as recusa:
        await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    assert "crie uma credencial nova" in str(recusa.value)
    assert dict(repo.buscar_credencial(credencial, db_conn)) == antes
    assert _auditoria(db_conn, "pagamento_credenciais") == ["CREATE"]


@pytest.mark.parametrize("resposta", [(401, {}), (403, {}), (500, {})])
async def test_trocar_chave_que_o_asaas_nao_deixa_conferir_nao_troca(db_conn, monkeypatch, resposta):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _cobranca_em_aberto(db_conn, credencial)
    _asaas(monkeypatch, {("GET", "/v3/payments/pay_1"): resposta})

    with pytest.raises(GatewayIndisponivelError, match="Não foi possível conferir a chave nova no Asaas") as falha:
        await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    assert "chave-secreta-2" not in str(falha.value)
    assert _chave_gravada(db_conn, credencial) == "chave-secreta-1"


async def test_trocar_chave_sem_cobranca_em_aberto_nao_consulta_o_asaas(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    paga = _cobranca_em_aberto(db_conn, credencial, "pay_paga")
    db_conn.execute(
        "UPDATE transacoes_financeiras SET status = 'pago', data_pagamento = '2026-12-01' WHERE id = ?", (paga,)
    )
    db_conn.commit()
    pedidos = _asaas(monkeypatch, {})

    await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    assert pedidos == []
    assert _chave_gravada(db_conn, credencial) == "chave-secreta-2"


async def test_trocar_chave_recusa_quando_surge_cobranca_durante_a_conferencia(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _asaas(monkeypatch, {})
    sql = (
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, "
        "gateway_cobranca_id, pagamento_credencial_id) VALUES ('receita', 1, 'Consulta', 1, '2026-12-30', 'pay_9', ?)"
    )
    outro_pedido_na_leitura(monkeypatch, repo, "buscar_cobranca_em_aberto_da_credencial", db_conn, sql, (credencial,))

    with pytest.raises(AcaoNaoPermitidaError, match="O cadastro foi alterado enquanto você trabalhava."):
        await _svc().trocar_chave(credencial, adm, {"api_key": "chave-secreta-2"}, db_conn)

    assert _chave_gravada(db_conn, credencial) == "chave-secreta-1"


def test_emissores_ativos_sao_os_do_administrador_com_o_nome_do_titular(db_conn):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    pj = _pj(db_conn, adm)
    da_pf = _credencial(db_conn, adm, empresa)
    da_pj = _credencial(db_conn, adm, empresa, titular_tipo="pj", pj=pj)
    assert _svc().emissores_ativos(db_conn) == {}
    repo.ativar_credencial(da_pf, db_conn)
    repo.ativar_credencial(da_pj, db_conn)
    db_conn.commit()

    emissores = _svc().emissores_ativos(db_conn)

    assert [(tipo, e["id"], e["titular_nome"], e["api_key"]) for tipo, e in emissores.items()] == [
        ("pf", da_pf, "Usuario administrador", "chave-secreta-1"),
        ("pj", da_pj, "CLÍNICA SOL", "chave-secreta-1"),
    ]
    db_conn.execute("UPDATE pessoas_juridicas SET ativo = 0 WHERE id = ?", (pj,))
    db_conn.commit()
    assert list(_svc().emissores_ativos(db_conn)) == ["pf"]
    repo.definir_empresa_ativa(empresa, False, db_conn)
    db_conn.commit()
    assert _svc().emissores_ativos(db_conn) == {}


# Item 1.41 do painel Achados de Uso: chave que não decifra (chave Fernet trocada) não emite e aparece na lista.
def test_credencial_com_chave_ilegivel_nao_emite_e_aparece_na_lista(db_conn):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    legivel = _credencial(db_conn, adm, empresa)
    ilegivel = _credencial(db_conn, adm, empresa, titular_tipo="pj", pj=_pj(db_conn, adm))
    repo.ativar_credencial(legivel, db_conn)
    repo.ativar_credencial(ilegivel, db_conn)
    db_conn.execute("UPDATE pagamento_credenciais SET api_key_cifrada = 'nao-decifra' WHERE id = ?", (ilegivel,))
    db_conn.commit()

    assert list(_svc().emissores_ativos(db_conn)) == ["pf"]
    lista = _svc().listar_credenciais(adm, db_conn)
    assert [(c["id"], c.get("chave_ilegivel")) for c in lista] == [(legivel, False), (ilegivel, True)]


async def test_chave_com_prefixo_de_outro_ambiente_e_recusada_ao_criar_e_ao_trocar(db_conn):
    adm = _adm(db_conn)
    empresa = _empresa(db_conn, adm)
    base = {"empresa_id": empresa, "titular_tipo": "pf"}

    with pytest.raises(ValueError, match="ambiente de teste e a credencial é do ambiente de produção"):
        _svc().criar_credencial(adm, {**base, "ambiente": "producao", "api_key": "$aact_hmlg_abc"}, db_conn)
    with pytest.raises(ValueError, match="ambiente de produção e a credencial é do ambiente de teste"):
        _svc().criar_credencial(adm, {**base, "ambiente": "sandbox", "api_key": "$aact_prod_abc"}, db_conn)
    assert repo.listar_credenciais_do_usuario(adm, db_conn) == []

    credencial = _svc().criar_credencial(adm, {**base, "ambiente": "sandbox", "api_key": "$aact_hmlg_abc"}, db_conn)
    antes = dict(repo.buscar_credencial(credencial, db_conn))
    with pytest.raises(ValueError, match="ambiente de produção"):
        await _svc().trocar_chave(credencial, adm, {"api_key": "$aact_prod_xyz"}, db_conn)
    assert dict(repo.buscar_credencial(credencial, db_conn)) == antes

    await _svc().trocar_chave(credencial, adm, {"api_key": "$aact_hmlg_xyz"}, db_conn)
    cifrada = repo.buscar_credencial(credencial, db_conn)["api_key_cifrada"]
    assert crypto.decifrar(cifrada.encode()).decode() == "$aact_hmlg_xyz"


async def test_desativar_credencial_mantem_o_webhook_gravado(db_conn, monkeypatch):
    adm = _adm(db_conn)
    credencial = _credencial(db_conn, adm, _empresa(db_conn, adm))
    _asaas(monkeypatch)
    await _svc().ativar_credencial(credencial, adm, db_conn)

    _svc().desativar_credencial(credencial, adm, db_conn)

    linha = repo.buscar_credencial(credencial, db_conn)
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (0, "wh_1")
    assert linha["webhook_token_cifrado"]
    assert _auditoria(db_conn, "pagamento_credenciais") == ["CREATE", "UPDATE", "UPDATE", "UPDATE"]
