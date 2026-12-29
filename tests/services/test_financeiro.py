import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.repositories import financeiro as repo
from app.services import financeiro as svc
from app.services import servicos as svc_servicos
from tests.services.concorrencia import outro_pedido_na_leitura


def _seed_basico(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr. Lucas', '1', 'a@a.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'a@a.com', 'x', 'administrador')")
    db.execute("INSERT INTO profissional (usuario_id, ocupacao, percentual_comissao) VALUES (1, 'Dentista', 30)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dra. Ana', '2', 'b@b.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (2, 'b@b.com', 'x', 'profissional')")
    db.execute("INSERT INTO profissional (usuario_id, ocupacao, percentual_comissao) VALUES (2, 'Dentista', 0)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '3', 'c@c.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (3)")
    db.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('S1', 'Limpeza', 100)")
    db.commit()


def _criar_agendamento(db, operadora_id=None, usuario_id=1, status="concluido", inicio="2026-07-01T10:00:00"):
    fim = (datetime.fromisoformat(inicio) + timedelta(minutes=30)).isoformat()
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, "
        "tipo, operadora_id) VALUES (?, 1, ?, ?, ?, 'atendimento', ?)",
        (usuario_id, inicio, fim, status, operadora_id),
    )
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


# ── sugestão de valor (3 cenários) ───────────────────────────────────────────


def test_sugerir_valor_obrigatorio_quando_sem_dados(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    assert svc.sugerir_valor_agendamento(ag_id, db_conn) == {"valor": None, "origem": "manual"}


def test_sugerir_valor_usa_catalogo_quando_agendamento_servicos_zerado(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) VALUES (?, 1, 2, 0)",
        (ag_id,),
    )
    db_conn.commit()
    assert svc.sugerir_valor_agendamento(ag_id, db_conn) == {"valor": 200.0, "origem": "catalogo"}


def test_sugerir_valor_reflete_valor_cadastrado_via_cadastro_de_servicos(db_conn):
    """Integração: o valor_unitario exposto no formulário de Serviços (app.services.servicos.criar)
    é o mesmo consumido como fallback de sugestão de valor no recebimento particular."""
    _seed_basico(db_conn)
    novo_servico_id = svc_servicos.criar("S2", "Avaliação", db_conn, valor_unitario=250.0)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) VALUES (?, ?, 1, 0)",
        (ag_id, novo_servico_id),
    )
    db_conn.commit()
    assert svc.sugerir_valor_agendamento(ag_id, db_conn) == {"valor": 250.0, "origem": "catalogo"}


def test_sugerir_valor_usa_agendamento_servicos_quando_maior_que_zero(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 2, 150)",
        (ag_id,),
    )
    db_conn.commit()
    assert svc.sugerir_valor_agendamento(ag_id, db_conn) == {"valor": 300.0, "origem": "agendamento_servicos"}


# ── parcelamento (D4) ─────────────────────────────────────────────────────────


def test_calcular_parcelas_soma_exata_e_vencimentos_mensais():
    parcelas = svc.calcular_parcelas(100.0, 3, "2026-01-31")
    assert round(sum(p["valor"] for p in parcelas), 2) == 100.0
    assert [p["data_vencimento"] for p in parcelas] == ["2026-01-31", "2026-02-28", "2026-03-31"]
    grupos = {p["grupo_parcela"] for p in parcelas}
    assert len(grupos) == 1
    assert [p["parcela_numero"] for p in parcelas] == [1, 2, 3]
    assert all(p["parcela_total"] == 3 for p in parcelas)


def test_calcular_parcelas_unica_nao_gera_grupo():
    parcelas = svc.calcular_parcelas(150.0, 1, "2026-01-10")
    assert len(parcelas) == 1
    assert parcelas[0]["grupo_parcela"] is None
    assert parcelas[0]["parcela_numero"] is None


# ── receita particular e invariante de vínculo único ────────────────────────


def test_registrar_recebimento_particular_com_parcelamento(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 300.0, "2026-08-01", "credito", 3, 3, db_conn, usuario_id=1)
    db_conn.commit()
    assert len(ids) == 3
    total = sum(repo.buscar_transacao_por_id(i, db_conn)["valor"] for i in ids)
    assert round(total, 2) == 300.0
    for i in ids:
        row = repo.buscar_transacao_por_id(i, db_conn)
        assert row["categoria_nome"] == "Atendimentos"


