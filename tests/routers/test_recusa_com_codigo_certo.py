from urllib.parse import unquote

import pytest

# Item 1.106 do painel Achados de Uso: registro que não existe e recusa de acesso ou de estado dão 404, 403 ou 409
# com o motivo (desenho do 1.103), sem reabrir a tela como erro de formulário nem sumir com 204 vazio.

_HTMX = {"HX-Request": "true"}


def _motivo(resp) -> str:
    return unquote(resp.headers.get("X-Toast-Error", ""))


def test_transferir_administrador_para_usuario_inexistente_404(client_autenticado):
    resp = client_autenticado.post("/identity/usuarios/999999/transferir-administrador", headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Usuário não encontrado")


def test_trocar_papel_de_usuario_inexistente_404(client_autenticado):
    resp = client_autenticado.post(
        "/identity/usuarios/999999/trocar-papel", data={"papel": "colaborador"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Usuário não encontrado")


def test_horarios_de_usuario_inexistente_404_sem_gravar(client_autenticado, db_conn_com_dados):
    dados = {
        "alvo_usuario_id": "999999",
        "dia_semana": "1",
        "ativo_1": "1",
        "hora_inicio": "08:00",
        "hora_fim": "12:00",
        "duracao_padrao_minutos": "30",
    }
    resp = client_autenticado.post("/identity/horarios", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Usuário não encontrado")
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM usuario_horarios").fetchone()[0] == 0


def test_tornar_usuario_pessoa_inexistente_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/999999/tornar-usuario", data={"papel": "colaborador", "email": "novo@teste.com"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Pessoa não encontrada")
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("url", "motivo"),
    [
        ("/identity/usuarios/999999/ativar", "Usuário não encontrado."),
        ("/identity/usuarios/999999/desativar", "Usuário não encontrado."),
        ("/pessoas-juridicas/999999/ativar", "Pessoa jurídica não encontrada."),
        ("/pessoas-juridicas/999999/desativar", "Pessoa jurídica não encontrada."),
    ],
)
def test_ativar_ou_desativar_usuario_ou_pj_inexistente_404(client_autenticado, url, motivo):
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, motivo)


def test_vincular_responsavel_a_paciente_inexistente_404(client_autenticado):
    resp = client_autenticado.post(
        "/pacientes/999999/responsaveis", data={"pessoa_id": "2", "grau": "pai"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Paciente não encontrado")


def test_reativar_paciente_ativo_409_com_o_motivo(client_autenticado):
    resp = client_autenticado.post("/pacientes/1/reativar", headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Paciente já está ativo")


def test_editar_data_de_anexo_inexistente_do_paciente_404(client_autenticado):
    resp = client_autenticado.post(
        "/pacientes/1/anexos/999999/editar-data", data={"data_aquisicao": "2026-01-10"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Anexo não encontrado")


def test_remover_anexo_inexistente_do_paciente_404(client_autenticado):
    resp = client_autenticado.delete("/pacientes/1/anexos/999999", headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Anexo não encontrado")


# Item 1.123: editar ou remover serviço com o rel_id de outro agendamento respondia sucesso sem mudar nada.
def _servico_de_outro_agendamento(db) -> tuple[int, int]:
    from tests.routers.test_atendimento import _agendamento_com_servico

    ag_id, rel_id = _agendamento_com_servico(db)
    outro = db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)"
        " VALUES (1, 1, 'atendimento', '2026-12-19T10:00:00', '2026-12-19T10:30:00', 'agendado')"
    ).lastrowid
    rel_alheio = db.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario)"
        " SELECT ?, servico_id, 2, 20.0 FROM agendamento_servicos WHERE id = ?",
        (outro, rel_id),
    ).lastrowid
    db.commit()
    return ag_id, rel_alheio


def _servicos_e_auditoria(db) -> tuple:
    servicos = [tuple(r) for r in db.execute("SELECT id, quantidade, valor_unitario FROM agendamento_servicos")]
    return servicos, db.execute("SELECT COUNT(*) FROM log_auditoria").fetchone()[0]


def test_editar_servico_de_outro_agendamento_404_sem_gravar(client_autenticado, db_conn_com_dados):
    ag_id, rel_alheio = _servico_de_outro_agendamento(db_conn_com_dados)
    antes = _servicos_e_auditoria(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/atendimento/{ag_id}/servicos/{rel_alheio}/editar",
        data={"quantidade": "5", "valor_unitario": "50,00"},
        headers=_HTMX,
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Serviço não encontrado neste agendamento")
    assert _servicos_e_auditoria(db_conn_com_dados) == antes


def test_remover_servico_de_outro_agendamento_404_sem_gravar(client_autenticado, db_conn_com_dados):
    ag_id, rel_alheio = _servico_de_outro_agendamento(db_conn_com_dados)
    antes = _servicos_e_auditoria(db_conn_com_dados)
    resp = client_autenticado.post(f"/atendimento/{ag_id}/servicos/{rel_alheio}/remover", headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Serviço não encontrado neste agendamento")
    assert _servicos_e_auditoria(db_conn_com_dados) == antes


def test_reagendar_mensagem_que_nao_esta_pendente_403(client_autenticado, db_conn_com_dados):
    from tests.routers.test_mensageria import _seed_mensagem

    mid = _seed_mensagem(db_conn_com_dados, status="enviado")
    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar", data={"agendado_para": "2099-01-10T10:00"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (403, "Esta mensagem não pode ser editada.")


def test_enviar_documento_inexistente_por_whatsapp_404(client_autenticado):
    dados = {"arquivo_id": "1", "finalidade": "envio_documento"}
    resp = client_autenticado.post("/documentos/999999/enviar-whatsapp", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Documento não encontrado")


def test_enviar_documento_de_outro_profissional_por_whatsapp_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel
    from tests.routers.test_documentos import _criar_documento_de

    doc_id = _criar_documento_de(db_conn_com_dados, 1, "finalizado")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro.envio@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    dados = {"arquivo_id": "1", "finalidade": "envio_documento"}
    resp = client_autenticado.post(f"/documentos/{doc_id}/enviar-whatsapp", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (403, "Acesso negado")


def test_editar_modelo_de_documento_inexistente_404(client_autenticado):
    resp = client_autenticado.post(
        "/documentos/modelos/999999/editar", data={"titulo": "Modelo", "conteudo": ""}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Modelo não encontrado")


def test_editar_modelo_de_ficha_inexistente_404(client_autenticado):
    resp = client_autenticado.post(
        "/prontuarios/modelos/999999/editar", data={"titulo": "Modelo", "conteudo": ""}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (404, "Modelo não encontrado")


def test_recebimento_particular_de_agendamento_inexistente_404(client_autenticado):
    dados = {"agendamento_id": "999999", "valor": "100", "data_vencimento": "2026-12-01", "forma_pagamento": "pix"}
    resp = client_autenticado.post("/financeiro/transacoes/recebimento-particular", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Agendamento não encontrado.")


def test_editar_categoria_do_sistema_409_sem_gravar(client_autenticado, db_conn_com_dados):
    sql = "SELECT id, nome FROM categorias_financeiras WHERE sistema = 1 ORDER BY id LIMIT 1"
    cat_id, nome = db_conn_com_dados.execute(sql).fetchone()
    resp = client_autenticado.post(
        f"/financeiro/categorias/{cat_id}/editar", data={"nome": "Outro nome", "tipo": "receita"}, headers=_HTMX
    )
    assert (resp.status_code, _motivo(resp)) == (409, "Categorias do sistema não podem ser editadas.")
    assert db_conn_com_dados.execute(sql).fetchone()[1] == nome


def test_editar_lancamento_que_nao_esta_pendente_409(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    cat_id = db.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()[0]
    t_id = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, data_pagamento,"
        " status) VALUES ('despesa', ?, 'Aluguel pago', 150.0, '2026-08-01', '2026-08-01', 'pago')",
        (cat_id,),
    ).lastrowid
    db.commit()
    dados = {"descricao": "Mudado", "valor": "10", "data_vencimento": "2026-08-01", "categoria_id": str(cat_id)}
    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/editar", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Apenas lançamentos pendentes podem ser editados.")


@pytest.mark.parametrize(
    ("url", "motivo"),
    [
        ("/financeiro/operadoras/999999/ativar", "Operadora não encontrada."),
        ("/financeiro/operadoras/999999/desativar", "Operadora não encontrada."),
        ("/financeiro/categorias/999999/ativar", "Categoria não encontrada."),
        ("/financeiro/categorias/999999/desativar", "Categoria não encontrada."),
        ("/pops/999999/reativar", "Modelo de POP não encontrado."),
        ("/pops/categorias/999999/inativar", "Categoria não encontrada."),
        ("/pops/categorias/999999/reativar", "Categoria não encontrada."),
    ],
)
def test_ativar_ou_desativar_registro_do_financeiro_ou_pop_inexistente_404(client_autenticado, url, motivo):
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, motivo)
