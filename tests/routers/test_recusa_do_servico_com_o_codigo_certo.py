from urllib.parse import unquote

import pytest

from app import erros

# Item 1.125 do painel Achados de Uso: a recusa que vem do serviço sai com o código do tipo de recusa
# (404 não existe, 403 não é do usuário, 409 o estado não deixa) e só a regra de formulário fica 422.

_HTMX = {"HX-Request": "true"}


def _motivo(resp) -> str:
    return unquote(resp.headers.get("X-Toast-Error", ""))


def _agendamento(db, status: str, usuario_id: int = 1) -> int:
    cur = db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo) "
        "VALUES (?, 1, '2026-12-21T09:00:00', '2026-12-21T09:30:00', ?, 'atendimento')",
        (usuario_id, status),
    )
    db.commit()
    return cur.lastrowid


def test_status_da_recusa_escolhe_o_codigo_pelo_tipo():
    import app.services.recusas as recusas

    assert erros.status_da_recusa(recusas.RegistroNaoEncontradoError("x")) == 404
    assert erros.status_da_recusa(recusas.AcessoNegadoError("x")) == 403
    assert erros.status_da_recusa(recusas.AcaoNaoPermitidaError("x")) == 409
    assert erros.status_da_recusa(ValueError("x")) == 422


def test_transicao_de_status_que_o_estado_nao_permite_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "agendado")
    resp = client_autenticado.post(f"/atendimento/{ag_id}/status", data={"status": "concluido"}, headers=_HTMX)
    assert resp.status_code == 409
    assert _motivo(resp).startswith("Transição inválida: 'agendado' → 'concluido'.")


def test_iniciar_atendimento_sem_servico_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "em_espera")
    resp = client_autenticado.post(f"/atendimento/{ag_id}/status", data={"status": "em_atendimento"}, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "É necessário ao menos um serviço para iniciar o atendimento")


def test_reabrir_agendamento_que_nao_esta_concluido_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "agendado")
    resp = client_autenticado.post(f"/atendimento/{ag_id}/reabrir", headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Só é possível reabrir agendamentos com status 'concluído'")


def test_reenviar_mensagem_de_paciente_sem_telefone_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "agendado")
    resp = client_autenticado.post(f"/atendimento/{ag_id}/reenviar", data={"tipo_mensagem": "agendamento"})
    assert (resp.status_code, resp.json()) == (409, {"erro": "Paciente sem telefone cadastrado"})


