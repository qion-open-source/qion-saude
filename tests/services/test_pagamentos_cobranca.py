import json
import logging
import sqlite3
from datetime import datetime

import pytest
from cryptography.fernet import Fernet

from app.repositories import pagamentos as repo
from app.services import pagamentos_cobranca as svc
from app.services.email.exceptions import CredencialAusenteError as EmailSemCredencialError
from app.services.email.exceptions import EmailGatewayIndisponivelError
from app.services.pagamentos import crypto
from app.services.pagamentos.exceptions import CredencialAusenteError, GatewayIndisponivelError
from app.settings import settings
from tests.conftest import criar_usuario_com_papel
from tests.services.concorrencia import outro_pedido_na_leitura

_BASE = "https://clinica.example"
_CPF = "11144477735"
_TPL_COBRANCA = json.dumps(
    [
        {"type": "BODY", "text": "Olá {{1}}, cobrança de {{2}} com vencimento {{3}}."},
        {
            "type": "BUTTONS",
            "buttons": [{"type": "URL", "text": "Pagar", "url": "https://q.example/pagamentos/r/{{1}}"}],
        },
    ]
)
_TPL_COBRANCA_NOVO = json.dumps([{"type": "BODY", "text": "Oi {{1}}, valor {{2}}, vence {{3}}."}])
_PENDENTE = {"status": "PENDING", "gateway_status_bruto": "PENDING", "forma_pagamento": None}
_PAGA = {"status": "PAID", "gateway_status_bruto": "RECEIVED", "forma_pagamento": "pix"}


class _Asaas:
    nome = "asaas"

    def __init__(self):
        self.contas = []
        self.chamadas = []
        self.status = dict(_PENDENTE)
        self.falha_ao_cancelar = None

    async def garantir_cliente(self, pessoa):
        self.chamadas.append(("cliente", pessoa))
        return "cus_fake"

    async def gerar_cobranca(self, transacao, return_url=""):
        self.chamadas.append(("cobranca", transacao))
        return {
            "gateway_cobranca_id": "pay_fake",
            "gateway_link_pagamento": "https://asaas.test/i/fake",
            "gateway_status_bruto": "PENDING",
        }

    async def consultar_status(self, gateway_cobranca_id):
        self.chamadas.append(("status", gateway_cobranca_id))
        if isinstance(self.status, Exception):
            raise self.status
        return self.status

    async def cancelar_cobranca(self, gateway_cobranca_id):
        self.chamadas.append(("cancelar", gateway_cobranca_id))
        if self.falha_ao_cancelar:
            raise self.falha_ao_cancelar
        return True

    def feitas(self, nome):
        return [dado for chamada, dado in self.chamadas if chamada == nome]


class _Email:
    def __init__(self):
        self.enviados = []
        self.falha = None

    async def enviar(self, **campos):
        self.enviados.append(campos)
        if self.falha:
            raise self.falha
        return {"mensagem_id": "<msg-1@brevo>"}


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    monkeypatch.setattr(settings, "pagamentos_fernet_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "public_base_url", _BASE)
    # raising=False nos três nomes que nascem no serviço junto com estes testes (T7): a falha fica no corpo do teste.
    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 9, 10, 9, 0), raising=False)


@pytest.fixture
def asaas(monkeypatch):
    gateway = _Asaas()

    def fabrica(credencial):
        gateway.contas.append((credencial["id"], credencial["api_key"]))
        return gateway

    monkeypatch.setattr(svc, "obter_gateway_da_credencial", fabrica, raising=False)
    return gateway


@pytest.fixture
def email(monkeypatch):
    gateway = _Email()
    monkeypatch.setattr(svc, "obter_gateway_email", lambda conn: gateway, raising=False)
    return gateway


def _credencial(db, usuario, titular="pf", pj=None, chave="chave-pf", ativo=1):
    empresa = repo.criar_empresa({"nome": f"Asaas {titular} {chave}", "provedor": "asaas"}, db)
    dados = {"empresa_id": empresa, "usuario_id": usuario, "titular_tipo": titular, "pessoa_juridica_id": pj}
    dados |= {"api_key_cifrada": crypto.cifrar(chave.encode()).decode(), "webhook_id_publico": f"w-{chave}"}
    dados |= {"ambiente": "sandbox"}
    credencial = repo.criar_credencial(dados, db)
    if ativo:
        repo.ativar_credencial(credencial, db)
    db.commit()
    return credencial


def _pj(db, usuario, ativo=1):
    pj = db.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia, ativo) "
        "VALUES (?, '11222333000181', 'CLÍNICA SOL', ?)",
        (usuario, ativo),
    ).lastrowid
    db.commit()
    return pj


def _cenario_em(db_conn):
    adm = criar_usuario_com_papel(db_conn, "administrador", "adm@t.com")
    quem_clica = criar_usuario_com_papel(db_conn, "colaborador", "col@t.com")
    pagador = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) VALUES ('Ana Paciente', ?, 'ana@t.com', ?)",
        (_CPF, "+5511988887777"),
    ).lastrowid
    tx = db_conn.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, pessoa_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', 1, ?, 'Consulta de psiquiatria', 250.0, '2026-09-30')",
        (pagador,),
    ).lastrowid
    db_conn.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('m_cob', 'cobranca_tpl', 'pt_BR', 'UTILITY', 'APPROVED', ?, 'envio_cobranca')",
        (_TPL_COBRANCA,),
    )
    db_conn.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (?, '123', 'x')",
        (adm,),
    )
    db_conn.commit()
    credencial = _credencial(db_conn, adm)
    return {"transacao_id": tx, "usuario_id": quem_clica, "adm": adm, "pagador": pagador, "credencial": credencial}


@pytest.fixture
def cenario(db_conn):
    return _cenario_em(db_conn)


def _lancamento(db, transacao_id):
    return db.execute(
        "SELECT status, gateway_nome, gateway_cobranca_id, gateway_link_pagamento, gateway_link_token, "
        "gateway_status_bruto, pagamento_credencial_id, emissor_tipo, forma_pagamento "
        "FROM transacoes_financeiras WHERE id = ?",
        (transacao_id,),
    ).fetchone()


def _envios(db, transacao_id):
    return [
        (e["canal"], e["status"], e["detalhe"], e["mensagem_ref"])
        for e in repo.listar_cobranca_envios(transacao_id, db)
    ]


def _fila(db):
    return db.execute("SELECT * FROM mensagem_fila WHERE finalidade = 'envio_cobranca' ORDER BY id").fetchall()


