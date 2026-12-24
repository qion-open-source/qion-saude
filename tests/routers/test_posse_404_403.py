import pytest

from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel

_DE_OUTRO = {"erro": "Agendamento pertence a outro profissional"}

# Item 19.113: rotas do agendamento que distinguem "não existe" (404) de "é de outro profissional" (403).
_ROTAS_DO_AGENDAMENTO = [
    pytest.param("get", "/atendimento/{ag}", None, "Agendamento não encontrado", id="detalhes"),
    pytest.param("get", "/atendimento/{ag}/editar", None, "Agendamento não encontrado", id="editar-tela"),
    pytest.param("post", "/atendimento/{ag}/editar", {}, "Agendamento não encontrado", id="editar"),
    pytest.param(
        "post", "/atendimento/{ag}/status", {"status": "confirmado"}, "Agendamento não encontrado", id="status"
    ),
    pytest.param("post", "/atendimento/{ag}/reabrir", {}, "Agendamento não encontrado", id="reabrir"),
    pytest.param("post", "/atendimento/{ag}/mover", {}, "Agendamento não encontrado", id="mover"),
    pytest.param("post", "/atendimento/{ag}/converter", {}, "Agendamento não encontrado", id="converter"),
    pytest.param("post", "/atendimento/{ag}/remarcar", {}, "Agendamento não encontrado", id="remarcar"),
    pytest.param("get", "/atendimento/{ag}/servicos/novo", None, "Não encontrado", id="servico-novo"),
    pytest.param("post", "/atendimento/{ag}/servicos", {}, "Não encontrado", id="servico-incluir"),
    pytest.param("get", "/atendimento/{ag}/servicos/1/editar", None, "Não encontrado", id="servico-editar-tela"),
    pytest.param("post", "/atendimento/{ag}/servicos/1/editar", {}, "Não encontrado", id="servico-editar"),
    pytest.param("post", "/atendimento/{ag}/servicos/1/remover", {}, "Não encontrado", id="servico-remover"),
    pytest.param(
        "post", "/atendimento/{ag}/reenviar", {"tipo_mensagem": "lembrete"}, "Agendamento não encontrado", id="reenviar"
    ),
    pytest.param("post", "/atendimento/{ag}/optin-conceder", {}, "Agendamento não encontrado.", id="optin-conceder"),
    pytest.param("post", "/atendimento/{ag}/anexos", "arquivo", "Agendamento não encontrado", id="anexos-enviar"),
    pytest.param("get", "/atendimento/{ag}/anexos/1/baixar", None, "Agendamento não encontrado", id="anexo-baixar"),
    pytest.param("get", "/atendimento/{ag}/anexos/1/preview", None, "Agendamento não encontrado", id="anexo-preview"),
    pytest.param("delete", "/atendimento/{ag}/anexos/1", None, "Agendamento não encontrado", id="anexo-remover"),
]


def _pedir(client, metodo, caminho, dados):
    if dados == "arquivo":
        return client.post(caminho, files={"arquivos": ("a.png", b"\x89PNG", "image/png")})
    if dados is None:
        return getattr(client, metodo)(caminho)
    return client.post(caminho, data=dados)


def _agendamento_de(db, usuario_id: int) -> int:
    cur = db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)
        VALUES (?, 1, '2026-12-21T09:00:00', '2026-12-21T09:30:00', 'agendado', 'atendimento')
        """,
        (usuario_id,),
    )
    db.commit()
    return cur.lastrowid


@pytest.mark.parametrize(("metodo", "caminho", "dados", "mensagem"), _ROTAS_DO_AGENDAMENTO)
def test_agendamento_que_nao_existe_responde_404(client_autenticado, metodo, caminho, dados, mensagem):
    resp = _pedir(client_autenticado, metodo, caminho.format(ag=999999), dados)

    assert resp.status_code == 404
    assert resp.json() == {"erro": mensagem}


@pytest.mark.parametrize(("metodo", "caminho", "dados", "mensagem"), _ROTAS_DO_AGENDAMENTO)
def test_agendamento_de_outro_profissional_responde_403(
    client_autenticado, db_conn_com_dados, metodo, caminho, dados, mensagem
):
    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-posse@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-posse@teste.com")
    ag_id = _agendamento_de(db_conn_com_dados, dono_id)
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))

    resp = _pedir(client_autenticado, metodo, caminho.format(ag=ag_id), dados)

    assert resp.status_code == 403
    assert resp.json() == _DE_OUTRO


def test_gateway_da_ficha_agendamento_que_nao_existe_responde_404(client_autenticado):
    resp = client_autenticado.get("/prontuarios/agendamento/999999")

    assert resp.status_code == 404
    assert resp.json() == {"erro": "Agendamento não encontrado"}


def test_gateway_da_ficha_agendamento_de_outro_profissional_responde_403(client_autenticado, db_conn_com_dados):
    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-gateway@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-gateway@teste.com")
    ag_id = _agendamento_de(db_conn_com_dados, dono_id)
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")

    assert resp.status_code == 403
    assert resp.json() == _DE_OUTRO


@pytest.mark.parametrize("sufixo", ["", "/editar", "/assinar"])
def test_ficha_propria_em_agendamento_de_outro_profissional_responde_403(client_autenticado, db_conn_com_dados, sufixo):
    autor_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "autor-ficha@teste.com")
    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-ficha@teste.com")
    ag_id = _agendamento_de(db_conn_com_dados, dono_id)
    db_conn_com_dados.execute("UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?", (ag_id,))
    cur = db_conn_com_dados.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, ?, '<p>Nota</p>', '2026-12-21')",
        (ag_id, autor_id),
    )
    db_conn_com_dados.commit()
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(autor_id))

    resp = client_autenticado.get(f"/prontuarios/{cur.lastrowid}{sufixo}")

    assert resp.status_code == 403
    assert resp.json() == _DE_OUTRO


def test_revogar_certificado_de_outro_usuario_responde_403(client_autenticado, db_conn_com_dados):
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-cert@teste.com")
    cur = db_conn_com_dados.execute(
        "INSERT INTO certificados_icp (usuario_id, tipo, titular, thumbprint, validade_ate) "
        "VALUES (?, 'a1', 'Outro', 'ab12', '2030-01-01')",
        (outro_id,),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.post("/identity/certificado/revogar", data={"cert_id": str(cur.lastrowid)})

    assert resp.status_code == 403
    assert resp.json() == {"erro": "Certificado pertence a outro usuário"}
    ativo = db_conn_com_dados.execute("SELECT ativo FROM certificados_icp WHERE id = ?", (cur.lastrowid,))
    assert ativo.fetchone()[0] == 1