def test_registrar_recebimento_particular_bloqueia_segunda_receita(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="já possui uma receita ativa"):
        svc.registrar_recebimento_particular(ag_id, 50.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)


def test_registrar_recebimento_particular_rejeita_convenio(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag_id = _criar_agendamento(db_conn, operadora_id=op_id)
    db_conn.commit()
    with pytest.raises(ValueError, match="convênio"):
        svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)


def test_registrar_recebimento_particular_rejeita_nao_concluido(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn, status="agendado")
    db_conn.commit()
    with pytest.raises(ValueError, match="concluídos"):
        svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)


# ── comissões (D3): proporcional, fallback igualitário, percentual 0 ────────


def test_comissao_receita_particular_um_agendamento(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    comissoes = repo.listar_comissoes_pendentes_usuario(1, db_conn)
    assert len(comissoes) == 1
    assert round(comissoes[0]["valor"], 2) == 30.0  # 100 * 30%


def test_dar_baixa_duas_vezes_na_mesma_transacao_nao_duplica_comissao(db_conn):
    """Regressão do achado FIN-01 (auditoria estática 360, 2026-07-22): dar_baixa() não
    relia o status dentro do BEGIN IMMEDIATE, permitindo que uma segunda chamada sobre o
    mesmo lançamento (duplo clique/retry) gerasse uma segunda despesa de comissão."""
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()

    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()

    with pytest.raises(ValueError, match="pendentes podem receber baixa"):
        svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)

    comissoes = repo.listar_comissoes_pendentes_usuario(1, db_conn)
    assert len(comissoes) == 1  # não duplicou


def test_atualizar_transacao_apos_baixa_e_recusada(db_conn):
    """Regressão do achado FIN-02: atualizar_transacao() não pode alterar um lançamento
    que já virou 'pago'."""
    _seed_basico(db_conn)
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    t_id = svc.criar_transacao_manual(
        {
            "tipo": "despesa",
            "categoria_id": cat_id,
            "descricao": "Aluguel",
            "valor": 1000.0,
            "data_vencimento": "2026-08-01",
        },
        db_conn,
        usuario_id=1,
    )
    db_conn.commit()
    svc.dar_baixa(t_id, "2026-08-01", "pix", db_conn, usuario_id=1)
    db_conn.commit()

    with pytest.raises(ValueError, match="pendentes podem ser editados"):
        svc.atualizar_transacao(
            t_id,
            {"categoria_id": cat_id, "descricao": "Aluguel alterado", "valor": 2000.0, "data_vencimento": "2026-09-01"},
            db_conn,
            usuario_id=1,
        )