async def _emitir(db, cenario, emissor_tipo=""):
    return await svc.emitir_cobranca(cenario["transacao_id"], emissor_tipo, cenario["usuario_id"], db)


async def _limpar(db, cenario):
    return await svc.limpar_cobranca(cenario["transacao_id"], cenario["usuario_id"], db)


# ── emissão pela conta do emissor, por todos os canais disponíveis (D11, D15, D18, D21 a D25) ──


async def test_emite_pela_conta_do_emissor_e_envia_pelos_dois_canais(db_conn, cenario, asaas, email):
    resultado = await _emitir(db_conn, cenario)

    assert resultado == {"whatsapp": "enfileirado", "email": "enviado"}
    assert asaas.contas == [(cenario["credencial"], "chave-pf")]
    pagador = {"id": cenario["pagador"], "nome": "Ana Paciente", "cpf": _CPF, "telefone": "+5511988887777"}
    assert asaas.feitas("cliente") == [pagador]
    assert asaas.feitas("cobranca") == [
        {
            "id": cenario["transacao_id"],
            "cliente_id": "cus_fake",
            "valor": 250.0,
            "vencimento": "2026-09-30",
            "descricao": f"Serviços — lançamento nº {cenario['transacao_id']}",
        }
    ]
    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["status"], tx["gateway_nome"], tx["gateway_cobranca_id"]) == ("pendente", "asaas", "pay_fake")
    assert (tx["gateway_link_pagamento"], tx["gateway_status_bruto"]) == ("https://asaas.test/i/fake", "PENDING")
    assert (tx["pagamento_credencial_id"], tx["emissor_tipo"]) == (cenario["credencial"], "pf")
    assert repo.buscar_cliente_gateway(cenario["pagador"], cenario["credencial"], db_conn) == "cus_fake"

    (msg,) = _fila(db_conn)
    assert (msg["tipo"], msg["template_nome"], msg["numero_destino"]) == ("template", "cobranca_tpl", "+5511988887777")
    componentes = json.loads(msg["template_params"])["componentes"]
    assert [p["text"] for p in componentes[0]["parameters"]] == ["Ana Paciente", "R$ 250,00", "30/09/2026"]
    assert componentes[1]["parameters"][0]["text"] == tx["gateway_link_token"]

    (enviado,) = email.enviados
    link = f"{_BASE}/pagamentos/r/{tx['gateway_link_token']}"
    assert (enviado["destinatario_email"], enviado["destinatario_nome"]) == ("ana@t.com", "Ana Paciente")
    assert enviado["remetente_nome"] == "Usuario administrador"
    assert enviado["assunto"] == "Cobrança de Usuario administrador: R$ 250,00"
    for corpo in (enviado["corpo_html"], enviado["corpo_texto"]):
        assert link in corpo and "R$ 250,00" in corpo and "30/09/2026" in corpo and "Ana Paciente" in corpo
        assert "psiquiatria" not in corpo
    assert f'<a href="{link}">' in enviado["corpo_html"]
    assert _envios(db_conn, cenario["transacao_id"]) == [
        ("whatsapp", "enfileirado", None, f"fila:{msg['id']}"),
        ("email", "enviado", None, "<msg-1@brevo>"),
    ]


async def test_auditoria_da_cobranca_e_de_cada_envio_com_quem_clicou(db_conn, cenario, asaas, email):
    await _emitir(db_conn, cenario)

    linhas = db_conn.execute(
        "SELECT usuario_id, acao, entidade, origem, dados_depois FROM log_auditoria "
        "WHERE entidade IN ('transacao_financeira', 'cobranca_envios', 'mensagem_fila') ORDER BY id"
    ).fetchall()
    assert [(linha["acao"], linha["entidade"]) for linha in linhas] == [
        ("UPDATE", "transacao_financeira"),
        ("CREATE", "mensagem_fila"),
        ("CREATE", "cobranca_envios"),
        ("CREATE", "cobranca_envios"),
    ]
    assert {linha["usuario_id"] for linha in linhas} == {cenario["usuario_id"]}
    assert linhas[0]["origem"] == "ui"
    do_email = json.loads(linhas[3]["dados_depois"])
    assert do_email == {
        "transacao_id": cenario["transacao_id"],
        "canal": "email",
        "status": "enviado",
        "mensagem_ref": "<msg-1@brevo>",
    }
    assert "chave-pf" not in "".join(linha["dados_depois"] or "" for linha in linhas)


async def test_vencimento_passado_vira_hoje_na_cobranca_e_nas_mensagens(db_conn, cenario, asaas, email, monkeypatch):
    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 10, 5, 8, 0))

    await _emitir(db_conn, cenario)

    assert asaas.feitas("cobranca")[0]["vencimento"] == "2026-10-05"
    componentes = json.loads(_fila(db_conn)[0]["template_params"])["componentes"]
    assert componentes[0]["parameters"][2]["text"] == "05/10/2026"
    assert "05/10/2026" in email.enviados[0]["corpo_texto"]


@pytest.mark.parametrize(
    ("sql", "motivo"),
    [
        ("UPDATE pessoas SET telefone = NULL WHERE cpf = '11144477735'", "o pagador não tem telefone"),
        (
            "UPDATE pessoas SET telefone = '123' WHERE cpf = '11144477735'",
            "o telefone do pagador não é um número válido para WhatsApp",
        ),
        (
            "DELETE FROM wapp_templates WHERE finalidade = 'envio_cobranca'",
            "não há modelo aprovado para a finalidade 'Envio de Cobrança via WhatsApp'",
        ),
        ("UPDATE usuario_whatsapp_config SET ativo = 0", "o WhatsApp não está configurado"),
    ],
    ids=["sem_telefone", "telefone_invalido", "sem_modelo", "sem_configuracao"],
)
async def test_sem_whatsapp_a_cobranca_sai_so_por_email(db_conn, cenario, asaas, email, sql, motivo):
    db_conn.execute(sql)
    db_conn.commit()

    resultado = await _emitir(db_conn, cenario)

    assert resultado == {"whatsapp": "indisponivel", "email": "enviado"}
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"
    assert _fila(db_conn) == []
    assert _envios(db_conn, cenario["transacao_id"]) == [
        ("whatsapp", "indisponivel", motivo, None),
        ("email", "enviado", None, "<msg-1@brevo>"),
    ]


