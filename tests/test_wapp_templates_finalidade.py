import sqlite3

import pytest

from app.repositories.mensageria import (
    atualizar_finalidade_template,
    buscar_template_por_finalidade,
)


def _inserir_template(conn, nome, status="APPROVED", finalidade=None):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES (?, ?, 'pt_BR', 'UTILITY', ?, '[]', ?)
        """,
        (nome, nome, status, finalidade),
    )
    conn.commit()
    return conn.execute("SELECT id FROM wapp_templates WHERE nome = ?", (nome,)).fetchone()["id"]


class TestBuscarTemplatePorFinalidade:
    def test_retorna_none_quando_nenhum_configurado(self, db_conn):
        result = buscar_template_por_finalidade("envio_documento", db_conn)
        assert result is None

    def test_retorna_template_correto_quando_configurado(self, db_conn):
        _inserir_template(db_conn, "tpl_envio", finalidade="envio_documento")
        result = buscar_template_por_finalidade("envio_documento", db_conn)
        assert result is not None
        assert result["nome"] == "tpl_envio"
        assert result["finalidade"] == "envio_documento"

    def test_retorna_none_para_template_nao_approved(self, db_conn):
        _inserir_template(db_conn, "tpl_pending", status="PENDING", finalidade="lembrete_consulta")
        result = buscar_template_por_finalidade("lembrete_consulta", db_conn)
        assert result is None

    def test_ignora_outras_finalidades(self, db_conn):
        _inserir_template(db_conn, "tpl_conf", finalidade="confirmacao_agendamento")
        result = buscar_template_por_finalidade("envio_documento", db_conn)
        assert result is None


class TestAtualizarFinalidadeTemplate:
    def test_atualiza_corretamente(self, db_conn):
        tpl_id = _inserir_template(db_conn, "tpl_a")
        atualizar_finalidade_template(tpl_id, "envio_documento", db_conn)
        db_conn.commit()
        row = db_conn.execute("SELECT finalidade FROM wapp_templates WHERE id = ?", (tpl_id,)).fetchone()
        assert row["finalidade"] == "envio_documento"

    def test_segunda_atribuicao_mesma_finalidade_lanca_integrity_error(self, db_conn):
        tpl_a = _inserir_template(db_conn, "tpl_b1")
        tpl_b = _inserir_template(db_conn, "tpl_b2")
        atualizar_finalidade_template(tpl_a, "lembrete_consulta", db_conn)
        db_conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            atualizar_finalidade_template(tpl_b, "lembrete_consulta", db_conn)
            db_conn.commit()

    def test_limpeza_permite_nova_atribuicao(self, db_conn):
        tpl_a = _inserir_template(db_conn, "tpl_c1")
        tpl_b = _inserir_template(db_conn, "tpl_c2")
        atualizar_finalidade_template(tpl_a, "confirmacao_agendamento", db_conn)
        db_conn.commit()
        # Remove do primeiro
        atualizar_finalidade_template(tpl_a, None, db_conn)
        db_conn.commit()
        # Agora pode atribuir ao segundo
        atualizar_finalidade_template(tpl_b, "confirmacao_agendamento", db_conn)
        db_conn.commit()
        row = db_conn.execute("SELECT finalidade FROM wapp_templates WHERE id = ?", (tpl_b,)).fetchone()
        assert row["finalidade"] == "confirmacao_agendamento"

    def test_remocao_finalidade_funciona(self, db_conn):
        tpl_id = _inserir_template(db_conn, "tpl_d", finalidade="envio_documento")
        atualizar_finalidade_template(tpl_id, None, db_conn)
        db_conn.commit()
        row = db_conn.execute("SELECT finalidade FROM wapp_templates WHERE id = ?", (tpl_id,)).fetchone()
        assert row["finalidade"] is None
