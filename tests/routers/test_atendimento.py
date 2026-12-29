import io
import json
import re
from datetime import date, timedelta

import pytest
from PIL import Image

from app.repositories import atendimento as repo_atendimento
from tests.services.concorrencia import outro_pedido_na_leitura


def _criar_horario(db):
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1, 1, '07:00', '23:00', 30),
               (1, 2, '07:00', '23:00', 30),
               (1, 3, '07:00', '23:00', 30),
               (1, 4, '07:00', '23:00', 30),
               (1, 5, '07:00', '23:00', 30),
               (1, 6, '07:00', '23:00', 30),
               (1, 7, '07:00', '23:00', 30)
        """
    )
    db.commit()


def test_criar_agendamento(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-15T09:00",
            "data_hora_fim": "2026-12-15T09:30",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "/atendimento/" in resp.headers["location"]


# ── Lote 6: seleção de profissional responsável ───────────────────────────────


def _criar_profissional_com_horario(db, email: str) -> int:
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db, "profissional", email)
    db.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (?, 'Teste')", (uid,))
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (?, 1, '07:00', '23:00', 30), (?, 2, '07:00', '23:00', 30), (?, 3, '07:00', '23:00', 30),
               (?, 4, '07:00', '23:00', 30), (?, 5, '07:00', '23:00', 30), (?, 6, '07:00', '23:00', 30),
               (?, 7, '07:00', '23:00', 30)
        """,
        (uid, uid, uid, uid, uid, uid, uid),
    )
    db.commit()
    return uid