def test_comissao_lote_rateio_proporcional_multiprofissional(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Bradesco Saúde", db_conn)
    db_conn.commit()
    ag1 = _criar_agendamento(db_conn, operadora_id=op_id, usuario_id=1, inicio="2026-07-05T10:00:00")
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 300)",
        (ag1,),
    )
    ag2 = _criar_agendamento(db_conn, operadora_id=op_id, usuario_id=2, inicio="2026-07-05T11:00:00")
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag2,),
    )
    db_conn.commit()
    lote_id = svc.montar_lote(op_id, [ag1, ag2], 400.0, "2026-08-10", None, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(lote_id, "2026-08-10", "pix", db_conn, usuario_id=1)
    db_conn.commit()
    # profissional 1 (30%): base = 400 * 300/400 = 300 -> comissão 90
    com1 = [c for c in repo.listar_comissoes_pendentes_usuario(1, db_conn) if c["transacao_origem_id"] == lote_id]
    assert len(com1) == 1
    assert round(com1[0]["valor"], 2) == 90.0
    # profissional 2 (percentual 0%): não gera lançamento
    assert repo.listar_comissoes_pendentes_usuario(2, db_conn) == []


def test_comissao_lote_fallback_igualitario_quando_sem_valor_servicos(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag1 = _criar_agendamento(db_conn, operadora_id=op_id, usuario_id=1, inicio="2026-07-06T10:00:00")
    ag2 = _criar_agendamento(db_conn, operadora_id=op_id, usuario_id=1, inicio="2026-07-06T11:00:00")
    db_conn.commit()
    lote_id = svc.montar_lote(op_id, [ag1, ag2], 200.0, "2026-08-15", None, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(lote_id, "2026-08-15", "pix", db_conn, usuario_id=1)
    db_conn.commit()
    # 2 agendamentos do mesmo profissional, 100 cada (rateio igualitário) -> base=200, comissão=60
    com = [c for c in repo.listar_comissoes_pendentes_usuario(1, db_conn) if c["transacao_origem_id"] == lote_id]
    assert len(com) == 1
    assert round(com[0]["valor"], 2) == 60.0


# ── estorno (D5) e cancelamento ──────────────────────────────────────────────


def test_estorno_bloqueado_quando_comissao_ja_paga(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    svc.pagar_comissoes_usuario(1, db_conn, usuario_id_ator=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="ajuste manualmente"):
        svc.estornar(ids[0], db_conn, usuario_id=1, papel="administrador")


def test_estorno_sucesso_cancela_comissao_pendente_derivada(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    svc.estornar(ids[0], db_conn, usuario_id=1, papel="administrador")
    db_conn.commit()
    row = repo.buscar_transacao_por_id(ids[0], db_conn)
    assert row["status"] == "pendente" and row["data_pagamento"] is None
    assert repo.buscar_comissoes_derivadas(ids[0], db_conn) == []


def test_estorno_apenas_administrador(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="Apenas administrador"):
        svc.estornar(ids[0], db_conn, usuario_id=1, papel="colaborador")


def test_cancelar_receita_pendente_libera_agendamento(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    assert repo.buscar_transacao_ativa_por_agendamento(ag_id, db_conn) is not None
    svc.cancelar(ids[0], db_conn, usuario_id=1)
    db_conn.commit()
    assert repo.buscar_transacao_ativa_por_agendamento(ag_id, db_conn) is None


def test_cancelar_receita_paga_exige_estorno(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="estorne antes"):
        svc.cancelar(ids[0], db_conn, usuario_id=1)


def test_cancelar_futuras_do_grupo_nao_cancela_parcela_ja_paga(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 300.0, "2026-08-01", "pix", 3, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[1], "2026-09-01", None, db_conn, usuario_id=1)  # paga a 2a parcela
    db_conn.commit()
    svc.cancelar(ids[0], db_conn, usuario_id=1, cancelar_futuras=True)
    db_conn.commit()
    assert repo.buscar_transacao_por_id(ids[0], db_conn)["status"] == "cancelado"
    assert repo.buscar_transacao_por_id(ids[1], db_conn)["status"] == "pago"  # preservada
    assert repo.buscar_transacao_por_id(ids[2], db_conn)["status"] == "cancelado"


# ── lote de convênio ──────────────────────────────────────────────────────────


def test_montar_lote_valida_agendamento_ja_vinculado(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag_id = _criar_agendamento(db_conn, operadora_id=op_id)
    db_conn.commit()
    svc.montar_lote(op_id, [ag_id], 100.0, "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="já possui receita ativa"):
        svc.montar_lote(op_id, [ag_id], 50.0, "2026-08-05", None, db_conn, usuario_id=1)


# ── categorias sistema protegidas ─────────────────────────────────────────────


def test_categoria_sistema_nao_pode_ser_editada_ou_desativada(db_conn):
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    with pytest.raises(ValueError, match="sistema"):
        svc.atualizar_categoria(cat_id, "Outro nome", "receita", db_conn)
    with pytest.raises(ValueError, match="sistema"):
        svc.definir_ativo_categoria(cat_id, False, db_conn)


# ── painel: filtro de período ─────────────────────────────────────────────────


def test_obter_painel_filtra_por_periodo(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Fora do mes",
            "valor": 500.0,
            "data_vencimento": "2020-01-01",
        },
        db_conn,
    )
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Hoje",
            "valor": 100.0,
            "data_vencimento": "2026-07-15",
        },
        db_conn,
    )
    db_conn.commit()

    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 7, 15))

    painel_mes = svc.obter_painel("mes", db_conn)
    assert painel_mes["a_receber"] == 100.0  # exclui o lançamento de 2020

    painel_todo = svc.obter_painel("todo", db_conn)
    assert painel_todo["a_receber"] == 600.0  # inclui ambos


def test_obter_painel_mes_inclui_vencimento_futuro_dentro_do_mes(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Futuro no mes",
            "valor": 200.0,
            "data_vencimento": "2026-07-20",
        },
        db_conn,
    )
    db_conn.commit()

    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 7, 15))

    painel_mes = svc.obter_painel("mes", db_conn)
    assert painel_mes["a_receber"] == 200.0


