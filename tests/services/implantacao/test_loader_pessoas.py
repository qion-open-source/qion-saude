import pytest

from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_pessoas
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = (
    "id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
    "cep;logradouro;numero;complemento;bairro;cidade;estado"
)


def _linha(**kw) -> str:
    campos = {
        "id_legado": "1",
        "cpf": "39053344705",
        "nome_completo": "Fulano de Tal",
        "data_nascimento": "1990-01-01",
        "sexo": "M",
        "email": "fulano@teste.com",
        "telefone": "11999999999",
        "cep": "01000000",
        "logradouro": "Rua A",
        "numero": "10",
        "complemento": "",
        "bairro": "Centro",
        "cidade": "São Paulo",
        "estado": "SP",
    }
    campos.update(kw)
    ordem = _CABECALHO.split(";")
    return ";".join(campos[c] for c in ordem)


def test_insere_pessoa_nova(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha()])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "mesclados": 0, "ignorados": 0, "optins_registrados": 1}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT nome_completo FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert row["nome_completo"] == "FULANO DE TAL"


def test_nome_importado_vai_em_maiusculas_sem_espacos_nas_pontas(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(nome_completo="  maria joão  ")])
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT nome_completo FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert row["nome_completo"] == "MARIA JOÃO"


def test_registra_mapa_de_id_legado(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(id_legado="LEG-7")])
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    pessoa = db_conn.execute("SELECT id FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert repo_impl.resolver_id_qion("pessoas", "LEG-7", lote_id, db_conn) == pessoa["id"]


def test_nome_completo_ausente_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(nome_completo="")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "nome_completo" for o in ocorrencias)


def test_cpf_duplicado_no_pacote_gera_erro(tmp_path, db_conn, lote_id):
    linhas = [_linha(id_legado="1"), _linha(id_legado="2")]
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, linhas)
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert contagens["ignorados"] == 1
    assert any(o.campo == "cpf" and o.severidade == "erro" for o in ocorrencias)


def test_cpf_ja_existente_faz_merge_sem_sobrescrever(tmp_path, db_conn, lote_id):
    db_conn.execute(
        "INSERT INTO pessoas (cpf, nome_completo, email) VALUES ('22222222222', 'Nome Original', 'orig@x.com')"
    )
    db_conn.commit()
    existente = db_conn.execute("SELECT id FROM pessoas WHERE cpf='22222222222'").fetchone()

    caminho = escrever_csv(
        tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="22222222222", nome_completo="Nome do Legado")]
    )
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 0, "mesclados": 1, "ignorados": 0, "optins_registrados": 0}
    assert any(o.severidade == "info" for o in ocorrencias)
    row = db_conn.execute("SELECT nome_completo FROM pessoas WHERE cpf='22222222222'").fetchone()
    assert row["nome_completo"] == "Nome Original"
    assert repo_impl.resolver_id_qion("pessoas", "1", lote_id, db_conn) == existente["id"]


def test_sexo_invalido_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(sexo="Z")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "sexo" for o in ocorrencias)


def test_uf_invalida_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(estado="ZZ")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "estado" for o in ocorrencias)


def test_id_legado_duplicado_no_arquivo_gera_erro(tmp_path, db_conn, lote_id):
    linhas = [_linha(id_legado="1", cpf="33333333333"), _linha(id_legado="1", cpf="44444444444")]
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, linhas)
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert contagens["ignorados"] == 1
    assert any(o.campo == "id_legado" for o in ocorrencias)


def test_telefone_valido_e_gravado_em_e164(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="(31) 98429-4661")])
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT telefone FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert row["telefone"] == "+5531984294661"


@pytest.mark.parametrize("telefone", ["(31) 8429-4661", "553184294661"])
def test_celular_sem_o_nove_e_gravado_com_o_nove_e_recebe_consentimento(tmp_path, db_conn, lote_id, telefone):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone=telefone)])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT telefone FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert row["telefone"] == "+5531984294661"
    assert contagens["optins_registrados"] == 1
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]


def test_telefone_invalido_e_gravado_como_veio(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="123")])
    contagens, _ = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    row = db_conn.execute("SELECT telefone FROM pessoas WHERE cpf='39053344705'").fetchone()
    assert row["telefone"] == "123"


def test_pessoa_importada_liga_as_mensagens_ja_recebidas(tmp_path, db_conn, lote_id):
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-imp', '+553184294661', 'text', '{}', '0')"
    )
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="31984294661")])
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    pessoa = db_conn.execute("SELECT id FROM pessoas WHERE cpf='39053344705'").fetchone()
    recebida = db_conn.execute("SELECT pessoa_id FROM wapp_mensagens_recebidas WHERE wamid = 'w-imp'").fetchone()
    assert recebida["pessoa_id"] == pessoa["id"]


# ----------------------------------------------------------------------------
# Consentimento de WhatsApp na importação (item 3.34): a mesma regra do cadastro pela tela
# ----------------------------------------------------------------------------