def test_form_novo_administrador_mostra_busca_com_default_proprio(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/novo")
    assert resp.status_code == 200
    assert 'id="profissional-busca"' in resp.text
    assert 'value="Profissional Teste"' in resp.text
    assert 'name="usuario_id_responsavel" id="usuario_id_responsavel"' in resp.text
    assert 'value="1">' in resp.text


def test_administrador_cria_agendamento_para_outro_profissional(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "outro-lote6@teste.com")
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-15T09:00",
            "data_hora_fim": "2026-12-15T09:30",
            "usuario_id_responsavel": str(outro_id),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == outro_id


def test_administrador_sem_profissional_cadastrado_obrigado_a_escolher(client_autenticado, db_conn_com_dados):
    # Remove o cadastro de profissional do admin de teste (criado pela fixture) —
    # simula administrador puro, sem atuação clínica própria.
    db_conn_com_dados.execute("DELETE FROM profissional WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-15T09:00",
            "data_hora_fim": "2026-12-15T09:30",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Selecione o profissional respons" in resp.text


def test_profissional_nao_ve_select_e_agenda_para_si_mesmo(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    prof_id = _criar_profissional_com_horario(db_conn_com_dados, "solo-lote6@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp_form = client_autenticado.get("/atendimento/novo")
    assert resp_form.status_code == 200
    assert 'name="usuario_id_responsavel"' not in resp_form.text

    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-15T09:00",
            "data_hora_fim": "2026-12-15T09:30",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == prof_id


def test_criar_agendamento_conflito(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    data_comum = {
        "paciente_id": "1",
        "data_hora_inicio": "2026-12-16T10:00",
        "data_hora_fim": "2026-12-16T10:30",
    }
    client_autenticado.post("/atendimento/novo", data=data_comum, follow_redirects=False)
    resp = client_autenticado.post("/atendimento/novo", data=data_comum, follow_redirects=False)
    assert resp.status_code == 409
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1


def test_transicao_status_valida(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-17T09:00",
            "data_hora_fim": "2026-12-17T09:30",
        },
        follow_redirects=False,
    )
    ag_id = db_conn_com_dados.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()["id"]
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/status",
        data={"status": "confirmado"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_transicao_status_invalida(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-18T09:00",
            "data_hora_fim": "2026-12-18T09:30",
        },
        follow_redirects=False,
    )
    ag_id = db_conn_com_dados.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()["id"]
    resp = client_autenticado.post(f"/atendimento/{ag_id}/status", data={"status": "concluido"})
    assert resp.status_code == 409


def _criar_agendamento_em_espera(db, usuario_id: int) -> int:
    db.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('S-INI', 'Serviço início', 1)")
    servico_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, 1, '2026-12-21T09:00', '2026-12-21T09:30', 'em_espera')
        """,
        (usuario_id,),
    )
    ag_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.execute("INSERT INTO agendamento_servicos (agendamento_id, servico_id) VALUES (?, ?)", (ag_id, servico_id))
    db.commit()
    return ag_id


def test_iniciar_atendimento_pelo_dono_vai_para_a_ficha(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_em_espera(db_conn_com_dados, 1)

    resp = client_autenticado.post(f"/atendimento/{ag_id}/status", data={"status": "em_atendimento"})

    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/prontuarios/agendamento/{ag_id}"


def test_iniciar_atendimento_de_outro_profissional_volta_ao_calendario(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "outro-inicio@teste.com")
    ag_id = _criar_agendamento_em_espera(db_conn_com_dados, outro_id)

    resp = client_autenticado.post(f"/atendimento/{ag_id}/status", data={"status": "em_atendimento"})

    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"].startswith("/atendimento/?view=semana&data=2026-12-21")


def test_slots_disponiveis(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/slots?data=2026-12-20&duracao=30")
    assert resp.status_code == 200


# ── Lote 7: seleção de agenda multiusuário (usuario_id_agenda) ────────────────


def test_agenda_index_um_profissional_ativo_sem_redirect(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 200


def test_agenda_index_profissional_unico_inelegivel_redireciona_para_selecao(client_autenticado):
    # usuário logado é o único profissional, mas sem usuario_horarios cadastrado — inelegível.
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento/selecionar-profissional"


def test_agenda_index_dois_profissionais_sem_usuario_id_agenda_redireciona(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    _criar_profissional_com_horario(db_conn_com_dados, "seg-prof@teste.com")
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento/selecionar-profissional"


def test_agenda_index_usuario_id_agenda_invalido_redireciona(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    _criar_profissional_com_horario(db_conn_com_dados, "seg-prof2@teste.com")
    resp = client_autenticado.get("/atendimento/?usuario_id_agenda=9999", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento/selecionar-profissional"


def test_agenda_index_profissional_ignora_usuario_id_agenda_da_query(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    prof_id = _criar_profissional_com_horario(db_conn_com_dados, "solo-agenda@teste.com")
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "outro-agenda@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.get(f"/atendimento/?usuario_id_agenda={outro_id}", follow_redirects=False)
    assert resp.status_code == 200
    dados = re.search(r'id="dados-agendamentos-calendario">(.*?)</script>', resp.text).group(1)
    assert json.loads(dados)["profissional_ativo_id"] == prof_id


def test_fundo_eventos_usa_horario_do_usuario_id_agenda_nao_do_logado(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "fundo-outro@teste.com")
    # usuário logado (id=1, administrador) não tem usuario_horarios cadastrado nesta fixture
    resp = client_autenticado.get(
        "/atendimento/fundo-eventos",
        params={
            "start": "2026-12-14T00:00:00",
            "end": "2026-12-21T00:00:00",
            "usuario_id_agenda": outro_id,
        },
    )
    assert resp.status_code == 200
    eventos = resp.json()
    assert any(e.get("backgroundColor") == "rgba(34, 197, 94, 0.13)" for e in eventos)


def test_eventos_usuario_id_agenda_nao_elegivel_retorna_vazio(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    _criar_profissional_com_horario(db_conn_com_dados, "eventos-outro@teste.com")
    resp = client_autenticado.get(
        "/atendimento/eventos",
        params={
            "start": "2026-12-14T00:00:00",
            "end": "2026-12-21T00:00:00",
            "usuario_id_agenda": 9999,
        },
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_novo_preseleciona_usuario_id_responsavel_query(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "novo-preselect@teste.com")
    resp = client_autenticado.get(f"/atendimento/novo?usuario_id_responsavel={outro_id}")
    assert resp.status_code == 200
    assert f'value="{outro_id}">' in resp.text
    assert 'value="Usuario profissional"' in resp.text


def test_listar_ativos_retorna_especialidade_identidade(db_conn_com_dados):
    from app.repositories import profissional as repo_prof

    rows = repo_prof.listar_ativos(db_conn_com_dados)
    row = next(r for r in rows if r["usuario_id"] == 1)
    assert row["especialidade"] is None
    assert row["identidade"] is None

    db_conn_com_dados.execute(
        "UPDATE profissional SET especialidade = ?, identidade = ? WHERE usuario_id = 1",
        ("Fisioterapia", "CREFITO 12345"),
    )
    db_conn_com_dados.commit()
    row2 = next(r for r in repo_prof.listar_ativos(db_conn_com_dados) if r["usuario_id"] == 1)
    assert row2["especialidade"] == "Fisioterapia"
    assert row2["identidade"] == "CREFITO 12345"


def test_selecionar_profissional_lista_ativos(client_autenticado, db_conn_com_dados):
    _criar_profissional_com_horario(db_conn_com_dados, "selecionar-lista@teste.com")
    resp = client_autenticado.get("/atendimento/selecionar-profissional")
    assert resp.status_code == 200
    assert "Selecionar Agenda Profissional" in resp.text


def test_selecionar_profissional_profissional_papel_redireciona(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    prof_id = _criar_profissional_com_horario(db_conn_com_dados, "selecionar-solo@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.get("/atendimento/selecionar-profissional", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/atendimento/"


# ── Elegibilidade de agendamento (dados profissionais + horários ativos) ──────


def _logar_como(client, usuario_id: int):
    from app.dependencies import criar_cookie_sessao

    client.cookies.set("qion_session", criar_cookie_sessao(usuario_id))


def test_index_profissional_sem_dados_profissionais_redireciona(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "sem-dados@teste.com")
    _logar_como(client_autenticado, uid)
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/profissional/?pendencia=agendamento"


def test_index_profissional_sem_horarios_redireciona(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "sem-horario@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id) VALUES (?)", (uid,))
    db_conn_com_dados.commit()
    _logar_como(client_autenticado, uid)
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/horarios?pendencia=agendamento"


def test_index_profissional_elegivel_nao_redireciona(client_autenticado, db_conn_com_dados):
    uid = _criar_profissional_com_horario(db_conn_com_dados, "elegivel-index@teste.com")
    _logar_como(client_autenticado, uid)
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 200


def test_get_novo_profissional_sem_dados_profissionais_redireciona(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "novo-sem-dados@teste.com")
    _logar_como(client_autenticado, uid)
    resp = client_autenticado.get("/atendimento/novo", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/profissional/?pendencia=agendamento"


def test_post_novo_profissional_sem_horarios_redireciona(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "post-sem-horario@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id) VALUES (?)", (uid,))
    db_conn_com_dados.commit()
    _logar_como(client_autenticado, uid)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-15T09:00",
            "data_hora_fim": "2026-12-15T09:30",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/horarios?pendencia=agendamento"


def test_selecionar_profissional_empty_state_quando_nenhum_elegivel(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/atendimento/selecionar-profissional")
    assert resp.status_code == 200
    assert "Nenhum profissional elegível" in resp.text


def test_selecionar_profissional_omite_inelegivel(client_autenticado, db_conn_com_dados):
    _criar_profissional_com_horario(db_conn_com_dados, "selecionar-elegivel@teste.com")
    # usuário base (id=1) permanece sem usuario_horarios nesta fixture — inelegível
    resp = client_autenticado.get("/atendimento/selecionar-profissional")
    assert resp.status_code == 200
    assert '<span class="selecionar-profissional-nome">Profissional Teste</span>' not in resp.text


def test_buscar_profissionais_omite_inelegivel_sem_horario(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET identidade = 'CRM-999' WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/atendimento/profissionais/buscar", params={"q": "999"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_post_novo_rejeita_responsavel_inelegivel_dom_adulterado(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "inelegivel-post@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id) VALUES (?)", (uid,))
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "usuario_id_responsavel": str(uid),
            "data_hora_inicio": "2026-12-16T09:00",
            "data_hora_fim": "2026-12-16T09:30",
        },
    )
    assert resp.status_code == 422


# ── checagem de dono (Lote 3) — profissional não acessa agendamento de outro ──


def _criar_agendamento_de(db, usuario_id: int) -> int:
    # Item 19.150: data relativa a hoje; data fixa vence a janela de reenvio (até 1 h antes do início).
    dia = (date.today() + timedelta(days=7)).isoformat()
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)
        VALUES (?, 1, ?, ?, 'agendado', 'atendimento')
        """,
        (usuario_id, f"{dia}T09:00:00", f"{dia}T09:30:00"),
    )
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_detalhes_profissional_nao_acessa_agendamento_de_outro(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 403


def test_detalhes_dono_profissional_acessa_proprio_agendamento(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono2@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200


def test_detalhes_administrador_acessa_agendamento_de_qualquer_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono3@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, dono_id)

    # client_autenticado já está logado como usuario_id=1, papel administrador (fixture db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200


def test_listagem_agendamentos_profissional_ve_so_os_proprios(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono4@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro4@teste.com")
    _criar_agendamento_de(db_conn_com_dados, dono_id)
    _criar_agendamento_de(db_conn_com_dados, outro_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    resp = client_autenticado.get("/agendamentos/buscar")
    assert resp.status_code == 200
    assert resp.text.count("ag-row-") == 1

    # sessão administrador (usuario 1, fixture db_conn_com_dados) vê os dois
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(1))
    resp_admin = client_autenticado.get("/agendamentos/buscar")
    assert resp_admin.status_code == 200
    assert resp_admin.text.count("ag-row-") == 2


# ── profissional responsável em detalhes/editar/busca ──────────────────────────


def test_detalhes_exibe_profissional_responsavel_nome_curto(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_detalhes_exibe_identidade_profissional_quando_presente(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET identidade = 'CRM-321' WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "CRM-321" in resp.text


def test_editar_exibe_profissional_responsavel_desabilitado_para_qualquer_papel(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/editar")
    assert resp.status_code == 200
    assert 'id="profissional-responsavel-display"' in resp.text
    assert "disabled" in resp.text
    assert "Profissional Teste" in resp.text
    assert 'name="usuario_id_responsavel"' not in resp.text


def test_editar_profissional_ve_campo_profissional_responsavel_desabilitado(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    dono_id = _criar_profissional_com_horario(db_conn_com_dados, "dono-editar@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, dono_id)
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    resp = client_autenticado.get(f"/atendimento/{ag_id}/editar")
    assert resp.status_code == 200
    assert 'id="profissional-responsavel-display"' in resp.text
    assert 'name="usuario_id_responsavel"' not in resp.text


def test_post_editar_ignora_usuario_id_responsavel_forjado(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    ag = db_conn_com_dados.execute(
        "SELECT data_hora_inicio, data_hora_fim FROM agendamentos WHERE id = ?", (ag_id,)
    ).fetchone()
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "forjado@teste.com")
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "data_hora_inicio": ag["data_hora_inicio"],
            "data_hora_fim": ag["data_hora_fim"],
            "usuario_id_responsavel": str(outro_id),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["usuario_id"] == 1


def test_buscar_profissionais_menos_de_dois_caracteres_retorna_vazio(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/atendimento/profissionais/buscar", params={"q": "p"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_buscar_profissionais_encontra_por_nome_ou_identidade(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    _criar_profissional_com_horario(db_conn_com_dados, "busca-prof@teste.com")
    db_conn_com_dados.execute("UPDATE profissional SET identidade = 'CRM-777' WHERE usuario_id = 1")
    db_conn_com_dados.commit()

    resp_nome = client_autenticado.get("/atendimento/profissionais/buscar", params={"q": "Profissional"})
    assert resp_nome.status_code == 200
    nomes = [p["nome"] for p in resp_nome.json()]
    assert "Profissional Teste" in nomes

    resp_identidade = client_autenticado.get("/atendimento/profissionais/buscar", params={"q": "777"})
    assert resp_identidade.status_code == 200
    ids = [p["id"] for p in resp_identidade.json()]
    assert ids == [1]


def test_buscar_profissionais_nao_retorna_inativo(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional_com_horario(db_conn_com_dados, "inativo-prof@teste.com")
    db_conn_com_dados.execute("UPDATE profissional SET ativo = 0 WHERE usuario_id = ?", (outro_id,))
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/atendimento/profissionais/buscar", params={"q": "Usuario"})
    assert resp.status_code == 200
    ids = [p["id"] for p in resp.json()]
    assert outro_id not in ids


# ── helpers para testes de optin ──────────────────────────────────────────────


def _criar_agendamento_futuro(db):
    _criar_horario(db)
    # Item 19.150: data relativa a hoje; data fixa vence a janela de reenvio (até 1 h antes do início).
    dia = (date.today() + timedelta(days=7)).isoformat()
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, 'atendimento', ?, ?, 'agendado')
        """,
        (f"{dia}T09:00:00", f"{dia}T09:30:00"),
    )
    db.commit()
    return db.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()["id"]


def _setar_telefone_paciente(db, telefone):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (telefone,))
    db.commit()


def _inserir_optin(db, optin: int):
    db.execute(
        """
        INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem)
        VALUES (2, '(11) 91234-5678', ?, 'manual')
        """,
        (optin,),
    )
    db.commit()


def _inserir_template_wapp(db, finalidade: str, nome: str):
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}]', ?)
        """,
        (f"tpl-{finalidade}", nome, finalidade),
    )
    db.commit()


def _inserir_templates_reenvio(db):
    _inserir_template_wapp(db, "confirmacao_agendamento", "tpl_confirmacao")
    _inserir_template_wapp(db, "lembrete_consulta", "tpl_lembrete")


# ── testes de detalhes com optin ──────────────────────────────────────────────


def test_detalhes_sem_telefone_nao_exibe_botoes_reenvio(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Reenviar confirmação" not in resp.text
    assert "Conceder consentimento" not in resp.text


# ── pacientes.codigo ───────────────────────────────────────────────────────────


def test_detalhes_agendamento_mostra_codigo_quando_existe(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pacientes SET codigo = 'PAC-AG' WHERE id = 1")
    db_conn_com_dados.commit()
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "PAC-AG" in resp.text


def test_detalhes_agendamento_omite_codigo_quando_ausente(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert '<td class="text-muted">Código</td>' not in resp.text


def test_detalhes_agendamento_status_fica_abaixo_do_nome_e_fora_do_h1(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    h1 = resp.text.split("<h1>", 1)[1].split("</h1>", 1)[0]
    assert h1 == "Paciente Teste"
    assert '<div class="page-header page-header-quebra">' in resp.text
    subtitulo = resp.text.split('<p class="page-header-subtitulo">', 1)[1].split("</p>", 1)[0]
    assert '<span class="status-badge status-agendado">' in subtitulo


def test_buscar_pacientes_por_codigo(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pacientes SET codigo = 'BUSCA-COD' WHERE id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.post("/atendimento/pacientes/buscar", data={"q": "BUSCA-COD"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["nome"] == "Paciente Teste"


def test_detalhes_com_telefone_sem_optin_exibe_widget(client_autenticado, db_conn_com_dados):
    _setar_telefone_paciente(db_conn_com_dados, "(11) 91234-5678")
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Reenviar confirmação" not in resp.text
    assert "Conceder consentimento" in resp.text


def test_detalhes_com_telefone_optin_ativo_exibe_botoes_reenvio(client_autenticado, db_conn_com_dados):
    _setar_telefone_paciente(db_conn_com_dados, "(11) 91234-5678")
    _inserir_optin(db_conn_com_dados, optin=1)
    _inserir_templates_reenvio(db_conn_com_dados)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Reenviar confirmação" in resp.text
    assert "Conceder consentimento" not in resp.text


def test_detalhes_com_telefone_optin_ativo_sem_template_exibe_aviso(client_autenticado, db_conn_com_dados):
    _setar_telefone_paciente(db_conn_com_dados, "(11) 91234-5678")
    _inserir_optin(db_conn_com_dados, optin=1)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Reenviar confirmação" not in resp.text
    assert "Nenhum modelo aprovado vinculado" in resp.text

    _inserir_templates_reenvio(db_conn_com_dados)
    resp2 = client_autenticado.get(f"/atendimento/{ag_id}")
    assert "Reenviar confirmação" in resp2.text
    assert "Nenhum modelo aprovado vinculado" not in resp2.text


def test_optin_conceder_retorna_botoes_reenvio(client_autenticado, db_conn_com_dados):
    _setar_telefone_paciente(db_conn_com_dados, "(11) 91234-5678")
    _inserir_templates_reenvio(db_conn_com_dados)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.post(f"/atendimento/{ag_id}/optin-conceder")
    assert resp.status_code == 200
    assert "Reenviar confirmação" in resp.text
    assert "wapp-acoes" in resp.text


def test_botao_converter_tipo_sem_atributo_que_nenhum_script_le(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    dia = (date.today() + timedelta(days=7)).isoformat()
    db_conn_com_dados.execute(
        "UPDATE agendamentos SET data_hora_inicio = ?, data_hora_fim = ? WHERE id = ?",
        (f"{dia}T09:00:00", f"{dia}T09:30:00", ag_id),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert 'id="btn-converter-tipo"' in resp.text
    assert "data-tipo-destino" not in resp.text


# ── preview_anexo ────────────────────────────────────────────────────────────


def test_preview_sem_caminho_preview_serve_arquivo_original(
    client_autenticado, db_conn_com_dados, tmp_path, monkeypatch
):
    from app.services import atendimento as svc

    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, "PNG")
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("foto.png", buf.getvalue(), "image/png")},
    )
    assert resp.status_code == 200
    anexo_id = db_conn_com_dados.execute("SELECT id FROM agendamento_anexos").fetchone()["id"]
    resp2 = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/preview")
    assert resp2.status_code == 200
    assert resp2.headers["content-type"] == "image/png"


def test_preview_serve_webp_quando_ha_previa(client_autenticado, db_conn_com_dados, tmp_path, monkeypatch):
    import pillow_heif

    from app.services import atendimento as svc

    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    heif_file = pillow_heif.from_pillow(Image.new("RGB", (10, 10), "blue"))
    buf = io.BytesIO()
    heif_file.save(buf, quality=80)
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("foto.heic", buf.getvalue(), "image/heic")},
    )
    assert resp.status_code == 200
    anexo_id = db_conn_com_dados.execute("SELECT id FROM agendamento_anexos").fetchone()["id"]
    resp2 = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/preview")
    assert resp2.status_code == 200
    assert resp2.headers["content-type"] == "image/webp"
    assert resp2.headers.get("cache-control") == "private, no-store"


# ── prévia de PDF no navegador (item 1.32) ─────────────────────────────────


def _criar_anexo_pdf(db, ag_id: int, tmp_path) -> int:
    arquivo = tmp_path / "laudo.pdf"
    arquivo.write_bytes(b"%PDF-1.4\n%%EOF\n")
    cur = db.execute(
        "INSERT INTO agendamento_anexos (agendamento_id, nome_arquivo_original, nome_arquivo_armazenado, "
        "caminho_arquivo, mime_type, tamanho_bytes) VALUES (?, 'laudo.pdf', 'laudo.pdf', ?, 'application/pdf', ?)",
        (ag_id, str(arquivo), arquivo.stat().st_size),
    )
    db.commit()
    return cur.lastrowid


def test_preview_pdf_abre_no_navegador(client_autenticado, db_conn_com_dados, tmp_path):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    anexo_id = _criar_anexo_pdf(db_conn_com_dados, ag_id, tmp_path)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/preview")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"].startswith("inline")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_baixar_pdf_segue_como_download(client_autenticado, db_conn_com_dados, tmp_path):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    anexo_id = _criar_anexo_pdf(db_conn_com_dados, ag_id, tmp_path)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/baixar")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment")
    assert resp.headers.get("cache-control") == "private, no-store"


def test_detalhe_agendamento_mostra_visualizar_para_imagem_e_pdf(client_autenticado, db_conn_com_dados, tmp_path):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    png_id = _criar_anexo_png(db_conn_com_dados, ag_id, tmp_path)
    pdf_id = _criar_anexo_pdf(db_conn_com_dados, ag_id, tmp_path)
    csv_id = db_conn_com_dados.execute(
        "INSERT INTO agendamento_anexos (agendamento_id, nome_arquivo_original, nome_arquivo_armazenado, "
        "caminho_arquivo, mime_type, tamanho_bytes) VALUES (?, 'lista.csv', 'lista.csv', '/tmp/lista.csv', "
        "'text/csv', 3)",
        (ag_id,),
    ).lastrowid
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert f'data-galeria-src="/atendimento/{ag_id}/anexos/{png_id}/preview"' in resp.text
    assert f'data-galeria-src="/atendimento/{ag_id}/anexos/{pdf_id}/preview"' in resp.text
    assert 'data-galeria-tipo="pdf"' in resp.text
    assert f"/anexos/{csv_id}/preview" not in resp.text
    assert 'id="galeria-viewer"' in resp.text
    assert "/static/js/pages/perfil-clinico-galeria.js" in resp.text
    assert "/static/css/galeria-viewer.css" in resp.text


# ── anexos de agendamento pelo Perfil Clínico (item 1.27) ──────────────────


def _criar_anexo_png(db, ag_id: int, tmp_path) -> int:
    arquivo = tmp_path / "foto.png"
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, "PNG")
    arquivo.write_bytes(buf.getvalue())
    cur = db.execute(
        "INSERT INTO agendamento_anexos (agendamento_id, nome_arquivo_original, nome_arquivo_armazenado, "
        "caminho_arquivo, mime_type, tamanho_bytes) VALUES (?, 'foto.png', 'foto.png', ?, 'image/png', ?)",
        (ag_id, str(arquivo), arquivo.stat().st_size),
    )
    db.commit()
    return cur.lastrowid


def _anexo_de_outro_profissional(client, db, tmp_path, com_agendamento: bool) -> tuple[int, int]:
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db, "profissional", "dono-anexo@teste.com")
    leitor_id = criar_usuario_com_papel(db, "profissional", "leitor-anexo@teste.com")
    ag_id = _criar_agendamento_de(db, dono_id)
    if com_agendamento:
        _criar_agendamento_de(db, leitor_id)
    anexo_id = _criar_anexo_png(db, ag_id, tmp_path)
    client.cookies.set("qion_session", criar_cookie_sessao(leitor_id))
    return ag_id, anexo_id


def test_preview_anexo_de_outro_profissional_abre_com_agendamento_no_paciente(
    client_autenticado, db_conn_com_dados, tmp_path
):
    ag_id, anexo_id = _anexo_de_outro_profissional(client_autenticado, db_conn_com_dados, tmp_path, True)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/preview")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"


def test_baixar_anexo_de_outro_profissional_abre_com_agendamento_no_paciente(
    client_autenticado, db_conn_com_dados, tmp_path
):
    ag_id, anexo_id = _anexo_de_outro_profissional(client_autenticado, db_conn_com_dados, tmp_path, True)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/baixar")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"


def test_anexo_de_outro_profissional_responde_403_sem_agendamento_no_paciente(
    client_autenticado, db_conn_com_dados, tmp_path
):
    ag_id, anexo_id = _anexo_de_outro_profissional(client_autenticado, db_conn_com_dados, tmp_path, False)
    assert client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/preview").status_code == 403
    assert client_autenticado.get(f"/atendimento/{ag_id}/anexos/{anexo_id}/baixar").status_code == 403


def test_remover_anexo_de_outro_profissional_segue_bloqueado(client_autenticado, db_conn_com_dados, tmp_path):
    ag_id, anexo_id = _anexo_de_outro_profissional(client_autenticado, db_conn_com_dados, tmp_path, True)
    resp = client_autenticado.delete(f"/atendimento/{ag_id}/anexos/{anexo_id}")
    assert resp.status_code == 403
    restantes = db_conn_com_dados.execute("SELECT COUNT(*) FROM agendamento_anexos WHERE id = ?", (anexo_id,))
    assert restantes.fetchone()[0] == 1


def test_upload_anexos_rejeitado_seguido_de_sucesso_reseta_banner_erro(
    client_autenticado, db_conn_com_dados, tmp_path, monkeypatch
):
    from app.services import atendimento as svc

    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp_erro = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")},
    )
    assert resp_erro.status_code == 422
    resp_ok = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
    )
    assert resp_ok.status_code == 200
    assert 'id="anexos-erro" class="d-none' in resp_ok.text
    assert 'hx-swap-oob="true"' in resp_ok.text


def test_remover_anexo_apos_erro_reseta_banner_erro(client_autenticado, db_conn_com_dados, tmp_path, monkeypatch):
    from app.services import atendimento as svc

    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp_upload = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
    )
    assert resp_upload.status_code == 200
    anexo_id = db_conn_com_dados.execute("SELECT id FROM agendamento_anexos").fetchone()["id"]
    resp_erro = client_autenticado.post(
        f"/atendimento/{ag_id}/anexos",
        files={"arquivos": ("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")},
    )
    assert resp_erro.status_code == 422
    resp_del = client_autenticado.delete(f"/atendimento/{ag_id}/anexos/{anexo_id}")
    assert resp_del.status_code == 200
    assert 'id="anexos-erro" class="d-none' in resp_del.text
    assert 'hx-swap-oob="true"' in resp_del.text


# ── auditoria de serviços do agendamento (writes diretos via repo no router) ──


def test_incluir_editar_remover_servico_gera_registros_de_auditoria(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('S1', 'Serviço 1', 1)")
    db_conn_com_dados.commit()
    servico_id = db_conn_com_dados.execute("SELECT id FROM servicos").fetchone()["id"]

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos",
        data={"servico_id": str(servico_id), "quantidade": "1", "valor_unitario": "10,00"},
    )
    assert resp.status_code == 200
    rel_id = db_conn_com_dados.execute(
        "SELECT id FROM agendamento_servicos WHERE agendamento_id = ?", (ag_id,)
    ).fetchone()["id"]

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos/{rel_id}/editar",
        data={"quantidade": "2", "valor_unitario": "20,00"},
    )
    assert resp.status_code == 200

    resp = client_autenticado.post(f"/atendimento/{ag_id}/servicos/{rel_id}/remover")
    assert resp.status_code == 200

    logs = db_conn_com_dados.execute(
        "SELECT acao FROM log_auditoria WHERE entidade = 'agendamentos' AND entidade_id = ? ORDER BY id",
        (ag_id,),
    ).fetchall()
    assert [log["acao"] for log in logs] == ["UPDATE", "UPDATE", "UPDATE"]


# ── propagação do valor particular de serviços no agendamento ────────────────


def _criar_servico_catalogo(db, codigo: str, valor_unitario: float = 0.0) -> int:
    db.execute(
        "INSERT INTO servicos (codigo, descricao, ativo, exibir_agendamento, valor_unitario) VALUES (?, ?, 1, 1, ?)",
        (codigo, f"Serviço {codigo}", valor_unitario),
    )
    db.commit()
    return db.execute("SELECT id FROM servicos WHERE codigo = ?", (codigo,)).fetchone()["id"]


def _criar_operadora(db, nome: str = "Operadora Teste") -> int:
    db.execute("INSERT INTO operadoras (nome) VALUES (?)", (nome,))
    db.commit()
    return db.execute("SELECT id FROM operadoras WHERE nome = ?", (nome,)).fetchone()["id"]


def test_post_novo_particular_propaga_valor_catalogo(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "PART01", 50.0)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-20T09:00",
            "data_hora_fim": "2026-12-20T09:30",
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE servico_id = ? ORDER BY id DESC LIMIT 1",
        (servico_id,),
    ).fetchone()
    assert row["valor_unitario"] == 50.0


def test_post_novo_convenio_nao_propaga_valor_catalogo(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "CONV01", 50.0)
    operadora_id = _criar_operadora(db_conn_com_dados)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-20T10:00",
            "data_hora_fim": "2026-12-20T10:30",
            "servico_id": [str(servico_id)],
            "operadora_id": str(operadora_id),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE servico_id = ? ORDER BY id DESC LIMIT 1",
        (servico_id,),
    ).fetchone()
    assert row["valor_unitario"] == 0


def _valor_do_input(html: str, id_campo: str) -> str:
    tag = re.search(rf'<input[^>]*\bid="{id_campo}"[^>]*>', html).group(0)
    achado = re.search(r'\bvalue="([^"]*)"', tag)
    return achado.group(1) if achado else ""


def _enviar_com_horario_invertido(client, **extra):
    return client.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-21T10:30",
            "data_hora_fim": "2026-12-21T10:00",
            **extra,
        },
        follow_redirects=False,
    )