async def test_pagador_sem_email_a_cobranca_sai_so_por_whatsapp(db_conn, cenario, asaas, email):
    db_conn.execute("UPDATE pessoas SET email = ' ' WHERE id = ?", (cenario["pagador"],))
    db_conn.commit()

    resultado = await _emitir(db_conn, cenario)

    assert resultado == {"whatsapp": "enfileirado", "email": "indisponivel"}
    assert email.enviados == []
    assert [e[:3] for e in _envios(db_conn, cenario["transacao_id"])] == [
        ("whatsapp", "enfileirado", None),
        ("email", "indisponivel", "o pagador não tem e-mail"),
    ]


async def test_sem_email_configurado_a_cobranca_sai_so_por_whatsapp(db_conn, cenario, asaas, monkeypatch):
    def sem_credencial(conn):
        raise EmailSemCredencialError("Nenhuma configuração de e-mail ativa.")

    monkeypatch.setattr(svc, "obter_gateway_email", sem_credencial)

    resultado = await _emitir(db_conn, cenario)

    assert resultado == {"whatsapp": "enfileirado", "email": "indisponivel"}
    assert _envios(db_conn, cenario["transacao_id"])[1][:3] == (
        "email",
        "indisponivel",
        "o e-mail não está configurado",
    )


async def test_sem_nenhum_canal_para_antes_de_criar_a_cobranca_no_asaas(db_conn, cenario, asaas, email):
    db_conn.execute("UPDATE pessoas SET telefone = NULL, email = NULL WHERE id = ?", (cenario["pagador"],))
    db_conn.commit()

    with pytest.raises(ValueError) as recusa:
        await _emitir(db_conn, cenario)

    esperado = "Não há canal para enviar a cobrança: o pagador não tem telefone e o pagador não tem e-mail."
    assert str(recusa.value) == esperado
    assert asaas.chamadas == []
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None
    assert _envios(db_conn, cenario["transacao_id"]) == []


@pytest.mark.parametrize("cpf", [None, "123", "11111111111"], ids=["vazio", "curto", "invalido"])
async def test_pagador_sem_cpf_valido_para_antes_do_asaas(db_conn, cenario, asaas, email, cpf):
    db_conn.execute("UPDATE pessoas SET cpf = ? WHERE id = ?", (cpf, cenario["pagador"]))
    db_conn.commit()

    with pytest.raises(ValueError, match="O pagador não tem um CPF válido no cadastro."):
        await _emitir(db_conn, cenario)

    assert asaas.chamadas == [] and email.enviados == []
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None


async def test_falha_do_email_nao_desfaz_a_cobranca_e_fica_registrada(db_conn, cenario, asaas, email, caplog):
    email.falha = EmailGatewayIndisponivelError("Brevo respondeu 401 ao enviar o e-mail: Key not found")

    with caplog.at_level(logging.WARNING):
        resultado = await _emitir(db_conn, cenario)

    assert resultado == {"whatsapp": "enfileirado", "email": "falhou"}
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"
    assert _envios(db_conn, cenario["transacao_id"])[1] == (
        "email",
        "falhou",
        "Brevo respondeu 401 ao enviar o e-mail: Key not found",
        None,
    )
    assert asaas.feitas("cancelar") == []
    assert "não saiu" in caplog.text


# ── escolha do emissor (D18) ────────────────────────────────────────────────


async def test_sem_credencial_ativa_a_emissao_fica_indisponivel(db_conn, cenario, asaas, email):
    repo.desativar_credencial(cenario["credencial"], db_conn)
    db_conn.commit()

    with pytest.raises(CredencialAusenteError, match="Nenhuma credencial de pagamento ativa"):
        await _emitir(db_conn, cenario)

    assert asaas.chamadas == []


async def test_com_duas_credenciais_o_emissor_e_escolhido_por_quem_emite(db_conn, cenario, asaas, email):
    da_pj = _credencial(db_conn, cenario["adm"], "pj", _pj(db_conn, cenario["adm"]), chave="chave-pj")

    for sem_escolha in ("", " ", "outro"):
        with pytest.raises(ValueError, match="Escolha o emissor da cobrança"):
            await _emitir(db_conn, cenario, sem_escolha)
    assert asaas.chamadas == []

    await _emitir(db_conn, cenario, "pj")

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert asaas.contas == [(da_pj, "chave-pj")]
    assert (tx["pagamento_credencial_id"], tx["emissor_tipo"]) == (da_pj, "pj")
    assert email.enviados[0]["remetente_nome"] == "CLÍNICA SOL"
    assert "CLÍNICA SOL enviou uma cobrança" in email.enviados[0]["corpo_texto"]


async def test_emissor_pedido_sem_credencial_ativa_e_recusado(db_conn, cenario, asaas, email):
    with pytest.raises(ValueError, match="Não há credencial de pagamento ativa de pessoa jurídica."):
        await _emitir(db_conn, cenario, "pj")

    assert asaas.chamadas == []


async def test_credencial_de_pessoa_juridica_desativada_nao_emite(db_conn, cenario, asaas, email):
    pj = _pj(db_conn, cenario["adm"])
    _credencial(db_conn, cenario["adm"], "pj", pj, chave="chave-pj")
    db_conn.execute("UPDATE pessoas_juridicas SET ativo = 0 WHERE id = ?", (pj,))
    db_conn.commit()

    with pytest.raises(ValueError, match="Não há credencial de pagamento ativa de pessoa jurídica."):
        await _emitir(db_conn, cenario, "pj")
    await _emitir(db_conn, cenario)

    assert _lancamento(db_conn, cenario["transacao_id"])["emissor_tipo"] == "pf"


async def test_nome_do_remetente_cabe_no_limite_da_brevo(db_conn, cenario, asaas, email):
    db_conn.execute("UPDATE pessoas SET nome_completo = ? WHERE email = 'adm@t.com'", ("N" * 90,))
    db_conn.commit()

    await _emitir(db_conn, cenario)

    assert email.enviados[0]["remetente_nome"] == "N" * 70


# ── recusas antes de qualquer chamada ───────────────────────────────────────