def _optins(db_conn) -> list[tuple]:
    linhas = db_conn.execute("SELECT numero_telefone, optin, origem FROM wapp_optin ORDER BY id").fetchall()
    return [tuple(linha) for linha in linhas]


def test_telefone_valido_registra_consentimento_de_importacao(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="(31) 98429-4661")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 1, "mesclados": 0, "ignorados": 0, "optins_registrados": 1}
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]
    assert _optins(db_conn) == [("+5531984294661", 1, "importacao")]
    pessoa = db_conn.execute("SELECT id FROM pessoas WHERE cpf='39053344705'").fetchone()
    acoes = db_conn.execute("SELECT acao FROM wapp_audit_log WHERE pessoa_id = ?", (pessoa["id"],)).fetchall()
    assert [linha["acao"] for linha in acoes] == ["optin_registrado"]


def test_telefone_ausente_nao_registra_consentimento_nem_gera_aviso(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 1, "mesclados": 0, "ignorados": 0, "optins_registrados": 0}
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]
    assert _optins(db_conn) == []


def test_telefone_invalido_nao_registra_consentimento_e_gera_aviso(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(telefone="123")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 1, "mesclados": 0, "ignorados": 0, "optins_registrados": 0}
    avisos = [o.mensagem for o in ocorrencias if o.severidade == "aviso"]
    assert avisos == ["Telefone inválido — opt-in de WhatsApp não registrado"]
    assert _optins(db_conn) == []


def test_cpf_ja_existente_nao_registra_consentimento(tmp_path, db_conn, lote_id):
    db_conn.execute(
        "INSERT INTO pessoas (cpf, nome_completo, email, telefone)"
        " VALUES ('22222222222', 'Nome Original', 'orig@x.com', '+5531984294661')"
    )
    db_conn.commit()
    caminho = escrever_csv(
        tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="22222222222", telefone="(31) 98429-4661")]
    )
    contagens, _ = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 0, "mesclados": 1, "ignorados": 0, "optins_registrados": 0}
    assert _optins(db_conn) == []


@pytest.mark.parametrize("data_nascimento", ["31/12/1990", "ontem", "1990-02-30", "1990-1-1"])
def test_data_nascimento_invalida_gera_erro(tmp_path, db_conn, lote_id, data_nascimento):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(data_nascimento=data_nascimento)])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_nascimento" and o.severidade == "erro" for o in ocorrencias)


def test_data_nascimento_vazia_e_aceita_e_grava_nulo(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(data_nascimento="")])
    contagens, _ = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert db_conn.execute("SELECT data_nascimento FROM pessoas").fetchone()["data_nascimento"] is None


# ----------------------------------------------------------------------------
# CPF, sexo, UF e endereço normalizados como no cadastro pela tela (IMP-07)
# ----------------------------------------------------------------------------


def test_cpf_formatado_casa_com_pessoa_ja_gravada(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO pessoas (cpf, nome_completo, email) VALUES ('39053344705', 'Original', 'o@x.com')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="390.533.447-05")])
    contagens, _ = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["mesclados"] == 1
    assert contagens["inseridos"] == 0


def test_cpf_formatado_novo_e_gravado_so_com_digitos(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="390.533.447-05")])
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert db_conn.execute("SELECT cpf FROM pessoas").fetchone()["cpf"] == "39053344705"


def test_cpf_formatado_repetido_no_pacote_gera_erro(tmp_path, db_conn, lote_id):
    linhas = [_linha(id_legado="1", cpf="39053344705"), _linha(id_legado="2", cpf="390.533.447-05")]
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, linhas)
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert contagens["ignorados"] == 1
    assert any(o.campo == "cpf" and o.severidade == "erro" for o in ocorrencias)


@pytest.mark.parametrize(("cpf", "gravado"), [("12345678900", "12345678900"), ("1234", "1234")])
def test_cpf_com_digito_invalido_entra_com_aviso(tmp_path, db_conn, lote_id, cpf, gravado):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf=cpf)])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert db_conn.execute("SELECT cpf FROM pessoas").fetchone()["cpf"] == gravado
    avisos_cpf = [o for o in ocorrencias if o.campo == "cpf" and o.severidade == "aviso"]
    assert any("não passou na validação" in o.mensagem for o in avisos_cpf)


def test_cpf_sem_digitos_entra_sem_cpf_e_com_aviso(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="abc")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert db_conn.execute("SELECT cpf FROM pessoas").fetchone()["cpf"] is None
    assert any(o.campo == "cpf" and o.severidade == "aviso" and "sem dígitos" in o.mensagem for o in ocorrencias)


def test_sexo_e_uf_em_minusculas_sao_gravados_em_maiusculas(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(sexo="f", estado="sp")])
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT sexo, estado FROM pessoas").fetchone()
    assert (row["sexo"], row["estado"]) == ("F", "SP")