def test_post_novo_erro_mantem_id_da_operadora_escolhida(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    operadora_id = _criar_operadora(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, operadora_id=str(operadora_id))

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "operadora_id") == str(operadora_id)
    assert _valor_do_input(resp.text, "operadora-busca") == "Operadora Teste"


def test_post_novo_reenvio_depois_do_erro_grava_convenio(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "CONV02", 50.0)
    operadora_id = _criar_operadora(db_conn_com_dados)
    com_erro = _enviar_com_horario_invertido(
        client_autenticado, operadora_id=str(operadora_id), servico_id=[str(servico_id)]
    )
    assert com_erro.status_code == 422

    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-21T10:00",
            "data_hora_fim": "2026-12-21T10:30",
            "servico_id": [str(servico_id)],
            "operadora_id": _valor_do_input(com_erro.text, "operadora_id"),
        },
        follow_redirects=False,
    )

    assert resp.status_code == 303
    gravado = db_conn_com_dados.execute(
        """
        SELECT a.operadora_id, s.valor_unitario
        FROM agendamento_servicos s JOIN agendamentos a ON a.id = s.agendamento_id
        WHERE s.servico_id = ?
        """,
        (servico_id,),
    ).fetchone()
    assert (gravado["operadora_id"], gravado["valor_unitario"]) == (operadora_id, 0)