async def test_falha_sem_public_base_url(db_conn, cenario, asaas, email, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    with pytest.raises(ValueError, match="PUBLIC_BASE_URL"):
        await _emitir(db_conn, cenario)
    assert asaas.chamadas == []


@pytest.mark.parametrize(
    ("sql", "mensagem"),
    [
        ("UPDATE transacoes_financeiras SET status = 'pago', data_pagamento = '2026-09-01'", "pendentes"),
        ("UPDATE transacoes_financeiras SET tipo = 'despesa'", "receita"),
        ("UPDATE transacoes_financeiras SET pessoa_id = NULL", "pagador"),
        (
            "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_cobranca_id = 'pay_velha'",
            "Este lançamento já tem uma cobrança.",
        ),
    ],
    ids=["nao_pendente", "despesa", "sem_pagador", "ja_tem_cobranca"],
)
async def test_lancamento_que_nao_pode_receber_cobranca(db_conn, cenario, asaas, email, sql, mensagem):
    db_conn.execute(sql)
    db_conn.commit()

    with pytest.raises(ValueError, match=mensagem):
        await _emitir(db_conn, cenario)

    assert asaas.chamadas == [] and email.enviados == [] and _fila(db_conn) == []


# ── conferência dentro da transação, depois das chamadas ao Asaas (itens 1.29 e 1.31) ──


def _outro_pedido_durante_o_asaas(asaas, db_conn, sql, params=()):
    original = asaas.gerar_cobranca

    async def gerar(transacao, return_url=""):
        resultado = await original(transacao, return_url)
        db_conn.execute(sql, params)
        db_conn.commit()
        return resultado

    asaas.gerar_cobranca = gerar


_LANCAMENTO_ALTERADO = "O lançamento foi alterado enquanto a cobrança era gerada."
_ENVIO_ALTERADO = "O cadastro do pagador, o modelo da mensagem ou a configuração de envio mudou"
_CREDENCIAL_ALTERADA = "A credencial do emissor mudou enquanto a cobrança era gerada."


@pytest.mark.parametrize(
    ("sql", "params", "mensagem"),
    [
        ("UPDATE transacoes_financeiras SET valor = 300.0", (), _LANCAMENTO_ALTERADO),
        ("UPDATE transacoes_financeiras SET data_vencimento = '2026-10-15'", (), _LANCAMENTO_ALTERADO),
        ("UPDATE transacoes_financeiras SET descricao = 'Retorno'", (), _LANCAMENTO_ALTERADO),
        ("UPDATE pessoas SET nome_completo = 'Ana Souza' WHERE cpf = '11144477735'", (), _LANCAMENTO_ALTERADO),
        ("UPDATE transacoes_financeiras SET status = 'cancelado'", (), "Apenas lançamentos pendentes"),
        ("UPDATE pessoas SET telefone = '+5511977776666' WHERE cpf = '11144477735'", (), _ENVIO_ALTERADO),
        ("UPDATE pessoas SET telefone = NULL WHERE cpf = '11144477735'", (), _ENVIO_ALTERADO),
        ("UPDATE pessoas SET email = 'outra@t.com' WHERE cpf = '11144477735'", (), _ENVIO_ALTERADO),
        ("UPDATE pessoas SET cpf = '52998224725' WHERE cpf = '11144477735'", (), _ENVIO_ALTERADO),
        ("UPDATE wapp_templates SET componentes = ?", (_TPL_COBRANCA_NOVO,), _ENVIO_ALTERADO),
        ("UPDATE wapp_templates SET finalidade = NULL", (), _ENVIO_ALTERADO),
        ("UPDATE usuario_whatsapp_config SET ativo = 0", (), _ENVIO_ALTERADO),
        ("UPDATE pagamento_credenciais SET ativo = 0", (), _CREDENCIAL_ALTERADA),
        ("UPDATE pagamento_credenciais SET api_key_cifrada = 'outra'", (), _CREDENCIAL_ALTERADA),
    ],
    ids=[
        "valor",
        "vencimento",
        "descricao",
        "nome_do_pagador",
        "lancamento_cancelado",
        "telefone_trocado",
        "telefone_apagado",
        "email_trocado",
        "cpf_trocado",
        "modelo_trocado",
        "modelo_desvinculado",
        "whatsapp_desligado",
        "credencial_desativada",
        "chave_trocada",
    ],
)
async def test_mudanca_durante_as_chamadas_ao_asaas_recusa_e_cancela_a_cobranca_criada(
    db_conn, cenario, asaas, email, caplog, sql, params, mensagem
):
    _outro_pedido_durante_o_asaas(asaas, db_conn, sql, params)

    with caplog.at_level(logging.WARNING), pytest.raises(ValueError, match=mensagem):
        await _emitir(db_conn, cenario)

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["gateway_cobranca_id"], tx["pagamento_credencial_id"], tx["emissor_tipo"]) == (None, None, None)
    assert _fila(db_conn) == [] and email.enviados == [] and _envios(db_conn, cenario["transacao_id"]) == []
    assert repo.buscar_cliente_gateway(cenario["pagador"], cenario["credencial"], db_conn) is None
    assert asaas.feitas("cancelar") == ["pay_fake"]
    assert "pay_fake" in caplog.text and "foi cancelada no Asaas" in caplog.text


async def test_cobranca_gravada_por_outro_pedido_fica_e_a_criada_agora_e_cancelada(db_conn, cenario, asaas, email):
    _outro_pedido_durante_o_asaas(
        asaas,
        db_conn,
        "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_cobranca_id = 'pay_outro', "
        "gateway_link_token = 'tok_outro'",
    )

    with pytest.raises(ValueError, match="Este lançamento já tem uma cobrança."):
        await _emitir(db_conn, cenario)

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["gateway_cobranca_id"], tx["gateway_link_token"]) == ("pay_outro", "tok_outro")
    assert asaas.feitas("cancelar") == ["pay_fake"]
    assert _fila(db_conn) == [] and email.enviados == []


async def test_cobranca_sem_uso_que_o_asaas_nao_cancela_vai_para_o_log(db_conn, cenario, asaas, email, caplog):
    _outro_pedido_durante_o_asaas(asaas, db_conn, "UPDATE transacoes_financeiras SET valor = 300.0")
    asaas.falha_ao_cancelar = GatewayIndisponivelError("Falha de comunicação com o Asaas ao cancelar a cobrança.")

    with caplog.at_level(logging.WARNING), pytest.raises(ValueError, match=_LANCAMENTO_ALTERADO):
        await _emitir(db_conn, cenario)

    assert "pay_fake" in caplog.text and "ficou sem uso no Asaas" in caplog.text


async def test_erro_inesperado_ao_gravar_tambem_cancela_a_cobranca_criada(db_conn, cenario, asaas, email, monkeypatch):
    def falha(*args, **kwargs):
        raise RuntimeError("disco cheio")

    monkeypatch.setattr(svc.repo_msg, "enfileirar", falha)

    with pytest.raises(RuntimeError, match="disco cheio"):
        await _emitir(db_conn, cenario)

    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None
    assert _envios(db_conn, cenario["transacao_id"]) == [] and email.enviados == []
    assert asaas.feitas("cancelar") == ["pay_fake"]


