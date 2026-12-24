import json
from datetime import datetime

import pytest

from app.services import atendimento as svc


# Item 25.2: a fila olha a hora atual; os agendamentos deste arquivo são de 09 a 11/11/2026.
@pytest.fixture(autouse=True)
def _hoje_e_primeiro_de_novembro(monkeypatch):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 11, 1, 9, 0, 0))


def _setup(db, com_identidade=False):
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Claudia Valerio de Souza', '00000000000', 'p@p.com')"
    )
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    if com_identidade:
        db.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM 12345')")
    else:
        db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Ana Paciente', '11111111111', 'q@q.com', '+5511988887777')"
    )
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-conf', 'tpl_confirmacao', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}]',
                'confirmacao_agendamento')
        """
    )
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-lemb', 'tpl_lembrete', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}. Toque para confirmar."},
                {"type": "BUTTONS"}]',
                'lembrete_consulta')
        """
    )
    db.commit()


def _criar_administrador_com_endereco(db, email, nome, logradouro):
    pessoa_id = db.execute(
        "INSERT INTO pessoas (nome_completo, email, logradouro) VALUES (?, ?, ?)",
        (nome, email, logradouro),
    ).lastrowid
    usuario_id = db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, 'h', 'administrador')",
        (pessoa_id, email),
    ).lastrowid
    db.commit()
    return usuario_id


