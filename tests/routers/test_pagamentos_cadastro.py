import pytest
from cryptography.fernet import Fernet

from app.repositories import pagamentos as repo
from app.services.pagamentos.exceptions import GatewayIndisponivelError
from app.settings import settings

_EMPRESAS = "/identity/pagamentos/empresas/"
_CREDENCIAIS = "/identity/pagamentos/credenciais/"
_CHAVE = "chave-que-nunca-volta-para-a-tela"


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    monkeypatch.setattr(settings, "cobranca_habilitada", True)
    monkeypatch.setattr(settings, "pagamentos_fernet_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")


class _Asaas:
    def __init__(self, falha=None):
        self.falha = falha
        self.chamadas = []
        self.cobranca_na_conta = True
        self.conferidas = []

    async def cobranca_existe(self, gateway_cobranca_id):
        self.conferidas.append(gateway_cobranca_id)
        if self.falha:
            raise GatewayIndisponivelError(self.falha)
        return self.cobranca_na_conta

    async def registrar_webhook(self, url, token, email):
        self.chamadas.append((url, token, email))
        if self.falha:
            raise GatewayIndisponivelError(self.falha)
        return "wh_1"


def _asaas(monkeypatch, falha=None):
    from app.services import pagamentos_cadastro

    gateway = _Asaas(falha)
    monkeypatch.setattr(pagamentos_cadastro, "obter_gateway_da_credencial", lambda credencial: gateway)
    return gateway


def _empresa(client, nome="Asaas"):
    resp = client.post(f"{_EMPRESAS}nova", data={"nome": nome, "provedor": "asaas"}, follow_redirects=False)
    assert resp.status_code == 303
    return int(resp.headers["location"].rsplit("-", 1)[1])


def _credencial(client, db, empresa, **campos):
    dados = {"empresa_id": empresa, "titular_tipo": "pf", "ambiente": "sandbox", "api_key": _CHAVE} | campos
    resp = client.post(f"{_CREDENCIAIS}nova", data=dados, follow_redirects=False)
    assert resp.status_code == 303
    return db.execute("SELECT MAX(id) FROM pagamento_credenciais").fetchone()[0]


def test_telas_fechadas_com_a_cobranca_desligada(client_autenticado, monkeypatch):
    monkeypatch.setattr(settings, "cobranca_habilitada", False)

    assert client_autenticado.get(_EMPRESAS).status_code == 404
    assert client_autenticado.get(_CREDENCIAIS).status_code == 404


@pytest.mark.parametrize("papel", ["colaborador", "profissional"])
def test_so_o_administrador_abre_o_cadastro(client_autenticado, db_conn_com_dados, papel):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, papel, f"{papel}@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_autenticado.get(_EMPRESAS).status_code == 403
    assert client_autenticado.get(_CREDENCIAIS).status_code == 403
    resp = client_autenticado.post(f"{_EMPRESAS}nova", data={"nome": "Asaas", "provedor": "asaas"})
    assert resp.status_code == 403


def test_empresa_criada_aparece_na_lista_e_na_busca_sem_acento(client_autenticado):
    _empresa(client_autenticado, "Asaas Gestão")
    _empresa(client_autenticado, "Outra")

    lista = client_autenticado.get(_EMPRESAS)
    busca = client_autenticado.get(f"{_EMPRESAS}buscar", params={"q": "gestao"})

    assert lista.status_code == 200
    assert "Asaas Gestão" in lista.text and "Outra" in lista.text
    assert busca.status_code == 200
    assert "Asaas Gestão" in busca.text and "Outra" not in busca.text
    assert "<html" not in busca.text


def test_empresa_invalida_volta_ao_formulario_com_o_motivo_e_o_que_foi_digitado(client_autenticado):
    resp = client_autenticado.post(
        f"{_EMPRESAS}nova", data={"nome": "Asaas", "provedor": "asaas", "cnpj": "123"}, follow_redirects=False
    )

    assert resp.status_code == 422
    assert "O CNPJ precisa ter 14 dígitos." in resp.text
    assert 'value="Asaas"' in resp.text
    assert client_autenticado.get(f"{_EMPRESAS}999/editar").status_code == 404


