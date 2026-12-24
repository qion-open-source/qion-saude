import pytest

from app.repositories import atendimento as repo_atendimento
from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_agendamentos
from app.services.implantacao.parser import ErroArquivoPacote
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = (
    "id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;"
    "observacoes;status;operadora_id_legado"
)
_CABECALHO_ANTIGO = "id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status"


def _criar_usuario_mapeado(db_conn, lote_id, id_legado="PROF1") -> int:
    senha_hash = senha_hash_teste()
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Profissional', '10101010101', 'prof@t.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'prof@t.com', ?)", (senha_hash,))
    db_conn.commit()
    usuario_id = db_conn.execute("SELECT id FROM usuarios").fetchone()["id"]
    repo_impl.registrar_mapa(lote_id, "profissionais", id_legado, usuario_id, db_conn)
    db_conn.commit()
    return usuario_id


def _criar_paciente_mapeado(db_conn, lote_id, id_legado="PAC1", telefone=None) -> int:
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) VALUES ('Paciente', '20202020202', 'pac@t.com', ?)",
        (telefone,),
    )
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='20202020202'").fetchone()["id"]
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,))
    paciente_id = db_conn.execute("SELECT id FROM pacientes WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "pacientes", id_legado, paciente_id, db_conn)
    db_conn.commit()
    return paciente_id


def _criar_templates_wapp(db_conn):
    db_conn.execute(
        """INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
           VALUES ('tpl-conf', 'confirmacao', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'confirmacao_agendamento')"""
    )
    db_conn.execute(
        """INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
           VALUES ('tpl-lemb', 'lembrete', 'pt_BR', 'UTILITY', 'APPROVED', '[]', 'lembrete_consulta')"""
    )
    db_conn.commit()


def _criar_operadora_mapeada(db_conn, lote_id, id_legado="OP1", nome="Bradesco Saúde") -> int:
    cur = db_conn.execute("INSERT INTO operadoras (nome) VALUES (?)", (nome,))
    operadora_id = cur.lastrowid
    db_conn.commit()
    repo_impl.registrar_mapa(lote_id, "operadoras", id_legado, operadora_id, db_conn)
    db_conn.commit()
    return operadora_id


def test_insere_agendamento_concluido(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT tipo, status, usuario_id FROM agendamentos").fetchone()
    assert row["tipo"] == "atendimento"
    assert row["status"] == "concluido"
    assert row["usuario_id"] == usuario_id


def test_preserva_status_agendado_do_legado(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;agendado;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT status FROM agendamentos").fetchone()
    assert row["status"] == "agendado"


def test_status_vazio_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path, "04_agendamentos.csv", _CABECALHO, ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;;"]
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "mensagens_enfileiradas": 0}
    assert any(o.campo == "status" for o in ocorrencias)
    total = db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    assert total == 0


def test_status_desconhecido_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;invalido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "mensagens_enfileiradas": 0}
    assert any(o.campo == "status" for o in ocorrencias)
    total = db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    assert total == 0


@pytest.mark.parametrize("status", sorted(loader_agendamentos._STATUS_VALIDOS))
def test_aceita_todos_os_status_validos(tmp_path, db_conn, lote_id, status):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        [f"1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;{status};"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT status FROM agendamentos").fetchone()
    assert row["status"] == status


def test_profissional_nao_mapeado_gera_erro(tmp_path, db_conn, lote_id):
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF-INEXISTENTE;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "mensagens_enfileiradas": 0}
    assert any(o.campo == "usuario_id_legado" for o in ocorrencias)


def test_paciente_nao_encontrado_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;INEXISTENTE;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "mensagens_enfileiradas": 0}
    assert any(o.campo == "paciente_id_legado" for o in ocorrencias)


def test_data_fim_antes_de_inicio_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 11:00:00;2020-01-01 10:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_hora_fim" for o in ocorrencias)


def test_formato_data_invalido_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path, "04_agendamentos.csv", _CABECALHO, ["1;PROF1;PAC1;01/01/2020;01/01/2020;;concluido;"]
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_hora_inicio" for o in ocorrencias)


def test_data_inicio_inexistente_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-02-30 10:00:00;2020-03-01 11:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_hora_inicio" and o.severidade == "erro" for o in ocorrencias)
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0


def test_hora_fim_inexistente_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 25:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_hora_fim" and o.severidade == "erro" for o in ocorrencias)


def test_data_futura_inexistente_com_status_agendado_gera_erro_sem_excecao(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2099-02-30 10:00:00;2099-02-30 11:00:00;;agendado;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.severidade == "erro" for o in ocorrencias)