# ── banco travado por outro pedido logo depois da chamada externa (item 22.6) ──


async def test_banco_travado_logo_depois_do_asaas_cancela_a_cobranca_criada(
    db_conn_wal, travar_banco, asaas, email, caplog
):
    cenario = _cenario_em(db_conn_wal)
    gerar = asaas.gerar_cobranca

    async def gerar_e_travar(transacao, return_url=""):
        resultado = await gerar(transacao, return_url)
        travar_banco()
        return resultado

    asaas.gerar_cobranca = gerar_e_travar

    with caplog.at_level(logging.WARNING), pytest.raises(sqlite3.OperationalError, match="database is locked"):
        await _emitir(db_conn_wal, cenario)

    assert asaas.feitas("cancelar") == ["pay_fake"]
    assert "pay_fake" in caplog.text and "foi cancelada no Asaas" in caplog.text
    assert _lancamento(db_conn_wal, cenario["transacao_id"])["gateway_cobranca_id"] is None
    assert _envios(db_conn_wal, cenario["transacao_id"]) == [] and email.enviados == []


async def test_banco_travado_depois_do_email_enviado_nao_vira_erro_da_emissao(
    db_conn_wal, travar_banco, asaas, email, caplog
):
    cenario = _cenario_em(db_conn_wal)
    enviar = email.enviar

    async def enviar_e_travar(**campos):
        resposta = await enviar(**campos)
        travar_banco()
        return resposta

    email.enviar = enviar_e_travar

    with caplog.at_level(logging.ERROR):
        resultado = await _emitir(db_conn_wal, cenario)

    assert resultado == {"whatsapp": "enfileirado", "email": "enviado"}
    assert len(email.enviados) == 1 and asaas.feitas("cancelar") == []
    assert _lancamento(db_conn_wal, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"
    assert [envio[:2] for envio in _envios(db_conn_wal, cenario["transacao_id"])] == [("whatsapp", "enfileirado")]
    assert "resultado 'enviado' não foi gravado (OperationalError)" in caplog.text
    assert "ana@t.com" not in caplog.text


# ── banco travado depois de o Asaas cancelar a cobrança, em "Limpar cobrança" (item 22.13) ──


async def test_banco_travado_depois_de_cancelar_no_asaas_avisa_e_pede_para_limpar_de_novo(
    db_conn_wal, travar_banco, asaas, caplog
):
    cenario = _cenario_em(db_conn_wal)
    _com_cobranca(db_conn_wal, cenario)
    cancelar = asaas.cancelar_cobranca

    async def cancelar_e_travar(gateway_cobranca_id):
        resultado = await cancelar(gateway_cobranca_id)
        travar_banco()
        return resultado

    asaas.cancelar_cobranca = cancelar_e_travar

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match="foi cancelada no Asaas.*de novo"):
        await _limpar(db_conn_wal, cenario)

    assert asaas.feitas("cancelar") == ["pay_fake"]
    assert "pay_fake foi cancelada no Asaas e a limpeza não foi gravada" in caplog.text
    assert _lancamento(db_conn_wal, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"


async def test_banco_travado_ao_limpar_cobranca_que_o_asaas_nao_cancelou_so_pede_para_limpar_de_novo(
    db_conn_wal, travar_banco, asaas, caplog
):
    cenario = _cenario_em(db_conn_wal)
    _com_cobranca(db_conn_wal, cenario)
    asaas.status = {"status": None, "gateway_status_bruto": "DELETED", "forma_pagamento": None}
    consultar = asaas.consultar_status

    async def consultar_e_travar(gateway_cobranca_id):
        resultado = await consultar(gateway_cobranca_id)
        travar_banco()
        return resultado

    asaas.consultar_status = consultar_e_travar

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match="estava ocupado.*de novo") as recusa:
        await _limpar(db_conn_wal, cenario)

    assert "cancelada" not in str(recusa.value) and asaas.feitas("cancelar") == []
    assert "pay_fake não mudou no Asaas e a limpeza não foi gravada" in caplog.text
    assert _lancamento(db_conn_wal, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"


# ── item 22.16: o aviso sai do que o Asaas respondeu, não do status lido antes ──


async def test_banco_travado_quando_a_cobranca_sumiu_do_asaas_ao_cancelar_nao_diz_que_cancelou(
    db_conn_wal, travar_banco, asaas, caplog
):
    cenario = _cenario_em(db_conn_wal)
    _com_cobranca(db_conn_wal, cenario)

    async def sumiu_e_travar(gateway_cobranca_id):
        asaas.chamadas.append(("cancelar", gateway_cobranca_id))
        travar_banco()
        return False

    asaas.cancelar_cobranca = sumiu_e_travar

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match="estava ocupado.*de novo") as recusa:
        await _limpar(db_conn_wal, cenario)

    assert "cancelada" not in str(recusa.value) and asaas.feitas("cancelar") == ["pay_fake"]
    assert "pay_fake não foi encontrada no Asaas ao cancelar e a limpeza não foi gravada" in caplog.text
    assert "foi cancelada no Asaas" not in caplog.text
    assert _lancamento(db_conn_wal, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"


async def test_banco_travado_ao_limpar_cobranca_ja_paga_avisa_que_a_baixa_nao_foi_gravada(
    db_conn_wal, travar_banco, asaas, caplog
):
    cenario = _cenario_em(db_conn_wal)
    _com_cobranca(db_conn_wal, cenario)
    asaas.status = dict(_PAGA)
    consultar = asaas.consultar_status

    async def consultar_e_travar(gateway_cobranca_id):
        resultado = await consultar(gateway_cobranca_id)
        travar_banco()
        return resultado

    asaas.consultar_status = consultar_e_travar

    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match="baixa não foi registrada.*de novo"):
        await _limpar(db_conn_wal, cenario)

    assert asaas.feitas("cancelar") == []
    assert "pay_fake está paga no Asaas e a baixa não foi gravada" in caplog.text
    tx = _lancamento(db_conn_wal, cenario["transacao_id"])
    assert (tx["status"], tx["gateway_cobranca_id"]) == ("pendente", "pay_fake")