def test_obter_painel_mes_exclui_vencimento_do_mes_seguinte(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Mes seguinte",
            "valor": 300.0,
            "data_vencimento": "2026-08-01",
        },
        db_conn,
    )
    db_conn.commit()

    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 7, 15))

    painel_mes = svc.obter_painel("mes", db_conn)
    assert painel_mes["a_receber"] == 0.0


def test_obter_painel_semana_inclui_vencimento_futuro_dentro_da_semana(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Sexta da mesma semana",
            "valor": 150.0,
            "data_vencimento": "2026-07-17",
        },
        db_conn,
    )
    db_conn.commit()

    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 7, 15))

    painel_semana = svc.obter_painel("semana", db_conn)
    assert painel_semana["a_receber"] == 150.0


def test_obter_painel_semana_exclui_vencimento_da_semana_seguinte(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = repo.buscar_categoria_atendimentos_id(db_conn)
    repo.criar_transacao(
        {
            "tipo": "receita",
            "categoria_id": cat_id,
            "descricao": "Semana seguinte",
            "valor": 400.0,
            "data_vencimento": "2026-07-20",
        },
        db_conn,
    )
    db_conn.commit()

    monkeypatch.setattr(svc, "agora", lambda: datetime(2026, 7, 15))

    painel_semana = svc.obter_painel("semana", db_conn)
    assert painel_semana["a_receber"] == 0.0


def test_resolver_periodo_mes():
    assert svc._resolver_periodo("mes", "2026-07-15") == ("2026-07-01", "2026-07-31")


def test_resolver_periodo_semana():
    assert svc._resolver_periodo("semana", "2026-07-15") == ("2026-07-13", "2026-07-19")


def test_resolver_periodo_hoje_inalterado():
    assert svc._resolver_periodo("hoje", "2026-07-15") == ("2026-07-15", "2026-07-15")


def test_resolver_periodo_todo_inalterado():
    assert svc._resolver_periodo("todo", "2026-07-15") == (None, None)


def test_resolver_periodo_mes_fevereiro_bissexto():
    assert svc._resolver_periodo("mes", "2024-02-15") == ("2024-02-01", "2024-02-29")


# ── parâmetro origem (D3) — propagação para log_auditoria ────────────────────


def _origem_ultimo_log(db, transacao_id: int) -> str:
    return db.execute(
        "SELECT origem FROM log_auditoria WHERE entidade = 'transacao_financeira' AND entidade_id = ? "
        "AND acao = 'UPDATE' ORDER BY id DESC LIMIT 1",
        (transacao_id,),
    ).fetchone()["origem"]


def test_dar_baixa_origem_default_e_ui(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", "pix", db_conn, usuario_id=1)
    db_conn.commit()
    assert _origem_ultimo_log(db_conn, ids[0]) == "ui"


def test_dar_baixa_origem_webhook_grava_log_e_gera_comissoes(db_conn):
    from app.repositories.identity import obter_usuario_sistema

    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()

    sistema_id = obter_usuario_sistema(db_conn)
    svc.dar_baixa(ids[0], "2026-08-01", "pix", db_conn, usuario_id=sistema_id, origem="webhook")
    db_conn.commit()

    assert _origem_ultimo_log(db_conn, ids[0]) == "webhook"
    log = db_conn.execute(
        "SELECT usuario_id FROM log_auditoria WHERE entidade = 'transacao_financeira' AND entidade_id = ? "
        "AND acao = 'UPDATE' ORDER BY id DESC LIMIT 1",
        (ids[0],),
    ).fetchone()
    assert log["usuario_id"] == sistema_id
    comissoes = repo.listar_comissoes_pendentes_usuario(1, db_conn)
    assert len(comissoes) == 1
    assert round(comissoes[0]["valor"], 2) == 30.0


def test_estornar_aceita_origem_webhook(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", "pix", db_conn, usuario_id=1)
    db_conn.commit()
    svc.estornar(ids[0], db_conn, usuario_id=1, papel="administrador", origem="webhook")
    db_conn.commit()
    assert _origem_ultimo_log(db_conn, ids[0]) == "webhook"


def test_lancamento_com_pessoa_mesclada_e_recusado(db_conn):
    _seed_basico(db_conn)
    fica = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    saiu = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, ativo, mesclada_em_id) VALUES ('Saiu', 0, ?)", (fica,)
    ).lastrowid
    db_conn.commit()
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.criar_transacao_manual(
            {
                "tipo": "despesa",
                "categoria_id": cat_id,
                "descricao": "Aluguel",
                "valor": 1000.0,
                "data_vencimento": "2026-08-01",
                "pessoa_id": saiu,
            },
            db_conn,
            usuario_id=1,
        )


def _pessoa_que_saiu_da_mesclagem(db) -> int:
    fica = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    return db.execute(
        "INSERT INTO pessoas (nome_completo, ativo, mesclada_em_id) VALUES ('Saiu', 0, ?)", (fica,)
    ).lastrowid


def test_editar_lancamento_recusa_pessoa_mesclada(db_conn):
    _seed_basico(db_conn)
    saiu = _pessoa_que_saiu_da_mesclagem(db_conn)
    db_conn.commit()
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    dados = {
        "tipo": "despesa",
        "categoria_id": cat_id,
        "descricao": "Aluguel",
        "valor": 1000.0,
        "data_vencimento": "2026-08-01",
    }
    t_id = svc.criar_transacao_manual(dados, db_conn, usuario_id=1)
    db_conn.commit()

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.atualizar_transacao(t_id, {**dados, "pessoa_id": saiu}, db_conn, usuario_id=1)

    assert repo.buscar_transacao_por_id(t_id, db_conn)["pessoa_id"] is None


def test_recebimento_particular_recusa_mesclado(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    saiu = _pessoa_que_saiu_da_mesclagem(db_conn)
    db_conn.commit()

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.registrar_recebimento_particular(ag_id, 300.0, "2026-08-01", "pix", 1, saiu, db_conn, usuario_id=1)

    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_editar_lancamento_sem_pessoa_id_preserva_o_pagador(db_conn):
    _seed_basico(db_conn)
    pagador = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Pagador')").lastrowid
    db_conn.commit()
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    dados = {
        "tipo": "despesa",
        "categoria_id": cat_id,
        "descricao": "Aluguel",
        "valor": 1000.0,
        "data_vencimento": "2026-08-01",
    }
    t_id = svc.criar_transacao_manual({**dados, "pessoa_id": pagador}, db_conn, usuario_id=1)
    db_conn.commit()

    svc.atualizar_transacao(t_id, {**dados, "descricao": "Aluguel de agosto"}, db_conn, usuario_id=1)

    linha = repo.buscar_transacao_por_id(t_id, db_conn)
    assert linha["descricao"] == "Aluguel de agosto"
    assert linha["pessoa_id"] == pagador


def test_registrar_recebimento_particular_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    sql = "UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_basico", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="Recebimento só pode ser lançado para atendimentos concluídos."):
        svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_montar_lote_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag_id = _criar_agendamento(db_conn, operadora_id=op_id)
    db_conn.commit()
    sql = "UPDATE operadoras SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_operadora_por_id", db_conn, sql, (op_id,))
    with pytest.raises(ValueError, match="Operadora inativa não pode receber novos lotes."):
        svc.montar_lote(op_id, [ag_id], 100.0, "2026-08-01", None, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_pagar_comissoes_usuario_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, 1, 1, 100)",
        (ag_id,),
    )
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    db_conn.commit()
    comissao_id = repo.listar_comissoes_pendentes_usuario(1, db_conn)[0]["id"]
    sql = "UPDATE transacoes_financeiras SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "listar_comissoes_pendentes_usuario", db_conn, sql, (comissao_id,))
    with pytest.raises(ValueError, match="Não há comissões pendentes para este profissional."):
        svc.pagar_comissoes_usuario(1, db_conn, usuario_id_ator=1)
    assert repo.buscar_transacao_por_id(comissao_id, db_conn)["status"] == "cancelado"