def test_post_novo_erro_com_operadora_inexistente_volta_sem_id_e_sem_nome(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, operadora_id="999999")

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "operadora_id") == ""
    assert _valor_do_input(resp.text, "operadora-busca") == ""


def test_post_novo_erro_com_profissional_inexistente_volta_sem_id(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, usuario_id_responsavel="999999")

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "usuario_id_responsavel") == ""
    assert _valor_do_input(resp.text, "profissional-busca") == ""


def test_post_novo_erro_com_paciente_inexistente_volta_sem_id(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, paciente_id="999999")

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "paciente_id") == ""
    assert _valor_do_input(resp.text, "paciente-busca") == ""


def test_post_novo_erro_mantem_id_e_nome_do_paciente(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado)

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "paciente_id") == "1"
    assert _valor_do_input(resp.text, "paciente-busca") != ""


def _marcado(html: str, id_campo: str) -> bool:
    tag = re.search(rf'<input[^>]*\bid="{id_campo}"[^>]*>', html).group(0)
    return re.search(r"\schecked(?=[\s/>=])", tag) is not None


def _texto_do_textarea(html: str, id_campo: str) -> str:
    return re.search(rf'<textarea[^>]*\bid="{id_campo}"[^>]*>(.*?)</textarea>', html, re.S).group(1)