async def test_limpar_de_novo_depois_de_falha_no_meio_libera_o_lancamento(db_conn, cenario, asaas, monkeypatch):
    _com_cobranca(db_conn, cenario)
    original = svc.repo_pag.registrar_cobranca_anterior

    def falha(*args, **kwargs):
        raise RuntimeError("disco cheio")

    monkeypatch.setattr(svc.repo_pag, "registrar_cobranca_anterior", falha)
    with pytest.raises(RuntimeError, match="disco cheio"):
        await _limpar(db_conn, cenario)
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"
    assert asaas.feitas("cancelar") == ["pay_fake"]

    monkeypatch.setattr(svc.repo_pag, "registrar_cobranca_anterior", original)
    asaas.status = {"status": None, "gateway_status_bruto": "DELETED", "forma_pagamento": None}
    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None
    assert asaas.feitas("cancelar") == ["pay_fake"]


# ── limpar cobrança: consulta e cancela na conta de quem emitiu ─────────────


def _com_cobranca(db, cenario, credencial="do_cenario", token="tok_antigo"):
    credencial = cenario["credencial"] if credencial == "do_cenario" else credencial
    db.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_cobranca_id = 'pay_fake', "
        "gateway_link_pagamento = 'https://asaas.test/i/fake', gateway_link_token = ?, "
        "gateway_status_bruto = 'PENDING' WHERE id = ?",
        (token, cenario["transacao_id"]),
    )
    repo.definir_emissor_transacao(cenario["transacao_id"], credencial, db)
    db.commit()


async def test_limpar_cancela_na_conta_do_emissor_mesmo_desativada_e_libera_o_lancamento(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)
    repo.desativar_credencial(cenario["credencial"], db_conn)
    db_conn.commit()
    outra = _credencial(db_conn, cenario["adm"], chave="chave-nova")

    resultado = await _limpar(db_conn, cenario)

    assert resultado == {"acao": "reset"}
    assert asaas.contas == [(cenario["credencial"], "chave-pf")] and outra != cenario["credencial"]
    assert asaas.chamadas == [("status", "pay_fake"), ("cancelar", "pay_fake")]
    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert tuple(tx)[:8] == ("pendente", None, None, None, None, None, None, None)
    anteriores = db_conn.execute(
        "SELECT transacao_id, gateway_nome, gateway_cobranca_id, limpa_por, resultado FROM cobrancas_anteriores"
    ).fetchall()
    assert [tuple(a) for a in anteriores] == [
        (cenario["transacao_id"], "asaas", "pay_fake", cenario["usuario_id"], None)
    ]


async def test_limpar_guarda_na_cobranca_anterior_o_status_que_o_aviso_de_remocao_ja_trouxe(db_conn, cenario, asaas):
    # Item 22.18: o aviso PAYMENT_DELETED chegou antes da limpeza e já gravou DELETED no lançamento.
    _com_cobranca(db_conn, cenario)
    db_conn.execute(
        "UPDATE transacoes_financeiras SET gateway_status_bruto = 'DELETED' WHERE id = ?", (cenario["transacao_id"],)
    )
    db_conn.commit()
    asaas.status = {"status": None, "gateway_status_bruto": "DELETED", "forma_pagamento": None}

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert asaas.feitas("cancelar") == []
    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "DELETED"


async def test_limpar_que_cancela_guarda_na_cobranca_anterior_a_remocao_confirmada(db_conn, cenario, asaas):
    # Item 22.19: a cobrança vencida foi cancelada nesta limpeza; fica guardada a remoção, não o status do lançamento.
    _com_cobranca(db_conn, cenario)
    asaas.status = {"status": "PENDING", "gateway_status_bruto": "OVERDUE", "forma_pagamento": None}

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert asaas.feitas("cancelar") == ["pay_fake"]
    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "DELETED"


async def test_limpar_com_cobranca_que_sumiu_ao_cancelar_guarda_nao_encontrada(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)

    async def sumiu(gateway_cobranca_id):
        asaas.chamadas.append(("cancelar", gateway_cobranca_id))
        return False

    asaas.cancelar_cobranca = sumiu

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "NOT_FOUND"


async def test_limpar_sem_cancelar_guarda_o_status_consultado(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)
    asaas.status = {"status": None, "gateway_status_bruto": "NOT_FOUND", "forma_pagamento": None}

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert asaas.feitas("cancelar") == []
    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "NOT_FOUND"


async def test_limpar_guarda_a_remocao_com_o_aviso_antes_da_gravacao(db_conn, cenario, asaas):
    # Item 22.18: o aviso PAYMENT_DELETED deste cancelamento grava DELETED no lançamento antes de a limpeza gravar.
    _com_cobranca(db_conn, cenario)

    async def cancela_e_avisa(gateway_cobranca_id):
        asaas.chamadas.append(("cancelar", gateway_cobranca_id))
        db_conn.execute(
            "UPDATE transacoes_financeiras SET gateway_status_bruto = 'DELETED' WHERE id = ?",
            (cenario["transacao_id"],),
        )
        db_conn.commit()
        return True

    asaas.cancelar_cobranca = cancela_e_avisa

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "DELETED"


async def test_limpar_sem_consulta_guarda_o_status_do_lancamento(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario, credencial=None)

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert asaas.chamadas == []
    assert repo.buscar_cobranca_anterior("asaas", "pay_fake", db_conn)["gateway_status_bruto"] == "PENDING"


async def test_limpar_grava_auditoria_com_o_emissor_que_saiu(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)

    await _limpar(db_conn, cenario)

    log = db_conn.execute(
        "SELECT usuario_id, origem, dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade = 'transacao_financeira' AND acao = 'UPDATE' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert (log["usuario_id"], log["origem"]) == (cenario["usuario_id"], "ui")
    antes, depois = json.loads(log["dados_antes"]), json.loads(log["dados_depois"])
    assert (antes["pagamento_credencial_id"], antes["emissor_tipo"]) == (cenario["credencial"], "pf")
    assert (depois["pagamento_credencial_id"], depois["emissor_tipo"]) == (None, None)


async def test_limpar_cobranca_ja_paga_da_baixa_e_nao_cancela(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)
    asaas.status = dict(_PAGA)

    resultado = await _limpar(db_conn, cenario)

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert resultado == {"acao": "baixa_aplicada"}
    assert (tx["status"], tx["gateway_cobranca_id"], tx["gateway_status_bruto"]) == ("pago", "pay_fake", "RECEIVED")
    assert (tx["pagamento_credencial_id"], tx["forma_pagamento"]) == (cenario["credencial"], "pix")
    assert asaas.feitas("cancelar") == []


@pytest.mark.parametrize("bruto", ["CONFIRMED", "AWAITING_RISK_ANALYSIS"])
async def test_limpar_cobranca_com_pagamento_em_confirmacao_e_recusado(db_conn, cenario, asaas, bruto):
    _com_cobranca(db_conn, cenario)
    asaas.status = {"status": "PENDING", "gateway_status_bruto": bruto, "forma_pagamento": "pix"}

    with pytest.raises(ValueError, match="O pagamento desta cobrança está em confirmação no Asaas."):
        await _limpar(db_conn, cenario)

    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] == "pay_fake"
    assert asaas.feitas("cancelar") == []


