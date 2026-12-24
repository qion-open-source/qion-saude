"""Item 19.167: as telas de agendamento usam o dono da agenda, não o usuário logado."""

import json
import re
from datetime import date, timedelta

import pytest

from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel

_CAMPO_RESPONSAVEL = re.compile(r'name="usuario_id_responsavel" id="usuario_id_responsavel"\s+value="([^"]*)"')


def _dono_com_duracao_de_50_minutos(db) -> int:
    uid = criar_usuario_com_papel(db, "profissional", "dono-19167@teste.com")
    db.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (?, 'Teste')", (uid,))
    for dia in range(1, 8):
        db.execute(
            "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)"
            " VALUES (?, ?, '07:00', '23:00', 50)",
            (uid, dia),
        )
    db.commit()
    return uid


def _agendamento_do_dono(db, dono_id: int, status: str = "agendado") -> tuple[int, str]:
    dia = (date.today() + timedelta(days=7)).isoformat()
    cur = db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)"
        " VALUES (?, 1, ?, ?, ?, 'atendimento')",
        (dono_id, f"{dia}T09:00:00", f"{dia}T09:30:00", status),
    )
    db.commit()
    return cur.lastrowid, dia


def _dados_da_tela(html: str, id_script: str) -> dict:
    achado = re.search(rf'<script type="application/json" id="{id_script}">(.*?)</script>', html, re.S)
    assert achado, id_script
    return json.loads(achado.group(1))


def _duracao_do_dono(dados: dict) -> set:
    return set(dados["duracao_por_dia"].values())


@pytest.mark.parametrize("papel", ["administrador", "colaborador"])
def test_reaproveitar_horario_leva_o_dono_da_agenda(client_autenticado, db_conn_com_dados, papel):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)
    ag_id, dia = _agendamento_do_dono(db_conn_com_dados, dono_id, status="cancelado")
    if papel == "colaborador":
        colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-19167@teste.com")
        client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))

    resp = client_autenticado.get(f"/atendimento/{ag_id}")

    assert resp.status_code == 200
    assert "Reaproveitar Horário" in resp.text
    assert f"/atendimento/novo?usuario_id_responsavel={dono_id}&inicio={dia}T09:00:00&fim={dia}T09:30:00" in resp.text


def test_novo_com_o_dono_do_link_usa_a_duracao_dele(client_autenticado, db_conn_com_dados):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)

    resp = client_autenticado.get(f"/atendimento/novo?usuario_id_responsavel={dono_id}")

    assert resp.status_code == 200
    assert _CAMPO_RESPONSAVEL.search(resp.text).group(1) == str(dono_id)
    assert _duracao_do_dono(_dados_da_tela(resp.text, "dados-agendamentos-form")) == {50}


def test_novo_com_o_dono_do_link_sem_horarios_deixa_o_profissional_em_branco(client_autenticado, db_conn_com_dados):
    for dia in range(1, 8):
        db_conn_com_dados.execute(
            "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)"
            " VALUES (1, ?, '07:00', '23:00', 30)",
            (dia,),
        )
    inapto_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "inapto-19167@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id) VALUES (?)", (inapto_id,))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/atendimento/novo?usuario_id_responsavel={inapto_id}")

    assert resp.status_code == 200
    assert _CAMPO_RESPONSAVEL.search(resp.text).group(1) == ""


def test_novo_que_volta_com_erro_usa_a_duracao_do_profissional_escolhido(client_autenticado, db_conn_com_dados):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)
    dia = (date.today() + timedelta(days=7)).isoformat()

    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "usuario_id_responsavel": str(dono_id),
            "data_hora_inicio": f"{dia}T10:00",
            "data_hora_fim": f"{dia}T09:00",
        },
    )

    assert resp.status_code == 422
    assert _duracao_do_dono(_dados_da_tela(resp.text, "dados-agendamentos-form")) == {50}


def test_detalhes_usa_a_duracao_do_dono_no_remarcar(client_autenticado, db_conn_com_dados):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)
    ag_id, _ = _agendamento_do_dono(db_conn_com_dados, dono_id)

    resp = client_autenticado.get(f"/atendimento/{ag_id}")

    assert resp.status_code == 200
    assert _duracao_do_dono(_dados_da_tela(resp.text, "dados-agendamentos-detalhes")) == {50}


def test_editar_usa_a_duracao_do_dono(client_autenticado, db_conn_com_dados):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)
    ag_id, _ = _agendamento_do_dono(db_conn_com_dados, dono_id)

    resp = client_autenticado.get(f"/atendimento/{ag_id}/editar")

    assert resp.status_code == 200
    assert _duracao_do_dono(_dados_da_tela(resp.text, "dados-agendamentos-form")) == {50}


def test_editar_que_volta_com_erro_usa_a_duracao_do_dono(client_autenticado, db_conn_com_dados):
    dono_id = _dono_com_duracao_de_50_minutos(db_conn_com_dados)
    ag_id, dia = _agendamento_do_dono(db_conn_com_dados, dono_id)

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={"data_hora_inicio": f"{dia}T10:00", "data_hora_fim": f"{dia}T09:00"},
    )

    assert resp.status_code == 422
    assert _duracao_do_dono(_dados_da_tela(resp.text, "dados-agendamentos-form")) == {50}