def test_post_novo_erro_mantem_servicos_marcados(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "MANT01")

    resp = _enviar_com_horario_invertido(client_autenticado, servico_id=[str(servico_id)])

    assert resp.status_code == 422
    assert _marcado(resp.text, f"sv_{servico_id}")


def test_post_novo_reenvio_depois_do_erro_grava_os_servicos(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "MANT02")
    com_erro = _enviar_com_horario_invertido(client_autenticado, servico_id=[str(servico_id)])
    assert com_erro.status_code == 422
    marcados = [i for i in re.findall(r'\bid="sv_(\d+)"', com_erro.text) if _marcado(com_erro.text, f"sv_{i}")]

    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-21T10:00",
            "data_hora_fim": "2026-12-21T10:30",
            "servico_id": marcados,
        },
        follow_redirects=False,
    )

    assert resp.status_code == 303
    gravados = db_conn_com_dados.execute("SELECT servico_id FROM agendamento_servicos").fetchall()
    assert [g["servico_id"] for g in gravados] == [servico_id]


def test_post_novo_erro_mantem_observacoes(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, observacoes="Trazer exames")

    assert resp.status_code == 422
    assert _texto_do_textarea(resp.text, "observacoes") == "Trazer exames"


def test_post_novo_erro_mantem_tipo_compromisso(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, tipo="compromisso", paciente_id="", observacoes="Reunião")

    assert resp.status_code == 422
    assert _marcado(resp.text, "tipo-compromisso")
    assert not _marcado(resp.text, "tipo-atendimento")


def test_get_novo_continua_com_atendimento_e_sem_servicos(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "MANT03")

    resp = client_autenticado.get("/atendimento/novo")

    assert resp.status_code == 200
    assert _marcado(resp.text, "tipo-atendimento")
    assert not _marcado(resp.text, "tipo-compromisso")
    assert not _marcado(resp.text, f"sv_{servico_id}")


def test_post_novo_catalogo_zero_mantem_zero(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "ZERO01", 0.0)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-20T11:00",
            "data_hora_fim": "2026-12-20T11:30",
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE servico_id = ? ORDER BY id DESC LIMIT 1",
        (servico_id,),
    ).fetchone()
    assert row["valor_unitario"] == 0


def test_servico_form_novo_data_particular_conforme_operadora(client_autenticado, db_conn_com_dados):
    ag_particular = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_particular}/servicos/novo")
    assert resp.status_code == 200
    assert 'data-particular="1"' in resp.text

    operadora_id = _criar_operadora(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE agendamentos SET operadora_id = ? WHERE id = ?", (operadora_id, ag_particular))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_particular}/servicos/novo")
    assert resp.status_code == 200
    assert 'data-particular="0"' in resp.text


def test_buscar_todos_servicos_ativos_inclui_valor_unitario(client_autenticado, db_conn_com_dados):
    _criar_servico_catalogo(db_conn_com_dados, "BUSC01", 75.5)
    resp = client_autenticado.get("/atendimento/servicos/buscar-todos?q=BUSC")
    assert resp.status_code == 200
    dados = resp.json()
    assert dados
    assert dados[0]["valor_unitario"] == 75.5


def test_servico_incluir_valor_manual_nao_sobrescrito_por_catalogo(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "MAN01", 50.0)
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos",
        data={"servico_id": str(servico_id), "quantidade": "1", "valor_unitario": "30,00"},
    )
    assert resp.status_code == 200
    row = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_id),
    ).fetchone()
    assert row["valor_unitario"] == 30.0


def test_post_editar_particular_propaga_valor_catalogo_sem_zerar(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "EDIT01", 40.0)
    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "data_hora_inicio": "2026-12-21T09:00",
            "data_hora_fim": "2026-12-21T09:30",
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    ag_id = db_conn_com_dados.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()["id"]

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "data_hora_inicio": "2026-12-21T09:00",
            "data_hora_fim": "2026-12-21T09:30",
            "observacoes": "reenvio sem alterar serviços",
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_id),
    ).fetchone()
    assert row["valor_unitario"] == 40.0


# ── operadora em detalhes.html + transição particular↔convênio (D2) ─────────