def _criar_agendamento(db, data_hora_inicio="2026-11-10T09:00:00", data_hora_fim="2026-11-10T09:30:00"):
    cur = db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, ?, ?, 'agendado')
        """,
        (data_hora_inicio, data_hora_fim),
    )
    db.commit()
    return cur.lastrowid


class TestMontagemComponentesConfirmacaoLembrete:
    def test_confirmacao_e_lembrete_geram_4_parametros_corretos(self, db_conn):
        _setup(db_conn, com_identidade=True)
        ag_id = _criar_agendamento(db_conn)

        n = svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)
        assert n == 2

        rows = db_conn.execute(
            "SELECT template_nome, template_params, finalidade FROM mensagem_fila ORDER BY id"
        ).fetchall()
        assert len(rows) == 2

        confirmacao, lembrete = rows
        assert confirmacao["template_nome"] == "tpl_confirmacao"
        assert confirmacao["finalidade"] == "confirmacao_agendamento"
        assert lembrete["template_nome"] == "tpl_lembrete"
        assert lembrete["finalidade"] == "lembrete_consulta"

        for row in rows:
            params = json.loads(row["template_params"])
            assert params["agendamento_id"] == ag_id
            body = next(c for c in params["componentes"] if c["type"] == "body")
            textos = [p["text"] for p in body["parameters"]]
            assert len(textos) == 4
            assert textos[0] == "Ana Paciente"
            assert textos[1] == "10/11/2026 às 09:00"
            assert textos[2] == "Claudia Souza — CRM 12345"
            # cabecalho_endereco pode ser vazio (sem PJ/endereço cadastrado) — mas a
            # posição 4 sempre deve existir no contrato.
            assert len(textos) == 4

    def test_agendamento_id_preservado_no_reenvio(self, db_conn, monkeypatch):
        _setup(db_conn)
        monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 11, 9, 9, 0, 0))
        ag_id = _criar_agendamento(db_conn, "2026-11-10T09:00:00", "2026-11-10T09:30:00")
        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)
        db_conn.execute("UPDATE agendamentos SET status = 'agendado' WHERE id = ?", (ag_id,))
        db_conn.commit()

        svc.reenviar_mensagem(ag_id, "agendamento", db_conn)

        rows = db_conn.execute(
            "SELECT template_params FROM mensagem_fila WHERE template_nome = 'tpl_confirmacao'"
        ).fetchall()
        assert len(rows) == 2
        for row in rows:
            params = json.loads(row["template_params"])
            assert params["agendamento_id"] == ag_id

    def test_sem_template_configurado_nao_enfileira(self, db_conn):
        _setup(db_conn)
        db_conn.execute("DELETE FROM wapp_templates")
        db_conn.commit()
        ag_id = _criar_agendamento(db_conn)
        n = svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)
        assert n == 0

    def test_sem_confirmacao_enfileira_so_o_lembrete(self, db_conn):
        _setup(db_conn)
        ag_id = _criar_agendamento(db_conn)
        n = svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn, confirmacao=False)
        assert n == 1
        rows = db_conn.execute("SELECT finalidade, agendado_para FROM mensagem_fila").fetchall()
        assert [(r["finalidade"], r["agendado_para"]) for r in rows] == [("lembrete_consulta", "2026-11-09T09:00:00")]

    def test_confirmacao_e_lembrete_endereco_usa_administrador_ativo(self, db_conn):
        _setup(db_conn, com_identidade=True)
        db_conn.execute("UPDATE pessoas SET logradouro = 'Rua do Profissional' WHERE id = 1")
        db_conn.commit()
        _criar_administrador_com_endereco(db_conn, "admin@c.com", "Admin Clinica", "Rua do Administrador")
        ag_id = _criar_agendamento(db_conn)

        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)

        rows = db_conn.execute("SELECT template_params FROM mensagem_fila ORDER BY id").fetchall()
        assert len(rows) == 2
        for row in rows:
            params = json.loads(row["template_params"])
            body = next(c for c in params["componentes"] if c["type"] == "body")
            textos = [p["text"] for p in body["parameters"]]
            assert "Rua do Administrador" in textos[3]
            assert "Rua do Profissional" not in textos[3]

    def test_confirmacao_e_lembrete_endereco_em_uma_linha(self, db_conn):
        _setup(db_conn)
        _criar_administrador_com_endereco(db_conn, "admin@c.com", "Admin Clinica", "Rua do Administrador")
        db_conn.execute("UPDATE pessoas SET bairro = 'Centro' WHERE nome_completo = 'Admin Clinica'")
        db_conn.commit()
        ag_id = _criar_agendamento(db_conn)

        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)

        rows = db_conn.execute("SELECT template_params FROM mensagem_fila ORDER BY id").fetchall()
        assert len(rows) == 2
        for row in rows:
            body = next(c for c in json.loads(row["template_params"])["componentes"] if c["type"] == "body")
            assert body["parameters"][3]["text"] == "Rua do Administrador | Centro"


class TestRegraD4LembreteDiaNaoUtil:
    def test_d1_dia_util_mantem_mesmo_horario_do_atendimento(self, db_conn):
        _setup(db_conn)
        # 2026-11-10 é terça-feira; D-1 = segunda 2026-11-09 (dia útil).
        ag_id = _criar_agendamento(db_conn, "2026-11-10T09:00:00", "2026-11-10T09:30:00")
        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)
        row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE template_nome = 'tpl_lembrete'").fetchone()
        assert row["agendado_para"] == "2026-11-09T09:00:00"

    def test_d1_fim_de_semana_envia_no_proprio_dia_as_12h01(self, db_conn):
        _setup(db_conn)
        # 2026-11-09 é segunda-feira; D-1 = domingo 2026-11-08 (fim de semana).
        ag_id = _criar_agendamento(db_conn, "2026-11-09T09:00:00", "2026-11-09T09:30:00")
        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-09T09:00:00", db_conn)
        row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE template_nome = 'tpl_lembrete'").fetchone()
        assert row["agendado_para"] == "2026-11-08T12:01:00"

    def test_d1_feriado_em_dia_util_envia_no_proprio_dia_as_12h01(self, db_conn):
        _setup(db_conn)
        # 2026-11-11 é quarta-feira; D-1 = terça 2026-11-10 (dia útil, mas bloqueado no calendário).
        db_conn.execute(
            "INSERT INTO calendario (criado_por, titulo, data_programada, ativo) "
            "VALUES (1, 'Feriado Teste', '2026-11-10', 1)"
        )
        db_conn.commit()
        ag_id = _criar_agendamento(db_conn, "2026-11-11T09:00:00", "2026-11-11T09:30:00")
        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-11T09:00:00", db_conn)
        row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE template_nome = 'tpl_lembrete'").fetchone()
        assert row["agendado_para"] == "2026-11-10T12:01:00"


class TestAtendimentoPertoOuNoPassado:
    """Item 25.2: hoje é 01/11/2026, 09:00."""

    def _finalidades(self, db):
        return [linha[0] for linha in db.execute("SELECT finalidade FROM mensagem_fila ORDER BY id")]

    @pytest.mark.parametrize("inicio", ["2026-10-31T09:00:00", "2026-11-01T09:00:00"], ids=["ontem", "agora"])
    def test_atendimento_que_ja_comecou_nao_avisa_o_paciente(self, db_conn, inicio):
        _setup(db_conn)
        ag_id = _criar_agendamento(db_conn, inicio, "2026-11-01T09:30:00")
        assert svc.enfileirar_mensagens_agendamento(ag_id, 1, inicio, db_conn) == 0
        assert self._finalidades(db_conn) == []

    def test_atendimento_daqui_a_2_horas_so_manda_a_confirmacao(self, db_conn):
        _setup(db_conn)
        ag_id = _criar_agendamento(db_conn, "2026-11-01T11:00:00", "2026-11-01T11:30:00")
        assert svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-01T11:00:00", db_conn) == 1
        assert self._finalidades(db_conn) == ["confirmacao_agendamento"]

    def test_sem_modelo_de_confirmacao_o_lembrete_atrasado_sai(self, db_conn):
        _setup(db_conn)
        db_conn.execute("DELETE FROM wapp_templates WHERE finalidade = 'confirmacao_agendamento'")
        ag_id = _criar_agendamento(db_conn, "2026-11-01T11:00:00", "2026-11-01T11:30:00")
        assert svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-01T11:00:00", db_conn) == 1
        assert self._finalidades(db_conn) == ["lembrete_consulta"]

    def test_passar_a_remarcado_cancela_o_lembrete(self, db_conn):
        _setup(db_conn)
        ag_id = _criar_agendamento(db_conn)
        svc.enfileirar_mensagens_agendamento(ag_id, 1, "2026-11-10T09:00:00", db_conn)
        db_conn.commit()
        svc.transicionar_status(ag_id, "remarcado", db_conn)
        situacoes = {linha[0] for linha in db_conn.execute("SELECT status FROM mensagem_fila")}
        assert situacoes == {"cancelado"}
