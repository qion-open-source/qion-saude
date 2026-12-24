"""Regressão da adaptação mobile (Fases A-C) — comportamento server-side não deve mudar;
shell (drawer/top bar) e aviso de tela não adaptada são apenas diferenciação client-side."""

import json
import re
from pathlib import Path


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


def test_atendimento_index_view_default_semana(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    dados = re.search(r'id="dados-agendamentos-calendario">(.*?)</script>', resp.text).group(1)
    assert json.loads(dados)["view"] == "semana"


def test_atendimento_index_view_dia_respeita_parametros(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/?view=dia&data=2026-07-20")
    assert resp.status_code == 200
    dados = json.loads(re.search(r'id="dados-agendamentos-calendario">(.*?)</script>', resp.text).group(1))
    assert dados["view"] == "dia"
    assert dados["data_atual"] == "2026-07-20"


def test_atendimento_index_view_invalido_mantem_comportamento_atual(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/?view=invalido")
    assert resp.status_code == 422


def test_base_template_contem_mob_topbar_e_overlay(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert 'id="mob-topbar"' in resp.text
    assert 'id="sb-overlay"' in resp.text


def test_pagina_nao_adaptada_exibe_aviso_desktop(client_autenticado):
    resp = client_autenticado.get("/servicos/")
    assert resp.status_code == 200
    assert "aviso-desktop" in resp.text


def test_agenda_mobile_ready_nao_exibe_aviso_desktop(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert "aviso-desktop" not in resp.text


def test_selecionar_profissional_mobile_ready_nao_exibe_aviso_desktop(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/selecionar-profissional")
    assert resp.status_code == 200
    assert "aviso-desktop" not in resp.text


def test_mensageria_chat_mobile_ready_nao_exibe_aviso_desktop(client_autenticado):
    resp = client_autenticado.get("/mensageria/chat")
    assert resp.status_code == 200
    assert "aviso-desktop" not in resp.text


def test_calendario_referencia_vendor_fullcalendar_sem_jsdelivr(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert "/static/vendor/fullcalendar/" in resp.text
    assert "jsdelivr" not in resp.text


def test_calendario_css_tem_cache_busting(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert "/static/css/calendar.css?v=" in resp.text


def test_menu_mostra_usuario_conectado_e_unidade(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert 'class="sb-identificacao" title="Profissional Teste — testserver"' in resp.text
    assert 'class="mob-topbar-ident"' in resp.text
    assert '<span class="sb-ident-unidade">testserver</span>' in resp.text


def test_pagina_sem_sessao_nao_mostra_identificacao(client):
    resp = client.get("/identity/login")
    assert resp.status_code == 200
    assert "sb-identificacao" not in resp.text


def test_calendario_toque_no_horario_vazio_abre_novo_agendamento(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/")
    assert resp.status_code == 200
    assert "/static/js/pages/agendamentos-calendario.js" in resp.text
    js = (Path(__file__).resolve().parent.parent / "app/static/js/pages/agendamentos-calendario.js").read_text(
        encoding="utf-8"
    )
    assert "if (IS_TOUCH) return;" not in js
    assert "editable: !IS_TOUCH," in js
    assert "eventStartEditable: !IS_TOUCH," in js
    assert "eventDurationEditable: !IS_TOUCH," in js


def test_form_novo_agendamento_mobile_ready_nao_exibe_aviso_desktop(client_autenticado, db_conn_com_dados):
    _criar_horario(db_conn_com_dados)
    resp = client_autenticado.get("/atendimento/novo")
    assert resp.status_code == 200
    assert "aviso-desktop" not in resp.text


def _criar_agendamento_atendimento(db) -> int:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)
        VALUES (1, 1, '2026-12-21T09:00', '2026-12-21T09:30', 'agendado', 'atendimento')
        """
    )
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_detalhes_agendamento_mobile_ready_nao_exibe_aviso_desktop(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_atendimento(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert "aviso-desktop" not in resp.text


def test_detalhes_agendamento_tem_envio_de_foto_pela_camera(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_atendimento(db_conn_com_dados)
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert 'id="input-anexos-camera"' in resp.text
    assert 'accept="image/*" capture="environment"' in resp.text
    assert 'hx-trigger="change from:#input-anexos-camera"' in resp.text
    assert 'class="btn btn-ghost w-full justify-center anexo-camera"' in resp.text


def test_detalhes_agendamento_tabelas_servicos_e_anexos_empilhadas_no_celular(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento_atendimento(db_conn_com_dados)
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('S1', 'Limpeza', 100)")
    db_conn_com_dados.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 2, 100)",
        (ag_id,),
    )
    db_conn_com_dados.execute(
        """
        INSERT INTO agendamento_anexos
            (agendamento_id, nome_arquivo_original, nome_arquivo_armazenado, caminho_arquivo, mime_type, tamanho_bytes)
        VALUES (?, 'foto_antes.jpg', 'x.jpg', 'x.jpg', 'image/jpeg', 2048)
        """,
        (ag_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/atendimento/{ag_id}")
    assert resp.status_code == 200
    assert resp.text.count('<table class="table table-empilhada">') == 2
    assert '<td data-rotulo="Qtd.">2</td>' in resp.text
    assert 'data-rotulo="Valor unit."' in resp.text
    assert '<td data-rotulo="Tipo">' in resp.text
    assert 'data-rotulo="Tamanho"' in resp.text
