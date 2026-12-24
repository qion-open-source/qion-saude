from app.services.implantacao import loader_operadoras
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "id_legado;nome"


def test_insere_operadora_nova(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "09_operadoras.csv", _CABECALHO, ["1;Bradesco Saúde"])
    contagens, ocorrencias = loader_operadoras.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "reaproveitados": 0, "ignorados": 0}
    assert not ocorrencias
    row = db_conn.execute("SELECT id, ativo FROM operadoras WHERE nome='Bradesco Saúde'").fetchone()
    assert row["ativo"] == 1
    mapa = db_conn.execute(
        "SELECT id_qion FROM implantacao_mapa WHERE lote_id=? AND entidade='operadoras' AND chave_legada='1'",
        (lote_id,),
    ).fetchone()
    assert mapa["id_qion"] == row["id"]


def test_reaproveita_existente_por_nome_case_insensitive(tmp_path, db_conn, lote_id):
    cur = db_conn.execute("INSERT INTO operadoras (nome) VALUES ('Unimed')")
    operadora_id = cur.lastrowid
    db_conn.commit()

    caminho = escrever_csv(tmp_path, "09_operadoras.csv", _CABECALHO, ["1;  unimed  "])
    contagens, ocorrencias = loader_operadoras.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "reaproveitados": 1, "ignorados": 0}
    assert not ocorrencias
    assert db_conn.execute("SELECT COUNT(*) FROM operadoras").fetchone()[0] == 1

    mapa = db_conn.execute(
        "SELECT id_qion FROM implantacao_mapa WHERE lote_id=? AND entidade='operadoras' AND chave_legada='1'",
        (lote_id,),
    ).fetchone()
    assert mapa["id_qion"] == operadora_id


def test_nome_vazio_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "09_operadoras.csv", _CABECALHO, ["1;"])
    contagens, ocorrencias = loader_operadoras.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.severidade == "erro" and o.campo == "nome" for o in ocorrencias)


def test_id_legado_duplicado_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "09_operadoras.csv", _CABECALHO, ["1;Amil", "1;Amil Duplicada"])
    contagens, ocorrencias = loader_operadoras.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert contagens["ignorados"] == 1
    assert any(o.severidade == "erro" and o.campo == "id_legado" for o in ocorrencias)


def test_arquivo_so_com_cabecalho_nao_insere_nem_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "09_operadoras.csv", _CABECALHO, [])
    contagens, ocorrencias = loader_operadoras.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "reaproveitados": 0, "ignorados": 0}
    assert not ocorrencias