def test_editar_empresa_com_erro_devolve_o_digitado(client_autenticado):
    empresa = _empresa(client_autenticado)
    dados = {"nome": "Asaas IP", "cnpj": "123", "site": "https://asaas.example", "ret_page": "2", "ret_page_size": "5"}

    resp = client_autenticado.post(f"{_EMPRESAS}{empresa}/editar", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert "O CNPJ precisa ter 14 dígitos." in resp.text
    assert 'value="Asaas IP"' in resp.text and 'value="https://asaas.example"' in resp.text
    assert 'name="ret_page" value="2"' in resp.text and 'name="ret_page_size" value="5"' in resp.text


def test_editar_empresa_desativada_nao_religa_e_volta_para_a_pagina_da_lista(client_autenticado, db_conn_com_dados):
    empresa = _empresa(client_autenticado)
    assert client_autenticado.post(f"{_EMPRESAS}{empresa}/desativar").status_code == 200

    resp = client_autenticado.post(
        f"{_EMPRESAS}{empresa}/editar",
        data={"nome": "Asaas IP", "ret_page": "2", "ret_q": "asa", "ret_page_size": "5"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    destino = resp.headers["location"]
    assert destino.startswith(f"{_EMPRESAS}?ok=1&page=2&page_size=5&q=asa")
    assert destino.endswith(f"_anchor=empresa-pag-row-{empresa}")
    linha = repo.buscar_empresa(empresa, db_conn_com_dados)
    assert (linha["nome"], linha["ativo"]) == ("Asaas IP", 0)


def test_desativar_empresa_com_credencial_ativa_devolve_a_linha_com_aviso(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)
    _asaas(monkeypatch)
    ativar = client_autenticado.post(f"{_CREDENCIAIS}{credencial}/ativar", follow_redirects=False)
    assert ativar.status_code == 303

    resp = client_autenticado.post(f"{_EMPRESAS}{empresa}/desativar")

    assert resp.status_code == 200
    assert f'id="empresa-pag-row-{empresa}"' in resp.text and "Desativar" in resp.text
    assert "x-toast-error" in resp.headers
    assert repo.buscar_empresa(empresa, db_conn_com_dados)["ativo"] == 1
    assert client_autenticado.post(f"{_EMPRESAS}999/desativar").status_code == 404


def test_credencial_criada_cifrada_e_a_chave_nunca_volta_para_a_tela(client_autenticado, db_conn_com_dados):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)

    lista = client_autenticado.get(_CREDENCIAIS)
    chave = client_autenticado.get(f"{_CREDENCIAIS}{credencial}/chave")

    linha = repo.buscar_credencial(credencial, db_conn_com_dados)
    assert (linha["ativo"], linha["titular_tipo"], linha["ambiente"]) == (0, "pf", "sandbox")
    assert _CHAVE not in linha["api_key_cifrada"]
    assert lista.status_code == 200 and chave.status_code == 200
    assert "Asaas" in lista.text and "Pessoa física" in lista.text and "Sem registro" in lista.text
    for pagina in (lista.text, chave.text):
        assert _CHAVE not in pagina and linha["api_key_cifrada"] not in pagina


def test_lista_de_credenciais_avisa_a_chave_que_nao_pode_ser_lida(client_autenticado, db_conn_com_dados):
    credencial = _credencial(client_autenticado, db_conn_com_dados, _empresa(client_autenticado))
    antes = client_autenticado.get(_CREDENCIAIS).text
    db_conn_com_dados.execute(
        "UPDATE pagamento_credenciais SET api_key_cifrada = 'nao-decifra' WHERE id = ?", (credencial,)
    )
    db_conn_com_dados.commit()

    depois = client_autenticado.get(_CREDENCIAIS).text

    assert "Chave não pôde ser lida" not in antes
    assert '<span class="badge badge-danger">Chave não pôde ser lida</span>' in depois


def test_credencial_recusada_volta_com_as_escolhas_e_sem_a_chave(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "outro@teste.com")
    pj = db_conn_com_dados.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'ALHEIA')",
        (outro,),
    ).lastrowid
    db_conn_com_dados.commit()
    empresa = _empresa(client_autenticado)
    dados = {
        "empresa_id": empresa,
        "titular_tipo": "pj",
        "pessoa_juridica_id": pj,
        "ambiente": "producao",
        "api_key": _CHAVE,
    }

    resp = client_autenticado.post(f"{_CREDENCIAIS}nova", data=dados, follow_redirects=False)

    assert resp.status_code == 409
    assert "A pessoa jurídica precisa ser uma empresa ativa do próprio administrador." in resp.text
    assert '<option value="producao" selected>' in resp.text and '<option value="pj" selected>' in resp.text
    assert f'<option value="{empresa}" selected>' in resp.text
    assert _CHAVE not in resp.text and "ALHEIA" not in resp.text
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM pagamento_credenciais").fetchone()[0] == 0