def _criar_agendamento_status(db, status, operadora_id=None, tipo="atendimento"):
    _criar_horario(db)
    paciente_id = 1 if tipo == "atendimento" else None
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status, operadora_id)
        VALUES (1, ?, ?, '2026-12-19T09:00:00', '2026-12-19T09:30:00', ?, ?)
        """,
        (paciente_id, tipo, status, operadora_id),
    )
    db.commit()
    return db.execute("SELECT id FROM agendamentos ORDER BY id DESC LIMIT 1").fetchone()["id"]


def _criar_relacao_servico(db, agendamento_id, servico_id, valor_unitario, quantidade=1):
    db.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) VALUES (?, ?, ?, ?)",
        (agendamento_id, servico_id, quantidade, valor_unitario),
    )
    db.commit()


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_agendamento_preserva_page_size_no_retorno(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "agendado")

    resp = client_autenticado.get(f"/atendimento/{ag_id}/editar?ret_page=1&ret_page_size=20&ret_source=agendamentos")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "data_hora_inicio": "2026-12-19T09:00:00",
            "data_hora_fim": "2026-12-19T09:30:00",
            "ret_page": "1",
            "ret_page_size": "20",
            "ret_source": "agendamentos",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


def test_detalhes_particular_exibe_operadora_particular(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert '<td class="text-muted">Operadora</td>' in resp.text
    assert "<td>Particular</td>" in resp.text
    assert resp.text.index("Tipo</td>") < resp.text.index("Operadora</td>") < resp.text.index("Profissional</td>")


def test_detalhes_convenio_exibe_nome_operadora(client_autenticado, db_conn_com_dados):
    operadora_id = _criar_operadora(db_conn_com_dados, "Unimed Teste")
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE agendamentos SET operadora_id = ? WHERE id = ?", (operadora_id, ag_id))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Unimed Teste" in resp.text


# ── autocomplete de operadora (form.html) ───────────────────────────────────


def test_buscar_operadoras_agendamento_sem_q_retorna_vazio(client_autenticado):
    resp = client_autenticado.get("/atendimento/operadoras/buscar")
    assert resp.status_code == 200
    assert resp.json() == []


def test_buscar_operadoras_agendamento_um_caractere_retorna_vazio(client_autenticado, db_conn_com_dados):
    _criar_operadora(db_conn_com_dados, "Unimed Busca")
    resp = client_autenticado.get("/atendimento/operadoras/buscar?q=U")
    assert resp.status_code == 200
    assert resp.json() == []


def test_buscar_operadoras_agendamento_encontra_por_nome(client_autenticado, db_conn_com_dados):
    operadora_id = _criar_operadora(db_conn_com_dados, "Unimed Busca")
    resp = client_autenticado.get("/atendimento/operadoras/buscar?q=Unimed")
    assert resp.status_code == 200
    assert {"id": operadora_id, "nome": "Unimed Busca"} in resp.json()


def test_form_novo_operadora_sem_tomselect(client_autenticado):
    resp = client_autenticado.get("/atendimento/novo")
    assert resp.status_code == 200
    bloco = resp.text.split('id="operadora-busca"', 1)[1].split("</div>", 1)[0]
    assert "data-tomselect" not in bloco
    assert 'id="operadora_id"' in resp.text


def test_editar_agendamento_com_operadora_preenche_busca_com_nome(client_autenticado, db_conn_com_dados):
    operadora_id = _criar_operadora(db_conn_com_dados, "Unimed Editar")
    ag_id = _criar_agendamento_status(db_conn_com_dados, "agendado", operadora_id=operadora_id)
    resp = client_autenticado.get(f"/atendimento/{ag_id}/editar")
    assert resp.status_code == 200
    assert 'id="operadora-busca"' in resp.text
    assert 'value="Unimed Editar"' in resp.text


def test_detalhes_compromisso_nao_exibe_linha_operadora(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "agendado", tipo="compromisso")
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert '<td class="text-muted">Operadora</td>' not in resp.text


def test_detalhes_concluido_sem_prontuario_oculta_botao_ficha_evolucao(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "concluido")
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Ficha de Evolução" not in resp.text


def test_detalhes_concluido_com_prontuario_exibe_botao_ficha_evolucao(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "concluido")
    db_conn_com_dados.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento)"
        " VALUES (?, 1, 1, '<p>Evolução</p>', '2026-12-19')",
        (ag_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Ficha de Evolução" in resp.text


def test_detalhes_em_atendimento_exibe_botao_ficha_evolucao_sem_prontuario(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento")
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Ficha de Evolução" in resp.text


def test_detalhes_concluido_modal_recebimento_forma_sem_tomselect_e_sem_convenio(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_status(db_conn_com_dados, "concluido")
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    bloco = resp.text.split('id="recebimento-forma"', 1)[1].split("</select>", 1)[0]
    assert "data-tomselect" not in bloco
    assert 'value="convenio"' not in bloco


# ── Lote (remarcar): horario_expediente_por_dia no contexto de detalhes ────────


def test_detalhes_inclui_horario_expediente_por_dia(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert '"hora_inicio": "07:00"' in resp.text
    assert '"hora_fim": "23:00"' in resp.text


def test_detalhes_horario_expediente_reflete_dono_nao_usuario_logado(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-expediente@teste.com")
    db_conn_com_dados.execute(
        "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)"
        " VALUES (?, 1, '08:00', '12:00', 30)",
        (dono_id,),
    )
    db_conn_com_dados.commit()
    ag_id = _criar_agendamento_de(db_conn_com_dados, dono_id)

    # usuário logado é o administrador (id=1), sem usuario_horarios cadastrado nesta fixture
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert '"hora_inicio": "08:00"' in resp.text
    assert '"hora_fim": "12:00"' in resp.text


def test_editar_em_atendimento_particular_para_convenio_zera_valores(client_autenticado, db_conn_com_dados):
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS01", 60.0)
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento", operadora_id=None)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 60.0)
    operadora_id = _criar_operadora(db_conn_com_dados, "Convenio Trans01")

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={"operadora_id": str(operadora_id)},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    valores = [
        r["valor_unitario"]
        for r in db_conn_com_dados.execute(
            "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ?", (ag_id,)
        ).fetchall()
    ]
    assert valores == [0]


def test_editar_em_atendimento_convenio_para_particular_propaga_catalogo_sem_sobrescrever_manual(
    client_autenticado, db_conn_com_dados
):
    servico_catalogo_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS02", 45.0)
    servico_manual_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS03", 45.0)
    operadora_id = _criar_operadora(db_conn_com_dados, "Convenio Trans02")
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento", operadora_id=operadora_id)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_catalogo_id, 0)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_manual_id, 30.0)

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={"operadora_id": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    valor_catalogo = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_catalogo_id),
    ).fetchone()["valor_unitario"]
    valor_manual = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_manual_id),
    ).fetchone()["valor_unitario"]
    assert valor_catalogo == 45.0
    assert valor_manual == 30.0


def test_editar_em_atendimento_sem_trocar_operadora_nao_reconcilia(client_autenticado, db_conn_com_dados):
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS04", 60.0)
    operadora_id = _criar_operadora(db_conn_com_dados, "Convenio Trans04")
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento", operadora_id=operadora_id)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 0)

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={"operadora_id": str(operadora_id), "observacoes": "sem trocar operadora"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    valor = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_id),
    ).fetchone()["valor_unitario"]
    assert valor == 0


def test_editar_status_agendado_particular_para_convenio_zera_via_reconstrucao_total(
    client_autenticado, db_conn_com_dados
):
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS05", 70.0)
    ag_id = _criar_agendamento_status(db_conn_com_dados, "agendado", operadora_id=None)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 70.0)
    operadora_id = _criar_operadora(db_conn_com_dados, "Convenio Trans05")

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "operadora_id": str(operadora_id),
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    valor = db_conn_com_dados.execute(
        "SELECT valor_unitario FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (ag_id, servico_id),
    ).fetchone()["valor_unitario"]
    assert valor == 0


def test_editar_em_atendimento_transicao_operadora_registra_auditoria_com_diff_servicos(
    client_autenticado, db_conn_com_dados
):
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "TRANS06", 80.0)
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento", operadora_id=None)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 80.0)
    operadora_id = _criar_operadora(db_conn_com_dados, "Convenio Trans06")

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={"operadora_id": str(operadora_id)},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    log = db_conn_com_dados.execute(
        "SELECT acao, dados_depois FROM log_auditoria"
        " WHERE entidade = 'agendamentos' AND entidade_id = ? ORDER BY id DESC LIMIT 1",
        (ag_id,),
    ).fetchone()
    assert log["acao"] == "UPDATE"
    depois = json.loads(log["dados_depois"])
    assert depois["operadora_id"] == operadora_id
    assert isinstance(depois["servicos"], list) and depois["servicos"][0]["valor_unitario"] == 0.0


# ── feedback visual de ações sem retorno (reenviar/?ok=1) ──────────────────────


def test_reenviar_mensagem_com_telefone_retorna_enviado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '11999999999' WHERE id = 2")
    _inserir_template_wapp(db_conn_com_dados, "confirmacao_agendamento", "tpl_confirmacao")
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.post(f"/atendimento/{ag_id}/reenviar", data={"tipo_mensagem": "agendamento"})
    assert resp.status_code == 200
    assert resp.json() == {"enviado": True}


def test_reenviar_mensagem_sem_telefone_retorna_409_com_erro(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.post(f"/atendimento/{ag_id}/reenviar", data={"tipo_mensagem": "agendamento"})
    assert resp.status_code == 409
    assert resp.json()["erro"]


def test_reenviar_mensagem_sem_template_retorna_409_com_erro(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE pessoas SET telefone = '11999999999' WHERE id = 2")
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.post(f"/atendimento/{ag_id}/reenviar", data={"tipo_mensagem": "agendamento"})
    assert resp.status_code == 409
    assert "Confirmação do Agendamento" in resp.json()["erro"]


def test_detalhes_com_ok_exibe_banner_de_sucesso(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}?ok=1")
    assert resp.status_code == 200
    assert "Operação realizada com sucesso." in resp.text


def test_detalhes_sem_ok_nao_exibe_banner_de_sucesso(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "Operação realizada com sucesso." not in resp.text


# ── page_size configurável (relatório) ──────────────────────────────────────

_QS_RELATORIO = {"data_inicio": "2026-12-01", "data_fim": "2026-12-31"}


def _criar_atendimento_concluido(db) -> None:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)
        VALUES (1, 1, '2026-12-21T09:00:00', '2026-12-21T09:30:00', 'concluido', 'atendimento')
        """
    )
    db.commit()


