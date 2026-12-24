from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_pacientes, loader_pessoas
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "id_legado;pessoa_id_legado;codigo_legado;observacoes"


def _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", cpf="55555555555", telefone=None):
    db_conn.execute(
        "INSERT INTO pessoas (cpf, nome_completo, email, telefone) VALUES (?, 'Pessoa Teste', 'p@t.com', ?)",
        (cpf, telefone),
    )
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf = ?", (cpf,)).fetchone()["id"]
    repo_impl.registrar_mapa(lote_id, "pessoas", id_legado, pessoa_id, db_conn)
    db_conn.commit()
    return pessoa_id


def test_insere_paciente_novo(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1")
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;COD-1;Obs teste"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "optins_registrados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT codigo, observacoes FROM pacientes").fetchone()
    assert row["codigo"] == "COD-1"
    assert row["observacoes"] == "Obs teste"


def test_pessoa_id_legado_nao_encontrado_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;INEXISTENTE;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "optins_registrados": 0}
    assert any(o.campo == "pessoa_id_legado" for o in ocorrencias)


def test_pessoa_repetida_no_arquivo_gera_erro(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1")
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;", "2;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert contagens["ignorados"] == 1
    assert any(o.campo == "pessoa_id_legado" and o.severidade == "erro" for o in ocorrencias)


def test_pessoa_ja_paciente_no_banco_reaproveita_registro(tmp_path, db_conn, lote_id):
    pessoa_id = _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    db_conn.commit()
    existente = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id = ?", (pessoa_id,)).fetchone()

    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens == {"inseridos": 0, "ignorados": 0, "optins_registrados": 0}
    assert any(o.severidade == "info" for o in ocorrencias)
    assert repo_impl.resolver_id_qion("pacientes", "1", lote_id, db_conn) == existente["id"]
    total = db_conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0]
    assert total == 1


# ----------------------------------------------------------------------------
# Opt-in automático (D3a)
# ----------------------------------------------------------------------------


def test_telefone_valido_registra_optin_com_numero_e164(tmp_path, db_conn, lote_id):
    pessoa_id = _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone="11987654321")
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 1
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]
    optin = db_conn.execute(
        "SELECT numero_telefone, optin, origem FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)
    ).fetchone()
    assert optin["numero_telefone"] == "+5511987654321"
    assert optin["optin"] == 1
    assert optin["origem"] == "importacao"
    auditoria = db_conn.execute("SELECT acao FROM wapp_audit_log WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
    assert auditoria["acao"] == "optin_registrado"


def test_telefone_ausente_nao_registra_optin_e_gera_aviso(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone=None)
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 0
    assert contagens["inseridos"] == 1
    assert any(o.severidade == "aviso" for o in ocorrencias)
    assert db_conn.execute("SELECT COUNT(*) FROM wapp_optin").fetchone()[0] == 0


def test_telefone_invalido_nao_registra_optin_nem_repete_aviso(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone="123")
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 0
    assert not [o for o in ocorrencias if o.severidade == "aviso"]
    assert db_conn.execute("SELECT COUNT(*) FROM wapp_optin").fetchone()[0] == 0


def test_optin_ja_ativo_nao_e_duplicado(tmp_path, db_conn, lote_id):
    pessoa_id = _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone="11987654321")
    db_conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, '+5511987654321', 1, 'manual')",
        (pessoa_id,),
    )
    db_conn.commit()

    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 0
    assert not [o for o in ocorrencias if o.severidade == "aviso"]
    total = db_conn.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)).fetchone()[0]
    assert total == 1
    origem = db_conn.execute("SELECT origem FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)).fetchone()["origem"]
    assert origem == "manual"


def test_optin_revogado_nao_e_reativado_e_gera_aviso(tmp_path, db_conn, lote_id):
    pessoa_id = _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone="11987654321")
    db_conn.execute(
        """INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, data_revogacao, motivo_revogacao)
           VALUES (?, '+5511987654321', 0, 'manual', '2026-01-01 00:00:00', 'Paciente pediu para não receber mais')""",
        (pessoa_id,),
    )
    db_conn.commit()

    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 0
    assert any(o.severidade == "aviso" for o in ocorrencias)
    optin = db_conn.execute("SELECT optin, data_revogacao FROM wapp_optin WHERE pessoa_id = ?", (pessoa_id,)).fetchone()
    assert optin["optin"] == 0
    assert optin["data_revogacao"] == "2026-01-01 00:00:00"


def test_optin_revogado_em_outro_formato_nao_e_reativado(tmp_path, db_conn, lote_id):
    pessoa_id = _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", telefone="11987654321")
    db_conn.execute(
        """INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, data_revogacao)
           VALUES (?, '(11) 98765-4321', 0, 'manual', '2026-01-01 00:00:00')""",
        (pessoa_id,),
    )
    db_conn.commit()

    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens["optins_registrados"] == 0
    assert any(o.severidade == "aviso" for o in ocorrencias)
    ativos = db_conn.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = ? AND optin = 1", (pessoa_id,))
    assert ativos.fetchone()[0] == 0


def test_paciente_cuja_pessoa_veio_no_mesmo_lote_nao_duplica_consentimento(tmp_path, db_conn, lote_id):
    cabecalho_pessoas = (
        "id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        "cep;logradouro;numero;complemento;bairro;cidade;estado"
    )
    caminho_pessoas = escrever_csv(
        tmp_path, "01_pessoas.csv", cabecalho_pessoas, ["P1;66666666666;Pessoa Teste;;;;11987654321;;;;;;;"]
    )
    contagens_pessoas, _ = loader_pessoas.carregar(caminho_pessoas, lote_id, db_conn)
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ["1;P1;;"])
    contagens, ocorrencias = loader_pacientes.carregar(caminho, lote_id, db_conn)

    assert contagens_pessoas["inseridos"] == 1
    assert contagens == {"inseridos": 1, "ignorados": 0, "optins_registrados": 0}
    assert not [o for o in ocorrencias if o.severidade in ("erro", "aviso")]
    linhas = db_conn.execute("SELECT numero_telefone, optin, origem FROM wapp_optin").fetchall()
    assert [tuple(linha) for linha in linhas] == [("+5511987654321", 1, "importacao")]


def test_observacoes_do_paciente_com_html_e_entidades_viram_texto(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1")
    caminho = escrever_csv(tmp_path, "02_pacientes.csv", _CABECALHO, ['1;P1;COD-1;"<i>Al&eacute;rgico</i> a dipirona"'])
    loader_pacientes.carregar(caminho, lote_id, db_conn)
    assert db_conn.execute("SELECT observacoes FROM pacientes").fetchone()["observacoes"] == "Alérgico a dipirona"
