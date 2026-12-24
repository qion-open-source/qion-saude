from app.services.implantacao import loader_servicos
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "codigo;descricao"


def test_insere_servico_novo(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "03_servicos.csv", _CABECALHO, ["CONS01;Consulta"])
    contagens, ocorrencias = loader_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "atualizados": 0, "ignorados": 0}
    assert not ocorrencias
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='CONS01'").fetchone()
    assert row["descricao"] == "Consulta"


def test_upsert_atualiza_existente(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Antiga')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "03_servicos.csv", _CABECALHO, ["CONS01;Nova descrição"])
    contagens, _ = loader_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "atualizados": 1, "ignorados": 0}
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='CONS01'").fetchone()
    assert row["descricao"] == "Nova descrição"


def test_servico_inativo_gera_erro(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('INA01', 'Old', 0)")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "03_servicos.csv", _CABECALHO, ["INA01;Tentativa"])
    contagens, ocorrencias = loader_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.severidade == "erro" for o in ocorrencias)


def test_codigo_repetido_com_outra_descricao_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "03_servicos.csv", _CABECALHO, ["DUP;Primeira", "DUP;Segunda"])
    contagens, ocorrencias = loader_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "atualizados": 0, "ignorados": 1}
    assert any(o.campo == "descricao" and o.severidade == "erro" for o in ocorrencias)
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='DUP'").fetchone()
    assert row["descricao"] == "Primeira"


def test_codigo_repetido_com_a_mesma_descricao_gera_aviso_e_ignora_a_linha(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "03_servicos.csv", _CABECALHO, ["DUP;Mesma", "DUP;Mesma"])
    contagens, ocorrencias = loader_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "atualizados": 0, "ignorados": 1}
    assert any(o.severidade == "aviso" for o in ocorrencias)
    assert not [o for o in ocorrencias if o.severidade == "erro"]