def test_relatorio_buscar_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _criar_atendimento_concluido(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/relatorio/buscar", params=_QS_RELATORIO)
    assert '<option value="5" selected>5</option>' in resp.text


def test_relatorio_buscar_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _criar_atendimento_concluido(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/relatorio/buscar", params={**_QS_RELATORIO, "page_size": 20})
    assert '<option value="20" selected>20</option>' in resp.text


def test_relatorio_buscar_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _criar_atendimento_concluido(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/relatorio/buscar", params={**_QS_RELATORIO, "page_size": 999})
    assert '<option value="5" selected>5</option>' in resp.text


def test_relatorio_index_labels_de_data_tem_for(client_autenticado):
    resp = client_autenticado.get("/atendimento/relatorio")
    assert 'for="relatorio-data-inicio"' in resp.text
    assert 'for="relatorio-data-fim"' in resp.text


def test_agenda_arrastar_envia_data_hora_no_formato_da_agenda(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    prof_id = _criar_profissional_com_horario(db_conn_com_dados, "arrastar-formato@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.get("/atendimento/", follow_redirects=False)
    assert resp.status_code == 200
    from pathlib import Path

    assert "/static/js/pages/agendamentos-calendario.js" in resp.text
    js = (
        Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "pages" / "agendamentos-calendario.js"
    ).read_text(encoding="utf-8")
    assert js.count("startStr.replace('Z', '').slice(0, 16)") == 2
    assert js.count("endStr.replace('Z', '').slice(0, 16)") == 2
    assert "slice(0, 19)" not in js


def test_detalhes_agendamento_envio_de_anexos_confere_tamanho_e_mostra_progresso(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    html = client_autenticado.get(f"/atendimento/{ag_id}").text

    assert html.count('data-envio-anexos="#anexos-progresso"') == 2
    assert '<div id="anexos-progresso" class="envio-progresso d-none" role="status" aria-live="polite"' in html
    assert 'data-erro="#anexos-erro"' in html
    assert 'data-max-arquivo="20971520"' in html
    assert 'data-max-grande="104857600"' in html
    assert 'data-max-envio="104792064"' in html
    assert 'data-extensoes-grandes=".mp4,.rar,.stl"' in html
    assert "STL, RAR e MP4 até 100 MB; até 100 MB por envio)" in html
    assert "um por vez" not in html
    assert "new DataTransfer()" not in html
    assert '<script src="/static/js/modules/envio-anexos.js?v=' in html


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro do editar mostra a observação enviada, não a do banco.
def test_post_editar_com_erro_devolve_a_observacao_enviada(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    db_conn_com_dados.execute("UPDATE agendamentos SET observacoes = 'Observação antiga' WHERE id = ?", (ag_id,))
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "data_hora_inicio": "2026-12-21T10:00",
            "data_hora_fim": "2026-12-21T09:00",
            "observacoes": "Trazer os exames",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Trazer os exames" in resp.text
    assert "Observação antiga" not in resp.text


def test_post_editar_com_erro_devolve_os_servicos_marcados(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_de(db_conn_com_dados, 1)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "VOLTA01", 50.0)

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/editar",
        data={
            "data_hora_inicio": "2026-12-21T10:00",
            "data_hora_fim": "2026-12-21T09:00",
            "servico_id": [str(servico_id)],
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert re.search(rf'id="sv_{servico_id}"[^>]*\bchecked\b', resp.text)


def _editar_com_erro(client, ag_id: int, **extra):
    resp = client.post(
        f"/atendimento/{ag_id}/editar",
        data={"data_hora_inicio": "2027-01-01T09:00", "data_hora_fim": "2027-01-01T09:30", **extra},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    return resp


@pytest.mark.parametrize("enviada", ["", "outra", "999999"])
def test_post_editar_com_erro_devolve_a_operadora_enviada(client_autenticado, db_conn_com_dados, enviada):
    do_banco = _criar_operadora(db_conn_com_dados, "Operadora do banco")
    outra = _criar_operadora(db_conn_com_dados, "Operadora enviada")
    ag_id = _criar_agendamento_status(db_conn_com_dados, "agendado", operadora_id=do_banco)
    valor = str(outra) if enviada == "outra" else enviada

    resp = _editar_com_erro(client_autenticado, ag_id, operadora_id=valor)

    esperado = (str(outra), "Operadora enviada") if enviada == "outra" else ("", "")
    assert (_valor_do_input(resp.text, "operadora_id"), _valor_do_input(resp.text, "operadora-busca")) == esperado


def test_post_editar_com_erro_mantem_os_servicos_desabilitados_como_no_banco(client_autenticado, db_conn_com_dados):
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "VOLTA04", 50.0)
    ag_id = _criar_agendamento_status(db_conn_com_dados, "em_atendimento")
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 50.0)

    resp = _editar_com_erro(client_autenticado, ag_id, observacoes="Em curso")

    assert _marcado(resp.text, f"sv_{servico_id}")


def test_incluir_servico_com_erro_devolve_o_enviado(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "VOLTA02", 50.0)

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos",
        data={"servico_id": str(servico_id), "quantidade": "3", "valor_unitario": "abc"},
    )

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "sv-novo-id") == str(servico_id)
    assert _valor_do_input(resp.text, "sv-novo-busca") == "VOLTA02 — Serviço VOLTA02"
    assert _valor_do_input(resp.text, "sv-novo-qtd") == "3"
    assert _valor_do_input(resp.text, "sv-novo-valor") == "abc"
    assert 'data-particular="1"' in resp.text


def test_editar_servico_do_agendamento_com_erro_devolve_o_enviado(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "VOLTA03", 10.0)
    _criar_relacao_servico(db_conn_com_dados, ag_id, servico_id, 10.0)
    rel_id = db_conn_com_dados.execute("SELECT id FROM agendamento_servicos").fetchone()["id"]

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos/{rel_id}/editar", data={"quantidade": "3", "valor_unitario": "abc"}
    )

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "sv-edit-qtd") == "3"
    assert _valor_do_input(resp.text, "sv-edit-valor") == "abc"


def test_post_novo_erro_com_paciente_mesclado_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    _criar_horario(db)
    outra = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    fica = db.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (outra,)).lastrowid
    db.execute("UPDATE pacientes SET mesclado_em_id = ? WHERE id = 1", (fica,))
    db.commit()

    resp = client_autenticado.post(
        "/atendimento/novo",
        data={
            "paciente_id": "1",
            "paciente_busca": "Paciente Teste",
            "data_hora_inicio": "2026-12-21T10:00",
            "data_hora_fim": "2026-12-21T10:30",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _valor_do_input(resp.text, "paciente_id") == ""
    assert _valor_do_input(resp.text, "paciente-busca") == "Paciente Teste"
    assert re.search(r'id="paciente-busca" name="paciente_busca"', resp.text)


def test_post_novo_erro_sem_paciente_escolhido_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)

    resp = _enviar_com_horario_invertido(client_autenticado, paciente_id="", paciente_busca="Texto solto")

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "paciente_id") == ""
    assert _valor_do_input(resp.text, "paciente-busca") == "Texto solto"


def test_post_novo_erro_de_compromisso_mantem_os_servicos_marcados(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "VOLTA05")

    resp = _enviar_com_horario_invertido(
        client_autenticado, tipo="compromisso", paciente_id="", servico_id=[str(servico_id)]
    )

    assert resp.status_code == 422
    assert _marcado(resp.text, f"sv_{servico_id}")


def test_remover_anexo_inexistente_pelo_htmx_avisa_a_frase(client_autenticado, db_conn_com_dados):
    from urllib.parse import unquote

    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    resp = client_autenticado.delete(f"/atendimento/{ag_id}/anexos/999999", headers={"HX-Request": "true"})
    assert resp.status_code == 404
    assert unquote(resp.headers.get("X-Toast-Error", "")) == "Anexo não encontrado"


_CANCELAR = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"


def _agendamento_com_servico(db) -> tuple[int, int]:
    ag_id = _criar_agendamento_futuro(db)
    servico_id = db.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('S9', 'Serviço 9', 1)").lastrowid
    repo_atendimento.upsert_servico_agendamento(ag_id, servico_id, 1, 10.0, db)
    db.commit()
    rel_id = db.execute("SELECT id FROM agendamento_servicos WHERE agendamento_id = ?", (ag_id,)).fetchone()["id"]
    return ag_id, rel_id


def _servicos_do_agendamento(db, ag_id: int) -> list[tuple]:
    sql = "SELECT quantidade, valor_unitario FROM agendamento_servicos WHERE agendamento_id = ?"
    return [tuple(r) for r in db.execute(sql, (ag_id,)).fetchall()]


# Item 1.16: o agendamento é cancelado entre a conferência da rota e a transação.
def test_incluir_servico_confere_o_status_dentro_da_transacao(client_autenticado, db_conn_com_dados, monkeypatch):
    conn = db_conn_com_dados
    ag_id = _criar_agendamento_futuro(conn)
    servico_id = conn.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('S8', 'Serviço 8', 1)").lastrowid
    conn.commit()
    outro_pedido_na_leitura(monkeypatch, repo_atendimento, "buscar_agendamento_por_id", conn, _CANCELAR, (ag_id,))

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos",
        data={"servico_id": str(servico_id), "quantidade": "1", "valor_unitario": "5,00"},
    )

    assert resp.status_code == 409
    assert _servicos_do_agendamento(conn, ag_id) == []


def test_editar_servico_confere_o_status_dentro_da_transacao(client_autenticado, db_conn_com_dados, monkeypatch):
    conn = db_conn_com_dados
    ag_id, rel_id = _agendamento_com_servico(conn)
    outro_pedido_na_leitura(monkeypatch, repo_atendimento, "buscar_agendamento_por_id", conn, _CANCELAR, (ag_id,))

    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos/{rel_id}/editar", data={"quantidade": "3", "valor_unitario": "30,00"}
    )

    assert resp.status_code == 409
    assert _servicos_do_agendamento(conn, ag_id) == [(1, 10.0)]