def test_enviar_documento_em_rascunho_por_whatsapp_409(client_autenticado, db_conn_com_dados):
    from tests.routers.test_documentos import _criar_documento_de

    doc_id = _criar_documento_de(db_conn_com_dados, 1, "rascunho")
    dados = {"arquivo_id": "1", "finalidade": "envio_documento"}
    resp = client_autenticado.post(f"/documentos/{doc_id}/enviar-whatsapp", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Documento deve estar finalizado ou assinado")


def test_enviar_arquivo_que_nao_e_do_documento_por_whatsapp_404(client_autenticado, db_conn_com_dados):
    from tests.routers.test_documentos import _criar_documento_de

    doc_id = _criar_documento_de(db_conn_com_dados, 1, "finalizado")
    dados = {"arquivo_id": "999999", "finalidade": "envio_documento"}
    resp = client_autenticado.post(f"/documentos/{doc_id}/enviar-whatsapp", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Arquivo não pertence ao documento")


def test_enviar_documento_com_finalidade_invalida_segue_422(client_autenticado, db_conn_com_dados):
    from tests.routers.test_documentos import _criar_documento_de

    doc_id = _criar_documento_de(db_conn_com_dados, 1, "finalizado")
    dados = {"arquivo_id": "1", "finalidade": "mensagem_livre"}
    resp = client_autenticado.post(f"/documentos/{doc_id}/enviar-whatsapp", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "Finalidade inválida para envio de documento")


def test_recebimento_particular_de_atendimento_nao_concluido_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "agendado")
    dados = {"agendamento_id": str(ag_id), "valor": "100", "data_vencimento": "2026-12-01", "forma_pagamento": "pix"}
    resp = client_autenticado.post("/financeiro/transacoes/recebimento-particular", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (
        409,
        "Recebimento só pode ser lançado para atendimentos concluídos.",
    )


def test_recebimento_particular_sem_valor_segue_422(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "concluido")
    dados = {"agendamento_id": str(ag_id), "valor": "0", "data_vencimento": "2026-12-01", "forma_pagamento": "pix"}
    resp = client_autenticado.post("/financeiro/transacoes/recebimento-particular", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "Informe um valor maior que zero.")


def test_tornar_usuario_pessoa_que_ja_e_usuario_409(client_autenticado):
    dados = {"papel": "profissional", "email": "outro@teste.com"}
    resp = client_autenticado.post("/pessoas/1/tornar-usuario", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Esta pessoa já é um usuário do sistema.")


def _auditoria_do_optin(db) -> int:
    sql = "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'wapp_optin' AND entidade_id = 999999"
    return db.execute(sql).fetchone()[0]


@pytest.mark.parametrize(
    "url, pessoa_no_formulario",
    [
        ("/pessoas/999999/optin", False),
        ("/pessoas/999999/optout", False),
        ("/mensageria/optin/conceder", True),
        ("/mensageria/optin/revogar", True),
    ],
)
def test_consentimento_de_pessoa_inexistente_404_sem_gravar(
    client_autenticado, db_conn_com_dados, url, pessoa_no_formulario
):
    dados = {"numero": "+5511999990000", **({"pessoa_id": "999999"} if pessoa_no_formulario else {})}
    resp = client_autenticado.post(url, data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Pessoa não encontrada")
    assert _auditoria_do_optin(db_conn_com_dados) == 0


@pytest.mark.parametrize("url", ["/whatsapp/optin/999999", "/whatsapp/optout/999999"])
def test_consentimento_pela_api_de_pessoa_inexistente_404_sem_gravar(client_autenticado, db_conn_com_dados, url):
    resp = client_autenticado.post(url, json={"numero": "+5511999990000"})
    assert (resp.status_code, resp.json()) == (404, {"detail": "nao_encontrado"})
    assert _auditoria_do_optin(db_conn_com_dados) == 0


# Item 1.127: as mesmas regras na marca de "não é duplicidade" e na Ficha de Evolução.
def _marcas(db) -> int:
    return db.execute("SELECT COUNT(*) FROM pessoas_nao_duplicadas").fetchone()[0]


def test_nao_duplicidade_com_cadastro_inexistente_404_sem_gravar(client_autenticado, db_conn_com_dados):
    dados = {"pessoa_a_id": "1", "pessoa_b_id": "999999"}
    resp = client_autenticado.post("/pessoas/duplicidades/nao-duplicidade", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Cadastro não encontrado.")
    assert _marcas(db_conn_com_dados) == 0


def _ficha(db) -> tuple[int, int]:
    from app.services import prontuarios as svc_prontuarios

    ag_id = _agendamento(db, "em_atendimento")
    return ag_id, svc_prontuarios.criar(ag_id, 1, "<p>Original</p>", db)


def _conteudo(db, pr_id: int) -> str:
    return db.execute("SELECT conteudo FROM prontuarios WHERE id = ?", (pr_id,)).fetchone()[0]


def test_editar_ficha_assinada_no_meio_do_pedido_409(client_autenticado, db_conn_com_dados, monkeypatch):
    from app.services import prontuarios as svc_prontuarios
    from tests.services.concorrencia import outro_pedido_na_leitura

    _, pr_id = _ficha(db_conn_com_dados)
    sql = "UPDATE prontuarios SET assinado = 1 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc_prontuarios.repo, "buscar_por_id", db_conn_com_dados, sql, (pr_id,))
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/editar", data={"conteudo": "<p>Novo</p>"}, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Prontuário assinado não pode ser editado")
    assert "Original" in _conteudo(db_conn_com_dados, pr_id)


def test_editar_ficha_sem_conteudo_segue_422(client_autenticado, db_conn_com_dados):
    _, pr_id = _ficha(db_conn_com_dados)
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/editar", data={"conteudo": ""}, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "O conteúdo do prontuário é obrigatório.")
    assert "Original" in _conteudo(db_conn_com_dados, pr_id)


# Item 1.127: mover, remarcar e converter recusam o estado do agendamento com 409; o horário inválido segue 422.
def test_mover_agendamento_concluido_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "concluido")
    horario = {"novo_inicio": "2030-01-07T10:00", "novo_fim": "2030-01-07T10:30"}
    resp = client_autenticado.post(f"/atendimento/{ag_id}/mover", json=horario)
    assert (resp.status_code, resp.json()) == (
        409,
        {"erro": "Somente agendamentos com status 'agendado' ou 'confirmado' podem ser movidos"},
    )


def test_mover_agendamento_para_o_passado_segue_422(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "agendado")
    horario = {"novo_inicio": "2020-01-06T10:00", "novo_fim": "2020-01-06T10:30"}
    resp = client_autenticado.post(f"/atendimento/{ag_id}/mover", json=horario)
    assert (resp.status_code, resp.json()) == (
        422,
        {"erro": "Não é possível mover um agendamento para um horário no passado"},
    )


def test_remarcar_agendamento_concluido_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "concluido")
    horario = {"novo_inicio": "2030-01-07T10:00", "novo_fim": "2030-01-07T10:30"}
    resp = client_autenticado.post(f"/atendimento/{ag_id}/remarcar", data=horario, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (
        409,
        "Apenas agendamentos 'agendado' ou 'confirmado' podem ser remarcados",
    )


def test_converter_agendamento_que_nao_esta_agendado_409(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento(db_conn_com_dados, "em_espera")
    dados = {"novo_tipo": "compromisso", "observacoes": "Reunião"}
    resp = client_autenticado.post(f"/atendimento/{ag_id}/converter", data=dados, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (409, "Conversão de tipo permitida apenas em status 'agendado'")