def test_ativar_registra_o_webhook_e_desativar_desliga(client_autenticado, db_conn_com_dados, monkeypatch):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)
    gateway = _asaas(monkeypatch)

    ativar = client_autenticado.post(f"{_CREDENCIAIS}{credencial}/ativar", follow_redirects=False)

    linha = repo.buscar_credencial(credencial, db_conn_com_dados)
    url, token, email = gateway.chamadas[0]
    assert (ativar.status_code, ativar.headers["location"]) == (303, f"{_CREDENCIAIS}?ok=1")
    assert url == f"https://clinica.example/api/v1/webhooks/pagamentos/asaas/{linha['webhook_id_publico']}"
    assert email == "prof@teste.com" and len(token) >= 32
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (1, "wh_1")
    lista = client_autenticado.get(_CREDENCIAIS)
    assert "Endereço registrado" in lista.text and token not in lista.text

    desativar = client_autenticado.post(f"{_CREDENCIAIS}{credencial}/desativar", follow_redirects=False)
    assert desativar.status_code == 303
    assert repo.buscar_credencial(credencial, db_conn_com_dados)["ativo"] == 0


def test_falha_do_asaas_na_ativacao_aparece_na_lista_e_nada_muda(client_autenticado, db_conn_com_dados, monkeypatch):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)
    _asaas(monkeypatch, falha="O Asaas recusou a chave de API.")

    resp = client_autenticado.post(f"{_CREDENCIAIS}{credencial}/ativar", follow_redirects=False)

    assert resp.status_code == 502
    assert "O Asaas recusou a chave de API." in resp.text
    assert repo.buscar_credencial(credencial, db_conn_com_dados)["ativo"] == 0
    assert client_autenticado.post(f"{_CREDENCIAIS}999/ativar", follow_redirects=False).status_code == 404


def test_trocar_chave_grava_a_nova_e_chave_vazia_volta_com_o_motivo(client_autenticado, db_conn_com_dados):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)
    antes = repo.buscar_credencial(credencial, db_conn_com_dados)["api_key_cifrada"]

    vazia = client_autenticado.post(f"{_CREDENCIAIS}{credencial}/chave", data={"api_key": " "}, follow_redirects=False)
    nova = client_autenticado.post(
        f"{_CREDENCIAIS}{credencial}/chave", data={"api_key": "outra-chave"}, follow_redirects=False
    )

    assert vazia.status_code == 422 and "A chave de API é obrigatória." in vazia.text
    assert nova.status_code == 303
    assert repo.buscar_credencial(credencial, db_conn_com_dados)["api_key_cifrada"] != antes
    assert client_autenticado.get(f"{_CREDENCIAIS}999/chave").status_code == 404