def test_remover_servico_confere_o_status_dentro_da_transacao(client_autenticado, db_conn_com_dados, monkeypatch):
    conn = db_conn_com_dados
    ag_id, rel_id = _agendamento_com_servico(conn)
    outro_pedido_na_leitura(monkeypatch, repo_atendimento, "buscar_agendamento_por_id", conn, _CANCELAR, (ag_id,))

    resp = client_autenticado.post(f"/atendimento/{ag_id}/servicos/{rel_id}/remover")

    assert resp.status_code == 409
    assert _servicos_do_agendamento(conn, ag_id) == [(1, 10.0)]


def test_optin_conceder_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    _setar_telefone_paciente(conn, "(11) 91234-5678")
    ag_id = _criar_agendamento_futuro(conn)
    fica = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    conn.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    conn.commit()

    resp = client_autenticado.post(f"/atendimento/{ag_id}/optin-conceder")

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert conn.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = 2").fetchone()[0] == 0


def test_optin_conceder_registra_quem_concedeu_na_auditoria(client_autenticado, db_conn_com_dados):
    conn = db_conn_com_dados
    _setar_telefone_paciente(conn, "(11) 91234-5678")
    ag_id = _criar_agendamento_futuro(conn)

    resp = client_autenticado.post(f"/atendimento/{ag_id}/optin-conceder")

    assert resp.status_code == 200
    sql = "SELECT usuario_id FROM log_auditoria WHERE entidade = 'wapp_optin' ORDER BY id DESC LIMIT 1"
    assert conn.execute(sql).fetchone()["usuario_id"] == 1


# Item 25.25: 31 dígitos passavam na conversão e davam OverflowError (500) ao gravar.
@pytest.mark.parametrize("quantidade", ["1000", "9" * 31], ids=["1000", "31-digitos"])
def test_servico_do_atendimento_recusa_quantidade_acima_do_teto(client_autenticado, db_conn_com_dados, quantidade):
    db = db_conn_com_dados
    ag_id = _criar_agendamento_futuro(db)
    servico_id = _criar_servico_catalogo(db, "TETO01", 10.0)
    dados = {"servico_id": str(servico_id), "quantidade": quantidade, "valor_unitario": "10,00"}

    incluir = client_autenticado.post(f"/atendimento/{ag_id}/servicos", data=dados)
    assert db.execute("SELECT COUNT(*) FROM agendamento_servicos").fetchone()[0] == 0
    _criar_relacao_servico(db, ag_id, servico_id, 10.0)
    rel = db.execute("SELECT id, quantidade FROM agendamento_servicos").fetchone()
    editar = client_autenticado.post(f"/atendimento/{ag_id}/servicos/{rel['id']}/editar", data=dados)

    assert (incluir.status_code, editar.status_code) == (422, 422)
    atual = db.execute("SELECT quantidade FROM agendamento_servicos").fetchone()["quantidade"]
    assert atual == rel["quantidade"]
    for html in (incluir.text, editar.text):
        campo = re.search(r'<input\b[^>]*\bname="quantidade"[^>]*>', html).group()
        assert 'max="999"' in campo


def test_servico_do_atendimento_aceita_a_quantidade_do_teto(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_futuro(db_conn_com_dados)
    servico_id = _criar_servico_catalogo(db_conn_com_dados, "TETO02", 10.0)
    dados = {"servico_id": str(servico_id), "quantidade": "999", "valor_unitario": "10,00"}
    assert client_autenticado.post(f"/atendimento/{ag_id}/servicos", data=dados).status_code == 200
    assert db_conn_com_dados.execute("SELECT quantidade FROM agendamento_servicos").fetchone()[0] == 999


# Item 25.25: incluir de novo o mesmo serviço soma na linha que já existe; o teto vale para o total.
def test_servico_repetido_nao_soma_acima_do_teto(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    ag_id = _criar_agendamento_futuro(db)
    servico_id = _criar_servico_catalogo(db, "TETO03", 10.0)
    _criar_relacao_servico(db, ag_id, servico_id, 10.0, quantidade=998)
    dados = {"servico_id": str(servico_id), "quantidade": "2", "valor_unitario": "10,00"}

    recusado = client_autenticado.post(f"/atendimento/{ag_id}/servicos", data=dados)

    assert recusado.status_code == 422
    assert "somando, a quantidade passa de 999" in recusado.text
    assert _valor_do_input(recusado.text, "sv-novo-busca") == "TETO03 — Serviço TETO03"
    assert _valor_do_input(recusado.text, "sv-novo-qtd") == "2"
    assert db.execute("SELECT quantidade FROM agendamento_servicos").fetchone()[0] == 998
    aceito = client_autenticado.post(f"/atendimento/{ag_id}/servicos", data=dados | {"quantidade": "1"})
    assert aceito.status_code == 200
    assert db.execute("SELECT quantidade FROM agendamento_servicos").fetchone()[0] == 999


def test_quantidade_fora_do_limite_diz_o_limite_na_tela(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    ag_id = _criar_agendamento_futuro(db)
    servico_id = _criar_servico_catalogo(db, "TETO04", 10.0)
    _criar_relacao_servico(db, ag_id, servico_id, 10.0, quantidade=1998)
    rel_id = db.execute("SELECT id FROM agendamento_servicos").fetchone()["id"]
    dados = {"servico_id": str(servico_id), "quantidade": "1998", "valor_unitario": "12,00"}

    incluir = client_autenticado.post(f"/atendimento/{ag_id}/servicos", data=dados)
    editar = client_autenticado.post(f"/atendimento/{ag_id}/servicos/{rel_id}/editar", data=dados)

    assert (incluir.status_code, editar.status_code) == (422, 422)
    for html in (incluir.text, editar.text):
        assert "A quantidade vai de 1 a 999." in html
