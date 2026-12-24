import pytest

from app.services import calendario as svc_cal
from app.services import documentos as svc_doc
from app.services import financeiro as svc_fin
from app.services import prontuarios as svc_pr
from app.services import servicos as svc_srv

_CASOS = [
    pytest.param(
        lambda conn: svc_fin.criar_operadora("Operadora Rota", conn),
        "/financeiro/operadoras/{}",
        "SELECT ativo FROM operadoras WHERE id = ?",
        id="operadora",
    ),
    pytest.param(
        lambda conn: svc_fin.criar_categoria("Categoria Rota", "despesa", conn),
        "/financeiro/categorias/{}",
        "SELECT ativo FROM categorias_financeiras WHERE id = ?",
        id="categoria",
    ),
    pytest.param(
        lambda conn: svc_srv.criar("ROTA01", "Serviço Rota", conn),
        "/servicos/{}",
        "SELECT ativo FROM servicos WHERE id = ?",
        id="servico",
    ),
    pytest.param(
        lambda conn: svc_cal.criar_evento(1, "Evento Rota", "PONTUAL", None, "2026-12-23", conn),
        "/calendario/{}",
        "SELECT ativo FROM calendario WHERE id = ?",
        id="evento",
    ),
    pytest.param(
        lambda conn: svc_doc.criar_modelo("Modelo Rota", "desc", "geral", "<p>texto</p>", 1, conn),
        "/documentos/modelos/{}",
        "SELECT ativo FROM documento_modelos WHERE id = ?",
        id="modelo_documento",
    ),
    pytest.param(
        lambda conn: svc_pr.criar_modelo("Ficha Rota", "Desc", "<p>HTML</p>", conn),
        "/prontuarios/modelos/{}",
        "SELECT ativo FROM prontuario_modelos WHERE id = ?",
        id="modelo_ficha",
    ),
]


@pytest.mark.parametrize(("criar", "caminho", "leitura"), _CASOS)
def test_ativar_o_que_ja_esta_ativo_mantem_ativo(client_autenticado, db_conn_com_dados, criar, caminho, leitura):
    registro_id = criar(db_conn_com_dados)
    resp = client_autenticado.post(caminho.format(registro_id) + "/ativar", headers={"HX-Request": "true"})
    assert resp.status_code == 200
    assert db_conn_com_dados.execute(leitura, (registro_id,)).fetchone()[0] == 1


@pytest.mark.parametrize(("criar", "caminho", "leitura"), _CASOS)
def test_desativar_duas_vezes_deixa_inativo(client_autenticado, db_conn_com_dados, criar, caminho, leitura):
    registro_id = criar(db_conn_com_dados)
    for _ in range(2):
        resp = client_autenticado.post(caminho.format(registro_id) + "/desativar", headers={"HX-Request": "true"})
        assert resp.status_code == 200
    assert db_conn_com_dados.execute(leitura, (registro_id,)).fetchone()[0] == 0


def test_adicionar_a_agenda_duas_vezes_deixa_na_agenda(client_autenticado, db_conn_com_dados):
    servico_id = svc_srv.criar("ROTA02", "Serviço Agenda", db_conn_com_dados)
    for _ in range(2):
        resp = client_autenticado.post(f"/servicos/{servico_id}/agenda/adicionar", headers={"HX-Request": "true"})
        assert resp.status_code == 200
        assert "Remover da agenda" in resp.text
    linha = db_conn_com_dados.execute("SELECT exibir_agendamento FROM servicos WHERE id = ?", (servico_id,)).fetchone()
    assert linha[0] == 1


def test_remover_da_agenda_o_que_nao_esta_nela_mantem_fora(client_autenticado, db_conn_com_dados):
    servico_id = svc_srv.criar("ROTA03", "Serviço Fora", db_conn_com_dados)
    resp = client_autenticado.post(f"/servicos/{servico_id}/agenda/remover", headers={"HX-Request": "true"})
    assert resp.status_code == 200
    assert "Adicionar à agenda" in resp.text
    linha = db_conn_com_dados.execute("SELECT exibir_agendamento FROM servicos WHERE id = ?", (servico_id,)).fetchone()
    assert linha[0] == 0