@pytest.mark.parametrize("bruto", ["DELETED", "NOT_FOUND", "REFUNDED"])
async def test_limpar_cobranca_que_ja_nao_esta_em_aberto_no_asaas_so_libera_o_lancamento(
    db_conn, cenario, asaas, bruto
):
    _com_cobranca(db_conn, cenario)
    asaas.status = {"status": None, "gateway_status_bruto": bruto, "forma_pagamento": None}

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None
    assert asaas.feitas("cancelar") == []


@pytest.mark.parametrize("onde", ["consulta", "cancelamento"])
async def test_limpar_com_falha_do_asaas_deixa_o_lancamento_como_estava(db_conn, cenario, asaas, onde):
    _com_cobranca(db_conn, cenario)
    falha = GatewayIndisponivelError("Asaas fora do ar")
    if onde == "consulta":
        asaas.status = falha
    else:
        asaas.falha_ao_cancelar = falha

    with pytest.raises(GatewayIndisponivelError):
        await _limpar(db_conn, cenario)

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["status"], tx["gateway_cobranca_id"], tx["pagamento_credencial_id"]) == (
        "pendente",
        "pay_fake",
        cenario["credencial"],
    )
    assert db_conn.execute("SELECT COUNT(*) FROM cobrancas_anteriores").fetchone()[0] == 0


async def test_limpar_cobranca_sem_credencial_libera_sem_chamar_o_asaas(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario, credencial=None)
    db_conn.execute("UPDATE transacoes_financeiras SET gateway_nome = 'sumup'")
    db_conn.commit()

    assert await _limpar(db_conn, cenario) == {"acao": "reset"}

    assert asaas.contas == [] and asaas.chamadas == []
    assert _lancamento(db_conn, cenario["transacao_id"])["gateway_cobranca_id"] is None
    anterior = db_conn.execute("SELECT gateway_nome, gateway_cobranca_id FROM cobrancas_anteriores").fetchone()
    assert tuple(anterior) == ("sumup", "pay_fake")


@pytest.mark.parametrize(
    ("sql", "mensagem"),
    [
        ("UPDATE transacoes_financeiras SET status = 'pago', data_pagamento = '2026-09-01'", "pendentes"),
        ("UPDATE transacoes_financeiras SET gateway_cobranca_id = NULL", "não tem cobrança de gateway ativa"),
    ],
    ids=["nao_pendente", "sem_cobranca"],
)
async def test_limpar_recusa_lancamento_sem_condicoes(db_conn, cenario, asaas, sql, mensagem):
    _com_cobranca(db_conn, cenario)
    db_conn.execute(sql)
    db_conn.commit()

    with pytest.raises(ValueError, match=mensagem):
        await _limpar(db_conn, cenario)

    assert asaas.chamadas == []


async def test_token_antigo_fica_invalido_apos_limpar(db_conn, cenario, asaas, client):
    _com_cobranca(db_conn, cenario, token="tok_para_expirar")

    await _limpar(db_conn, cenario)

    assert client.get("/pagamentos/r/tok_para_expirar", follow_redirects=False).status_code == 404


async def test_limpar_confere_de_novo_dentro_da_transacao(db_conn, cenario, asaas, monkeypatch):
    _com_cobranca(db_conn, cenario)
    sql = "UPDATE transacoes_financeiras SET gateway_nome = NULL, gateway_cobranca_id = NULL WHERE id = ?"
    outro_pedido_na_leitura(
        monkeypatch, svc.repo_pag, "buscar_gateway_transacao", db_conn, sql, (cenario["transacao_id"],)
    )

    with pytest.raises(ValueError, match="Este lançamento não tem cobrança de gateway ativa."):
        await _limpar(db_conn, cenario)

    log = db_conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'transacao_financeira' AND acao = 'UPDATE'"
    ).fetchone()[0]
    assert log == 0


async def test_limpar_recusa_quando_a_cobranca_mudou_durante_a_consulta(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)

    async def consulta_com_outro_pedido(gateway_cobranca_id):
        db_conn.execute("UPDATE transacoes_financeiras SET gateway_cobranca_id = 'pay_nova'")
        db_conn.commit()
        return dict(_PAGA)

    asaas.consultar_status = consulta_com_outro_pedido
    with pytest.raises(ValueError, match="A cobrança do lançamento mudou"):
        await _limpar(db_conn, cenario)

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["status"], tx["gateway_cobranca_id"], tx["gateway_status_bruto"]) == ("pendente", "pay_nova", "PENDING")


async def test_limpar_cobranca_paga_grava_so_em_transacao_explicita(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)
    asaas.status = dict(_PAGA)
    comandos = []
    db_conn.set_trace_callback(comandos.append)

    resultado = await _limpar(db_conn, cenario)

    db_conn.set_trace_callback(None)
    assert resultado == {"acao": "baixa_aplicada"}
    assert [c for c in comandos if c.strip() == "BEGIN"] == []


async def test_baixa_pela_reconsulta_sem_forma_conhecida_grava_outros(db_conn, cenario, asaas):
    _com_cobranca(db_conn, cenario)
    asaas.status = {"status": "PAID", "gateway_status_bruto": "RECEIVED", "forma_pagamento": None}

    assert await _limpar(db_conn, cenario) == {"acao": "baixa_aplicada"}

    assert _lancamento(db_conn, cenario["transacao_id"])["forma_pagamento"] == "outros"


async def test_depois_de_limpar_da_para_emitir_pelo_outro_emissor(db_conn, cenario, asaas, email):
    da_pj = _credencial(db_conn, cenario["adm"], "pj", _pj(db_conn, cenario["adm"]), chave="chave-pj")
    await _emitir(db_conn, cenario, "pf")

    await _limpar(db_conn, cenario)
    await _emitir(db_conn, cenario, "pj")

    tx = _lancamento(db_conn, cenario["transacao_id"])
    assert (tx["pagamento_credencial_id"], tx["emissor_tipo"]) == (da_pj, "pj")
    assert [conta[1] for conta in asaas.contas] == ["chave-pf", "chave-pf", "chave-pj"]