def _pagador_e_destino(db) -> tuple[int, int]:
    pagador = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Pagador')").lastrowid
    fica = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db.commit()
    return pagador, fica


_MESCLAR_PAGADOR = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?"


def test_recebimento_particular_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    pagador, fica = _pagador_e_destino(db_conn)
    modulo = svc.svc_mesclagem.repo
    outro_pedido_na_leitura(monkeypatch, modulo, "buscar_destino_da_pessoa", db_conn, _MESCLAR_PAGADOR, (fica, pagador))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.registrar_recebimento_particular(ag_id, 300.0, "2026-08-01", "pix", 1, pagador, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_criar_transacao_manual_confere_a_categoria_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    sql = "UPDATE categorias_financeiras SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_categoria_por_id", db_conn, sql, (cat_id,))
    dados = {
        "tipo": "despesa",
        "categoria_id": cat_id,
        "descricao": "Aluguel",
        "valor": 1000.0,
        "data_vencimento": "2026-08-01",
    }
    with pytest.raises(ValueError, match="Categoria inativa"):
        svc.criar_transacao_manual(dados, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_atualizar_transacao_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    pagador, fica = _pagador_e_destino(db_conn)
    cat_id = db_conn.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    dados = {
        "tipo": "despesa",
        "categoria_id": cat_id,
        "descricao": "Aluguel",
        "valor": 1000.0,
        "data_vencimento": "2026-08-01",
        "pessoa_id": pagador,
    }
    t_id = svc.criar_transacao_manual(dados, db_conn, usuario_id=1)
    modulo = svc.svc_mesclagem.repo
    outro_pedido_na_leitura(monkeypatch, modulo, "buscar_destino_da_pessoa", db_conn, _MESCLAR_PAGADOR, (fica, pagador))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.atualizar_transacao(t_id, {**dados, "descricao": "Aluguel de agosto"}, db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(t_id, db_conn)["descricao"] == "Aluguel"


# Item 1.117 do painel Achados de Uso: a baixa confere a forma de pagamento antes de gravar.


def test_dar_baixa_forma_fora_da_lista_recusada_pelo_servico(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises((ValueError, db_conn.IntegrityError)) as exc:
        svc.dar_baixa(ids[0], "2026-08-01", "cheque", db_conn, usuario_id=1)
    assert exc.type is ValueError
    assert "Forma de pagamento inválida" in str(exc.value)
    assert repo.buscar_transacao_por_id(ids[0], db_conn)["status"] == "pendente"


# Item 1.122 do painel Achados de Uso: vencimento e pagamento são conferidos antes de gravar.


def _despesa_aluguel(db, vencimento: str) -> dict:
    cat_id = db.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    return {
        "tipo": "despesa",
        "categoria_id": cat_id,
        "descricao": "Aluguel",
        "valor": 1000.0,
        "data_vencimento": vencimento,
    }


def test_criar_transacao_manual_recusa_vencimento_invalido(db_conn):
    _seed_basico(db_conn)
    with pytest.raises(ValueError, match="Data inválida no campo data de vencimento"):
        svc.criar_transacao_manual(_despesa_aluguel(db_conn, "2026-02-30"), db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_atualizar_transacao_recusa_vencimento_invalido(db_conn):
    _seed_basico(db_conn)
    t_id = svc.criar_transacao_manual(_despesa_aluguel(db_conn, "2026-08-01"), db_conn, usuario_id=1)
    with pytest.raises(ValueError, match="Data inválida no campo data de vencimento"):
        svc.atualizar_transacao(t_id, _despesa_aluguel(db_conn, "01/08/2026"), db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(t_id, db_conn)["data_vencimento"] == "2026-08-01"


def test_registrar_recebimento_particular_recusa_vencimento_invalido(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    with pytest.raises(ValueError, match="Data inválida no campo data de vencimento"):
        svc.registrar_recebimento_particular(ag_id, 100.0, "2026-13-01", "pix", 1, 3, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_montar_lote_recusa_vencimento_invalido(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    db_conn.commit()
    ag_id = _criar_agendamento(db_conn, operadora_id=op_id)
    db_conn.commit()
    with pytest.raises(ValueError, match="Data inválida no campo data de vencimento"):
        svc.montar_lote(op_id, [ag_id], 100.0, "2026-08-32", None, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_dar_baixa_recusa_data_de_pagamento_invalida(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.commit()
    with pytest.raises(ValueError, match="Data inválida no campo data de pagamento"):
        svc.dar_baixa(ids[0], "2026-08-01T10:00", "pix", db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(ids[0], db_conn)["status"] == "pendente"


# Item 25.12 (F5-02): a consulta da tela do lote filtra, mas o envio pode vir depois de o atendimento mudar.
@pytest.mark.parametrize(
    "mudanca",
    [
        "operadora_id = NULL",
        "operadora_id = (SELECT id FROM operadoras WHERE nome = 'Outra')",
        "status = 'em_atendimento'",
        "tipo = 'compromisso', paciente_id = NULL",
    ],
    ids=["particular", "outra-operadora", "reaberto", "nao-e-atendimento"],
)
def test_montar_lote_recusa_agendamento_que_nao_e_da_operadora_ou_nao_esta_concluido(db_conn, mudanca):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    svc.criar_operadora("Outra", db_conn)
    certo = _criar_agendamento(db_conn, operadora_id=op_id)
    mudou = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-07-02T10:00:00")
    db_conn.execute(f"UPDATE agendamentos SET {mudanca} WHERE id = ?", (mudou,))
    db_conn.commit()

    with pytest.raises(ValueError, match="não é mais um atendimento concluído desta operadora"):
        svc.montar_lote(op_id, [certo, mudou], 100.0, "2026-08-01", None, db_conn, usuario_id=1)

    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_montar_lote_com_agendamento_que_nao_existe_diz_o_motivo_certo(db_conn):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    with pytest.raises(ValueError, match="não é mais um atendimento concluído desta operadora"):
        svc.montar_lote(op_id, [999], 100.0, "2026-08-01", None, db_conn, usuario_id=1)


def test_montar_lote_ve_a_reabertura_feita_entre_a_tela_e_a_gravacao(db_conn, monkeypatch):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    ag_id = _criar_agendamento(db_conn, operadora_id=op_id)
    db_conn.commit()
    sql = "UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_operadora_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="não é mais um atendimento concluído desta operadora"):
        svc.montar_lote(op_id, [ag_id], 100.0, "2026-08-01", None, db_conn, usuario_id=1)


# Item 25.12 (F5-03): valor que não é dinheiro, fração de centavo e parcelas sem limite.
_NAO_E_DINHEIRO = [float("inf"), float("nan"), 1e15, 0.001]
_IDS_NAO_E_DINHEIRO = ["inf", "nan", "acima-do-limite", "menos-de-um-centavo"]


@pytest.mark.parametrize("valor", _NAO_E_DINHEIRO, ids=_IDS_NAO_E_DINHEIRO)
def test_lancamento_recusa_valor_que_nao_e_dinheiro(db_conn, valor):
    _seed_basico(db_conn)
    certo = _despesa_aluguel(db_conn, "2026-08-01")
    t_id = svc.criar_transacao_manual(certo, db_conn, usuario_id=1)
    with pytest.raises(ValueError, match="Informe um valor"):
        svc.criar_transacao_manual({**certo, "valor": valor}, db_conn, usuario_id=1)
    with pytest.raises(ValueError, match="Informe um valor"):
        svc.atualizar_transacao(t_id, {**certo, "valor": valor}, db_conn, usuario_id=1)
    assert [r["valor"] for r in db_conn.execute("SELECT valor FROM transacoes_financeiras")] == [1000.0]


@pytest.mark.parametrize("valor", _NAO_E_DINHEIRO, ids=_IDS_NAO_E_DINHEIRO)
def test_recebimento_e_lote_recusam_valor_que_nao_e_dinheiro(db_conn, valor):
    _seed_basico(db_conn)
    op_id = svc.criar_operadora("Unimed", db_conn)
    particular = _criar_agendamento(db_conn)
    convenio = _criar_agendamento(db_conn, operadora_id=op_id, inicio="2026-07-02T10:00:00")
    db_conn.commit()
    with pytest.raises(ValueError, match="Informe um valor"):
        svc.registrar_recebimento_particular(particular, valor, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    with pytest.raises(ValueError, match="Informe um valor"):
        svc.montar_lote(op_id, [convenio], valor, "2026-08-01", None, db_conn, usuario_id=1)
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


def test_lancamento_grava_o_valor_em_centavos(db_conn):
    _seed_basico(db_conn)
    dados = {**_despesa_aluguel(db_conn, "2026-08-01"), "valor": 10.999}
    t_id = svc.criar_transacao_manual(dados, db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(t_id, db_conn)["valor"] == 11.0
    svc.atualizar_transacao(t_id, {**dados, "valor": 20.004}, db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(t_id, db_conn)["valor"] == 20.0


def test_calcular_parcelas_tem_o_mesmo_limite_da_tela():
    assert len(svc.calcular_parcelas(240.0, 24, "2026-01-10")) == 24
    with pytest.raises(ValueError, match="no máximo 24"):
        svc.calcular_parcelas(250.0, 25, "2026-01-10")
    tela = Path(__file__).resolve().parents[2] / "app/templates/atendimento/agendamentos/detalhes.html"
    campo = re.search(r'<input\b[^>]*\bname="parcelas"[^>]*>', tela.read_text(encoding="utf-8")).group()
    assert re.search(r'\bmax="(\d+)"', campo).group(1) == "24"


# Item 25.25: só não dá quando há menos centavos do que parcelas.
@pytest.mark.parametrize(("total", "quantidade"), [(0.02, 3), (0.23, 24)], ids=["2-em-3", "23-em-24"])
def test_calcular_parcelas_recusa_parcela_menor_que_um_centavo(total, quantidade):
    with pytest.raises(ValueError, match=r"pelo menos R\$ 0,01"):
        svc.calcular_parcelas(total, quantidade, "2026-01-10")


# Item 25.24: o atendimento pode ser reaberto depois de entrar no lote; a comissão não sai sobre ficha em aberto.
def _lote_com_dois(db) -> tuple[int, int]:
    _seed_basico(db)
    op_id = svc.criar_operadora("Unimed", db)
    ag1 = _criar_agendamento(db, operadora_id=op_id)
    ag2 = _criar_agendamento(db, operadora_id=op_id, inicio="2026-07-02T10:00:00")
    db.commit()
    return svc.montar_lote(op_id, [ag1, ag2], 200.0, "2026-08-01", None, db, usuario_id=1), ag2


@pytest.mark.parametrize("status", ["em_atendimento", "faltou"])
def test_dar_baixa_recusa_lote_com_atendimento_nao_concluido(db_conn, status):
    lote_id, ag_id = _lote_com_dois(db_conn)
    db_conn.execute("UPDATE agendamentos SET status = ? WHERE id = ?", (status, ag_id))
    db_conn.commit()

    with pytest.raises(ValueError, match="atendimento que não está concluído"):
        svc.dar_baixa(lote_id, "2026-08-01", None, db_conn, usuario_id=1)

    assert repo.buscar_transacao_por_id(lote_id, db_conn)["status"] == "pendente"
    assert db_conn.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 1


def test_dar_baixa_ve_a_reabertura_feita_entre_a_tela_e_a_gravacao(db_conn, monkeypatch):
    lote_id, ag_id = _lote_com_dois(db_conn)
    sql = "UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_transacao_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="atendimento que não está concluído"):
        svc.dar_baixa(lote_id, "2026-08-01", None, db_conn, usuario_id=1)


def test_dar_baixa_do_lote_passa_depois_de_concluir_de_novo(db_conn):
    lote_id, ag_id = _lote_com_dois(db_conn)
    db_conn.execute("UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?", (ag_id,))
    db_conn.execute("UPDATE agendamentos SET status = 'concluido' WHERE id = ?", (ag_id,))
    db_conn.commit()
    svc.dar_baixa(lote_id, "2026-08-01", None, db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(lote_id, db_conn)["status"] == "pago"


def test_dar_baixa_de_particular_reaberto_continua_valendo(db_conn):
    _seed_basico(db_conn)
    ag_id = _criar_agendamento(db_conn)
    db_conn.commit()
    ids = svc.registrar_recebimento_particular(ag_id, 100.0, "2026-08-01", "pix", 1, 3, db_conn, usuario_id=1)
    db_conn.execute("UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?", (ag_id,))
    db_conn.commit()
    svc.dar_baixa(ids[0], "2026-08-01", None, db_conn, usuario_id=1)
    assert repo.buscar_transacao_por_id(ids[0], db_conn)["status"] == "pago"


# Item 25.25: antes, 473 combinações possíveis eram recusadas e R$ 1,00 em 24 dava 0,04 e a última 0,08.
def test_calcular_parcelas_divide_os_centavos_sem_recusar_nem_acumular():
    for centavos in range(2, 1001):
        for quantidade in range(2, min(centavos, 24) + 1):
            valores = [p["valor"] for p in svc.calcular_parcelas(centavos / 100, quantidade, "2026-01-10")]
            em_centavos = [round(v * 100) for v in valores]
            assert sum(em_centavos) == centavos
            assert max(em_centavos) - min(em_centavos) <= 1
            assert em_centavos == sorted(em_centavos)
            assert valores == [round(v, 2) for v in valores]