def test_sobreposicao_de_horario_gera_aviso_e_nao_bloqueia(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        [
            "1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Primeiro;concluido;",
            "2;PROF1;PAC1;2020-01-01 10:30:00;2020-01-01 11:30:00;Sobreposto;concluido;",
        ],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 2, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert any(o.severidade == "aviso" for o in ocorrencias)
    total = db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    assert total == 2


def test_operadora_id_legado_vazio_grava_null(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT operadora_id FROM agendamentos").fetchone()
    assert row["operadora_id"] is None


def test_operadora_id_legado_preenchido_e_resolvido(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    operadora_id = _criar_operadora_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;OP1"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0, "mensagens_enfileiradas": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute("SELECT operadora_id FROM agendamentos").fetchone()
    assert row["operadora_id"] == operadora_id


def test_operadora_id_legado_nao_mapeado_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;OP-INEXISTENTE"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1, "mensagens_enfileiradas": 0}
    assert any(o.campo == "operadora_id_legado" for o in ocorrencias)
    total = db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    assert total == 0


def test_cabecalho_antigo_sem_coluna_operadora_e_rejeitado(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO_ANTIGO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido"],
    )
    with pytest.raises(ErroArquivoPacote):
        loader_agendamentos.carregar(caminho, lote_id, db_conn)


# ----------------------------------------------------------------------------
# Mensagens em mensagem_fila (D3)
# ----------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["agendado", "confirmado"])
def test_agenda_futura_enfileira_so_o_lembrete(tmp_path, db_conn, lote_id, status):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id, telefone="11987654321")
    _criar_templates_wapp(db_conn)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        [f"1;PROF1;PAC1;2030-06-10 10:00:00;2030-06-10 11:00:00;;{status};"],
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)

    assert contagens["mensagens_enfileiradas"] == 1
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    agendamento_id = db_conn.execute("SELECT id FROM agendamentos").fetchone()["id"]
    mensagens = db_conn.execute("SELECT finalidade, template_params FROM mensagem_fila ORDER BY id").fetchall()
    assert [msg["finalidade"] for msg in mensagens] == ["lembrete_consulta"]
    assert f'"agendamento_id": {agendamento_id}' in mensagens[0]["template_params"]


def test_agendado_no_passado_nao_enfileira_mensagem(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id, telefone="11987654321")
    _criar_templates_wapp(db_conn)
    caminho = escrever_csv(
        tmp_path, "04_agendamentos.csv", _CABECALHO, ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;;agendado;"]
    )
    contagens, _ = loader_agendamentos.carregar(caminho, lote_id, db_conn)

    assert contagens["mensagens_enfileiradas"] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


@pytest.mark.parametrize(
    "periodo_e_status",
    ["2020-01-01 10:00:00;2020-01-01 11:00:00;;confirmado", "2030-06-10 10:00:00;2030-06-10 11:00:00;;em_espera"],
)
def test_confirmado_no_passado_ou_outro_status_nao_enfileira_mensagem(tmp_path, db_conn, lote_id, periodo_e_status):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id, telefone="11987654321")
    _criar_templates_wapp(db_conn)
    caminho = escrever_csv(tmp_path, "04_agendamentos.csv", _CABECALHO, [f"1;PROF1;PAC1;{periodo_e_status};"])
    contagens, _ = loader_agendamentos.carregar(caminho, lote_id, db_conn)

    assert contagens["mensagens_enfileiradas"] == 0
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_agendado_futuro_sem_telefone_nao_enfileira_mensagem(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id, telefone=None)
    _criar_templates_wapp(db_conn)
    caminho = escrever_csv(
        tmp_path, "04_agendamentos.csv", _CABECALHO, ["1;PROF1;PAC1;2030-06-10 10:00:00;2030-06-10 11:00:00;;agendado;"]
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)

    assert contagens["mensagens_enfileiradas"] == 0
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_agendado_futuro_sem_template_nao_enfileira_mensagem(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id, telefone="11987654321")
    caminho = escrever_csv(
        tmp_path, "04_agendamentos.csv", _CABECALHO, ["1;PROF1;PAC1;2030-06-10 10:00:00;2030-06-10 11:00:00;;agendado;"]
    )
    contagens, ocorrencias = loader_agendamentos.carregar(caminho, lote_id, db_conn)

    assert contagens["mensagens_enfileiradas"] == 0
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_observacoes_com_html_e_entidades_viram_texto(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ['1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;"<b>Retorno</b> &amp; revis&atilde;o";concluido;'],
    )
    loader_agendamentos.carregar(caminho, lote_id, db_conn)
    assert db_conn.execute("SELECT observacoes FROM agendamentos").fetchone()["observacoes"] == "Retorno & revisão"


def test_grava_data_hora_no_formato_da_agenda(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-01 10:00:00;2020-01-01 11:00:00;Obs;concluido;"],
    )
    loader_agendamentos.carregar(caminho, lote_id, db_conn)
    row = db_conn.execute("SELECT data_hora_inicio, data_hora_fim FROM agendamentos").fetchone()
    assert (row["data_hora_inicio"], row["data_hora_fim"]) == ("2020-01-01T10:00", "2020-01-01T11:00")


def test_importado_aparece_na_agenda_do_dia_e_bloqueia_o_horario(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario_mapeado(db_conn, lote_id)
    _criar_paciente_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "04_agendamentos.csv",
        _CABECALHO,
        ["1;PROF1;PAC1;2020-01-06 08:00:00;2020-01-06 08:30:00;Obs;agendado;"],
    )
    loader_agendamentos.carregar(caminho, lote_id, db_conn)
    # Faixa do dia como o FullCalendar envia na visão Dia (início do dia com fuso).
    dia = repo_atendimento.listar_agendamentos(
        usuario_id, "2020-01-06T00:00:00-03:00", "2020-01-07T00:00:00-03:00", db_conn
    )
    assert len(dia) == 1
    assert repo_atendimento.verificar_conflito_usuario(
        usuario_id, "2020-01-06T08:10", "2020-01-06T08:20", None, db_conn
    )
    assert not repo_atendimento.verificar_conflito_usuario(
        usuario_id, "2020-01-06T08:30", "2020-01-06T09:00", None, db_conn
    )
