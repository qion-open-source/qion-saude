import pytest

from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_prontuarios
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim"


def _criar_usuario(db_conn) -> int:
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '50505050505', 'p@t.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', ?)", (senha_hash,))
    db_conn.commit()
    return db_conn.execute("SELECT id FROM usuarios").fetchone()["id"]


def _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '60606060606', 'pac@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='60606060606'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    db_conn.execute(
        """INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
           VALUES (?, ?, 'atendimento', '2020-01-01 10:00:00', '2020-01-01 11:00:00', 'concluido')""",
        (usuario_id, paciente_id),
    )
    agendamento_id = db_conn.execute("SELECT id FROM agendamentos").fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "agendamentos", "AG1", agendamento_id, db_conn)
    repo_impl.registrar_mapa(lote_id, "pacientes", "PAC1", paciente_id, db_conn)
    db_conn.commit()


def test_insere_prontuario_nao_assinado(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path, "07_prontuarios.csv", _CABECALHO, ['1;AG1;PAC1;"<p>Evolução</p>";2020-01-01;10:00;11:00']
    )
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT assinado, conteudo FROM prontuarios").fetchone()
    assert row["assinado"] == 0
    assert "<p>Evolução</p>" in row["conteudo"]


def test_agendamento_orfao_gera_erro_d3(tmp_path, db_conn, lote_id):
    _criar_usuario(db_conn)
    caminho = escrever_csv(tmp_path, "07_prontuarios.csv", _CABECALHO, ["1;INEXISTENTE;PAC1;<p>Texto</p>;2020-01-01;;"])
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "agendamento_id_legado" for o in ocorrencias)


def test_conteudo_ausente_gera_erro(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(tmp_path, "07_prontuarios.csv", _CABECALHO, ["1;AG1;PAC1;;2020-01-01;;"])
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "conteudo" for o in ocorrencias)


def test_data_atendimento_ausente_gera_erro(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(tmp_path, "07_prontuarios.csv", _CABECALHO, ["1;AG1;PAC1;<p>Texto</p>;;;"])
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_atendimento" for o in ocorrencias)


def test_conteudo_remove_script_preserva_marcacao(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path, "07_prontuarios.csv", _CABECALHO, ['1;AG1;PAC1;"<p>Texto</p><script>alert(1)</script>";2020-01-01;;']
    )
    loader_prontuarios.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT conteudo FROM prontuarios").fetchone()
    assert "<p>Texto</p>" in row["conteudo"]
    assert "<script>" not in row["conteudo"]


@pytest.mark.parametrize("data_atendimento", ["01/03/2024", "2024-02-30"])
def test_data_atendimento_invalida_gera_erro(tmp_path, db_conn, lote_id, data_atendimento):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path, "07_prontuarios.csv", _CABECALHO, [f"1;AG1;PAC1;<p>Texto</p>;{data_atendimento};;"]
    )
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "data_atendimento" and o.severidade == "erro" for o in ocorrencias)


@pytest.mark.parametrize(("campo", "valor"), [("hora_inicio", "10h"), ("hora_fim", "25:00")])
def test_hora_invalida_gera_erro(tmp_path, db_conn, lote_id, campo, valor):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    horas = {"hora_inicio": "", "hora_fim": "", campo: valor}
    caminho = escrever_csv(
        tmp_path,
        "07_prontuarios.csv",
        _CABECALHO,
        [f"1;AG1;PAC1;<p>Texto</p>;2020-01-01;{horas['hora_inicio']};{horas['hora_fim']}"],
    )
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == campo and o.severidade == "erro" for o in ocorrencias)


@pytest.mark.parametrize("hora_inicio", ["10:00:00", ""])
def test_hora_valida_ou_vazia_e_aceita(tmp_path, db_conn, lote_id, hora_inicio):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path, "07_prontuarios.csv", _CABECALHO, [f"1;AG1;PAC1;<p>Texto</p>;2020-01-01;{hora_inicio};"]
    )
    contagens, _ = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}


def test_paciente_diferente_do_agendamento_gera_erro(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro', '70707070707', 'o@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='70707070707'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    outro_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "pacientes", "PAC2", outro_id, db_conn)
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "07_prontuarios.csv", _CABECALHO, ["1;AG1;PAC2;<p>Texto</p>;2020-01-01;;"])
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    erros = [o for o in ocorrencias if o.campo == "paciente_id_legado" and o.severidade == "erro"]
    assert any("paciente do agendamento" in o.mensagem for o in erros)
    assert db_conn.execute("SELECT COUNT(*) FROM prontuarios").fetchone()[0] == 0


def test_imagem_externa_no_prontuario_e_removida_com_aviso(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path,
        "07_prontuarios.csv",
        _CABECALHO,
        ["1;AG1;PAC1;\"<p>Evolução</p><img src='https://legado.example/f.png'>\";2020-01-01;10:00;11:00"],
    )
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert db_conn.execute("SELECT conteudo FROM prontuarios").fetchone()["conteudo"] == "<p>Evolução</p>"
    assert [o.campo for o in ocorrencias if o.severidade == "aviso"] == ["conteudo"]


def test_prontuario_entre_aspas_simples_entra_sem_as_aspas_com_aviso(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    _criar_agendamento_e_paciente_mapeados(db_conn, lote_id, usuario_id)
    caminho = escrever_csv(
        tmp_path, "07_prontuarios.csv", _CABECALHO, ["1;AG1;PAC1;\"'<p>Evolução</p>'\";2020-01-01;10:00;11:00"]
    )
    contagens, ocorrencias = loader_prontuarios.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert db_conn.execute("SELECT conteudo FROM prontuarios").fetchone()["conteudo"] == "<p>Evolução</p>"
    assert [(o.severidade, o.campo) for o in ocorrencias] == [("aviso", "conteudo")]