def test_endereco_e_normalizado_como_no_cadastro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(
        tmp_path,
        "01_pessoas.csv",
        _CABECALHO,
        [_linha(logradouro="Rua A ", bairro="centro", cidade="São Paulo", complemento=" ap 1 ")],
    )
    loader_pessoas.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT logradouro, bairro, cidade, complemento FROM pessoas").fetchone()
    assert (row["logradouro"], row["bairro"], row["cidade"], row["complemento"]) == (
        "RUA A",
        "CENTRO",
        "SÃO PAULO",
        "ap 1",
    )


def test_aviso_de_cpf_invalido_tem_tipo_sem_o_cpf(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="12345678900")])
    _, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    avisos = [o for o in ocorrencias if o.campo == "cpf" and o.severidade == "aviso"]
    assert len(avisos) == 1
    assert "12345678900" not in avisos[0].mensagem
    assert "12345678900" not in avisos[0].tipo


def test_info_de_cpf_ja_cadastrado_tem_tipo_sem_o_cpf(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO pessoas (cpf, nome_completo, email) VALUES ('22222222222', 'Original', 'o@x.com')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(cpf="22222222222")])
    _, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    infos = [o for o in ocorrencias if o.severidade == "info" and "CPF já cadastrado" in o.mensagem]
    assert len(infos) == 1
    assert "22222222222" not in infos[0].mensagem
    assert "22222222222" not in infos[0].tipo


# ----------------------------------------------------------------------------
# Ocorrência sem dado pessoal no texto (item 24.66): a linha e o campo levam ao valor no CSV
# ----------------------------------------------------------------------------

_CPF_INVALIDO = "CPF não passou na validação (CPF inválido) — importado assim mesmo; corrija no cadastro"


@pytest.mark.parametrize(
    ("campo", "valor", "esperada"),
    [
        ("cpf", "abc", "CPF sem dígitos — importado sem CPF"),
        ("cpf", "12345678900", _CPF_INVALIDO),
        ("data_nascimento", "31/12/1990", "Data inválida — use AAAA-MM-DD"),
        ("telefone", "(31) 1234", "Telefone inválido — opt-in de WhatsApp não registrado"),
    ],
)
def test_ocorrencia_nao_leva_o_valor_do_dado_pessoal(tmp_path, db_conn, lote_id, campo, valor, esperada):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha(**{campo: valor})])
    _, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    mensagens = [o.mensagem for o in ocorrencias if o.severidade in ("erro", "aviso")]
    assert mensagens == [esperada]


def test_cpf_ja_cadastrado_cita_so_o_id_da_pessoa(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO pessoas (cpf, nome_completo, email) VALUES ('39053344705', 'Original', 'o@x.com')")
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT id FROM pessoas").fetchone()["id"]
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, [_linha()])
    _, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)
    infos = [o.mensagem for o in ocorrencias if o.severidade == "info"]
    assert infos == [f"CPF já cadastrado — vinculado à pessoa existente (id {pessoa_id}), dados não sobrescritos"]


# ----------------------------------------------------------------------------
# Telefone em mais de 5 cadastros do pacote (item 24.70): a pessoa entra sem telefone
# ----------------------------------------------------------------------------

_FORMATOS_DO_MESMO_CELULAR = ("(31) 98429-4661", "5531984294661", "3184294661")


def _pessoas_com_o_mesmo_telefone(total: int) -> list[str]:
    return [
        _linha(
            id_legado=str(i),
            cpf="",
            nome_completo=f"Pessoa {i}",
            telefone=_FORMATOS_DO_MESMO_CELULAR[i % len(_FORMATOS_DO_MESMO_CELULAR)],
        )
        for i in range(1, total + 1)
    ]


def test_limite_de_cadastros_por_telefone_e_5():
    assert loader_pessoas.LIMITE_PESSOAS_POR_TELEFONE == 5


def test_telefone_em_mais_de_5_cadastros_entra_vazio_sem_consentimento_e_com_aviso(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, _pessoas_com_o_mesmo_telefone(6))
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 6, "mesclados": 0, "ignorados": 0, "optins_registrados": 0}
    telefones = db_conn.execute("SELECT telefone FROM pessoas ORDER BY id").fetchall()
    assert [linha["telefone"] for linha in telefones] == [None] * 6
    assert _optins(db_conn) == []
    avisos = [(o.linha, o.campo, o.tipo) for o in ocorrencias if o.severidade == "aviso"]
    assert avisos == [
        (numero, "telefone", "Telefone em mais de 5 cadastros do pacote — importado sem telefone")
        for numero in range(2, 8)
    ]
    assert not [o for o in ocorrencias if "98429" in o.mensagem]


def test_telefone_em_5_cadastros_entra_normalmente(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "01_pessoas.csv", _CABECALHO, _pessoas_com_o_mesmo_telefone(5))
    contagens, ocorrencias = loader_pessoas.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 5, "mesclados": 0, "ignorados": 0, "optins_registrados": 5}
    telefones = db_conn.execute("SELECT telefone FROM pessoas ORDER BY id").fetchall()
    assert [linha["telefone"] for linha in telefones] == ["+5531984294661"] * 5
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]