def test_trocar_chave_com_cobranca_em_aberto_so_aceita_chave_da_mesma_conta(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    credencial = _credencial(client_autenticado, db_conn_com_dados, _empresa(client_autenticado))
    lancamento = db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, "
        "gateway_cobranca_id) VALUES ('receita', 1, 'Consulta', 100.0, '2026-12-30', 'pay_1')"
    ).lastrowid
    repo.definir_emissor_transacao(lancamento, credencial, db_conn_com_dados)
    db_conn_com_dados.commit()
    antes = repo.buscar_credencial(credencial, db_conn_com_dados)["api_key_cifrada"]
    gateway = _asaas(monkeypatch)
    trocar = f"{_CREDENCIAIS}{credencial}/chave"

    gateway.cobranca_na_conta = False
    de_outra_conta = client_autenticado.post(trocar, data={"api_key": "chave-nova"}, follow_redirects=False)
    gateway.cobranca_na_conta, gateway.falha = True, "O Asaas respondeu 500 ao conferir a cobrança: sem mensagem"
    sem_conferir = client_autenticado.post(trocar, data={"api_key": "chave-nova"}, follow_redirects=False)
    ainda_a_antiga = repo.buscar_credencial(credencial, db_conn_com_dados)["api_key_cifrada"]
    gateway.falha = None
    da_mesma_conta = client_autenticado.post(trocar, data={"api_key": "chave-nova"}, follow_redirects=False)

    assert de_outra_conta.status_code == 409
    assert "A chave informada é de outra conta do Asaas" in de_outra_conta.text
    assert "crie uma credencial nova" in de_outra_conta.text
    assert sem_conferir.status_code == 502
    assert "Não foi possível conferir a chave nova no Asaas, e ela não foi trocada." in sem_conferir.text
    assert ainda_a_antiga == antes
    assert da_mesma_conta.status_code == 303
    assert repo.buscar_credencial(credencial, db_conn_com_dados)["api_key_cifrada"] != antes
    assert gateway.conferidas == ["pay_1"] * 3
    assert "chave-nova" not in de_outra_conta.text + sem_conferir.text


def test_credencial_de_outro_usuario_responde_403_e_a_que_nao_existe_404(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    from tests.conftest import criar_usuario_com_papel

    outro = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "outro@teste.com")
    dados = {"empresa_id": _empresa(client_autenticado), "usuario_id": outro, "titular_tipo": "pf"}
    dados |= {"api_key_cifrada": "cif", "webhook_id_publico": "w-outro"}
    do_outro = repo.criar_credencial(dados, db_conn_com_dados)
    db_conn_com_dados.commit()
    gateway = _asaas(monkeypatch)
    antes = dict(repo.buscar_credencial(do_outro, db_conn_com_dados))

    for credencial, status, mensagem in (
        (do_outro, 403, "Esta credencial é de outro usuário."),
        (999, 404, "Credencial não encontrada."),
    ):
        respostas = [
            client_autenticado.get(f"{_CREDENCIAIS}{credencial}/chave"),
            client_autenticado.post(f"{_CREDENCIAIS}{credencial}/chave", data={"api_key": "outra-chave"}),
            client_autenticado.post(f"{_CREDENCIAIS}{credencial}/ativar"),
            client_autenticado.post(f"{_CREDENCIAIS}{credencial}/desativar"),
        ]
        assert [r.status_code for r in respostas] == [status] * 4
        assert all(mensagem in r.text for r in respostas)
    assert gateway.chamadas == []
    assert dict(repo.buscar_credencial(do_outro, db_conn_com_dados)) == antes


def test_trocar_chave_da_credencial_ativa_avisa_que_precisa_ativar_de_novo(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    empresa = _empresa(client_autenticado)
    credencial = _credencial(client_autenticado, db_conn_com_dados, empresa)
    _asaas(monkeypatch)
    client_autenticado.post(f"{_CREDENCIAIS}{credencial}/ativar", follow_redirects=False)

    errada = client_autenticado.post(
        f"{_CREDENCIAIS}{credencial}/chave", data={"api_key": "$aact_prod_abc"}, follow_redirects=False
    )
    nova = client_autenticado.post(
        f"{_CREDENCIAIS}{credencial}/chave", data={"api_key": "$aact_hmlg_abc"}, follow_redirects=False
    )

    assert errada.status_code == 422 and "ambiente de produção" in errada.text
    assert (nova.status_code, nova.headers["location"]) == (303, f"{_CREDENCIAIS}?ok=reativar")
    linha = repo.buscar_credencial(credencial, db_conn_com_dados)
    assert (linha["ativo"], linha["gateway_webhook_id"]) == (0, None)
    lista = client_autenticado.get(nova.headers["location"])
    assert "ative de novo" in lista.text and "Sem registro" in lista.text
    assert "Endereço registrado" not in lista.text and "$aact_hmlg_abc" not in lista.text