# ── o que a tela do lançamento mostra (padrões §7) ──────────────────────────


def _transacao(db, cenario):
    from app.repositories import financeiro as repo_fin

    return dict(repo_fin.buscar_transacao_por_id(cenario["transacao_id"], db))


def test_resumo_para_a_tela_traz_emissores_canais_e_nunca_a_chave(db_conn, cenario, email):
    _credencial(db_conn, cenario["adm"], "pj", _pj(db_conn, cenario["adm"]), chave="chave-pj")
    db_conn.execute("UPDATE pessoas SET telefone = NULL WHERE id = ?", (cenario["pagador"],))
    db_conn.commit()

    resumo = svc.resumo_para_a_tela(_transacao(db_conn, cenario), db_conn)

    assert resumo["emissores"] == [
        {"tipo": "pf", "rotulo": "pessoa física", "nome": "Usuario administrador"},
        {"tipo": "pj", "rotulo": "pessoa jurídica", "nome": "CLÍNICA SOL"},
    ]
    assert resumo["canais"] == [
        {"nome": "WhatsApp", "motivo": "o pagador não tem telefone"},
        {"nome": "E-mail", "motivo": None},
    ]
    assert resumo["tem_canal"] is True and resumo["emissor_atual"] is None and resumo["envios"] == []
    assert "chave-p" not in repr(resumo)


async def test_resumo_para_a_tela_mostra_so_os_envios_da_ultima_emissao(db_conn, cenario, asaas, email):
    await _emitir(db_conn, cenario)
    await _limpar(db_conn, cenario)
    db_conn.execute("UPDATE pessoas SET telefone = NULL WHERE id = ?", (cenario["pagador"],))
    db_conn.commit()
    await _emitir(db_conn, cenario)

    resumo = svc.resumo_para_a_tela(_transacao(db_conn, cenario), db_conn)

    assert len(_envios(db_conn, cenario["transacao_id"])) == 4
    assert [(e["canal"], e["situacao"], e["detalhe"]) for e in resumo["envios"]] == [
        ("WhatsApp", "não enviado", "o pagador não tem telefone"),
        ("E-mail", "enviado", None),
    ]
    assert resumo["emissor_atual"] == "pessoa física"
    assert all(e["criado_em"] for e in resumo["envios"])


# Item 3.59 do painel WhatsApp: o envio pelo WhatsApp mostra o estado da mensagem na fila, com o momento dele.
async def test_resumo_para_a_tela_mostra_o_estado_da_mensagem_do_whatsapp(db_conn, cenario, asaas, email):
    await _emitir(db_conn, cenario)
    mensagem = _fila(db_conn)[0]["id"]

    def _situacao(status, enviado=None, entregue=None, lido=None):
        db_conn.execute(
            "UPDATE mensagem_fila SET status = ?, enviado_em = ?, entregue_em = ?, lido_em = ? WHERE id = ?",
            (status, enviado, entregue, lido, mensagem),
        )
        db_conn.commit()
        whatsapp = svc.resumo_para_a_tela(_transacao(db_conn, cenario), db_conn)["envios"][0]
        return whatsapp["canal"], whatsapp["situacao"], whatsapp.get("momento")

    na_fila = _situacao("pendente")
    assert na_fila[:2] == ("WhatsApp", "na fila de envio") and na_fila[2]
    assert _situacao("enviado", "2026-09-10 12:00:00") == ("WhatsApp", "enviado", "2026-09-10 12:00:00")
    entregue = _situacao("enviado", "2026-09-10 12:00:00", "2026-09-10 12:01:00")
    assert entregue == ("WhatsApp", "entregue", "2026-09-10 12:01:00")
    lido = _situacao("enviado", "2026-09-10 12:00:00", "2026-09-10 12:01:00", "2026-09-10 12:05:00")
    assert lido == ("WhatsApp", "lido", "2026-09-10 12:05:00")
    assert _situacao("falhou")[:2] == ("WhatsApp", "falhou")
    assert _situacao("cancelado")[:2] == ("WhatsApp", "cancelado")


# Item 3.60 do painel WhatsApp: o cancelado mostra a hora do cancelamento; sem ela, e no falhou, mostra a emissão.
async def test_resumo_para_a_tela_mostra_a_hora_do_cancelamento(db_conn, cenario, asaas, email):
    await _emitir(db_conn, cenario)
    mensagem = _fila(db_conn)[0]["id"]
    db_conn.execute(
        "UPDATE cobranca_envios SET criado_em = '2026-12-12 13:00:00' WHERE transacao_id = ?",
        (cenario["transacao_id"],),
    )

    def _momento(status, cancelado_em=None):
        db_conn.execute(
            "UPDATE mensagem_fila SET status = ?, cancelado_em = ? WHERE id = ?", (status, cancelado_em, mensagem)
        )
        db_conn.commit()
        whatsapp = svc.resumo_para_a_tela(_transacao(db_conn, cenario), db_conn)["envios"][0]
        return whatsapp["canal"], whatsapp["situacao"], whatsapp["momento"]

    assert _momento("cancelado", "2026-12-12 14:25:00") == ("WhatsApp", "cancelado", "2026-12-12 14:25:00")
    assert _momento("cancelado") == ("WhatsApp", "cancelado", "2026-12-12 13:00:00")
    assert _momento("falhou") == ("WhatsApp", "falhou", "2026-12-12 13:00:00")


def test_resumo_para_a_tela_sem_emissor_e_sem_canal(db_conn, cenario, monkeypatch):
    def sem_credencial(conn):
        raise EmailSemCredencialError("Nenhuma configuração de e-mail ativa.")

    monkeypatch.setattr(svc, "obter_gateway_email", sem_credencial)
    repo.desativar_credencial(cenario["credencial"], db_conn)
    db_conn.execute("UPDATE usuario_whatsapp_config SET ativo = 0")
    db_conn.commit()

    resumo = svc.resumo_para_a_tela(_transacao(db_conn, cenario), db_conn)

    assert resumo["emissores"] == [] and resumo["tem_canal"] is False
    assert [c["motivo"] for c in resumo["canais"]] == [
        "o WhatsApp não está configurado",
        "o e-mail não está configurado",
    ]
