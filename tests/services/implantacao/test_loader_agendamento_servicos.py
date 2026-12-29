import pytest

from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_agendamento_servicos
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "agendamento_id_legado;servico_codigo;quantidade;valor_unitario"


def _criar_agendamento_mapeado(db_conn, lote_id, id_legado="AG1") -> int:
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '30303030303', 'p@t.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', ?)", (senha_hash,))
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '40404040404', 'pac@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='40404040404'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    usuario_id = db_conn.execute("SELECT id FROM usuarios").fetchone()["id"]
    db_conn.execute(
        """INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
           VALUES (?, ?, 'atendimento', '2020-01-01 10:00:00', '2020-01-01 11:00:00', 'concluido')""",
        (usuario_id, paciente_id),
    )
    agendamento_id = db_conn.execute("SELECT id FROM agendamentos").fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "agendamentos", id_legado, agendamento_id, db_conn)
    db_conn.commit()
    return agendamento_id


def test_insere_agendamento_servico(tmp_path, db_conn, lote_id):
    _criar_agendamento_mapeado(db_conn, lote_id)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, ["AG1;CONS01;2;150.0"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not ocorrencias
    row = db_conn.execute("SELECT quantidade, valor_unitario FROM agendamento_servicos").fetchone()
    assert row["quantidade"] == 2
    assert row["valor_unitario"] == 150.0


def test_agendamento_nao_encontrado_gera_erro(tmp_path, db_conn, lote_id):
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, ["INEXISTENTE;CONS01;1;10"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "agendamento_id_legado" for o in ocorrencias)


def test_servico_codigo_nao_encontrado_gera_erro(tmp_path, db_conn, lote_id):
    _criar_agendamento_mapeado(db_conn, lote_id)
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, ["AG1;INEXISTENTE;1;10"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "servico_codigo" for o in ocorrencias)


def test_quantidade_invalida_gera_erro(tmp_path, db_conn, lote_id):
    _criar_agendamento_mapeado(db_conn, lote_id)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, ["AG1;CONS01;0;10"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "quantidade" for o in ocorrencias)


def test_valor_unitario_negativo_gera_erro(tmp_path, db_conn, lote_id):
    _criar_agendamento_mapeado(db_conn, lote_id)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, ["AG1;CONS01;1;-5"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "valor_unitario" for o in ocorrencias)


@pytest.mark.parametrize("valor", ["nan", "inf", "Infinity", "1e309", "-inf"])
def test_valor_unitario_nao_finito_gera_erro(tmp_path, db_conn, lote_id, valor):
    _criar_agendamento_mapeado(db_conn, lote_id)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, [f"AG1;CONS01;1;{valor}"])
    contagens, ocorrencias = loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "valor_unitario" and o.severidade == "erro" for o in ocorrencias)
    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_servicos").fetchone()[0] == 0


# Item 25.25: as mesmas regras de valor e de quantidade das telas.
def _carregar_uma(tmp_path, db_conn, lote_id, quantidade: str, valor: str):
    _criar_agendamento_mapeado(db_conn, lote_id)
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS01', 'Consulta')")
    db_conn.commit()
    linha = f"AG1;CONS01;{quantidade};{valor}"
    caminho = escrever_csv(tmp_path, "05_agendamento_servicos.csv", _CABECALHO, [linha])
    return loader_agendamento_servicos.carregar(caminho, lote_id, db_conn)


@pytest.mark.parametrize(
    ("quantidade", "valor", "campo"),
    [
        ("1", "1000000000", "valor_unitario"),
        ("1", "1e308", "valor_unitario"),
        ("1", "-0.001", "valor_unitario"),
        ("1000", "10", "quantidade"),
        ("9" * 31, "10", "quantidade"),
    ],
    ids=["valor-acima-do-teto", "valor-enorme", "valor-negativo-pequeno", "quantidade-1000", "quantidade-31-digitos"],
)
def test_valor_e_quantidade_fora_do_limite_geram_erro(tmp_path, db_conn, lote_id, quantidade, valor, campo):
    contagens, ocorrencias = _carregar_uma(tmp_path, db_conn, lote_id, quantidade, valor)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert [(o.campo, o.severidade) for o in ocorrencias] == [(campo, "erro")]
    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_servicos").fetchone()[0] == 0


def test_valor_unitario_importado_e_gravado_em_centavos(tmp_path, db_conn, lote_id):
    contagens, _ = _carregar_uma(tmp_path, db_conn, lote_id, "999", "10.999")
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert db_conn.execute("SELECT valor_unitario FROM agendamento_servicos").fetchone()[0] == 11.0
