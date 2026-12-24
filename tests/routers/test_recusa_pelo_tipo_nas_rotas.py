from urllib.parse import unquote

import pytest

from app.routers import whatsapp as rota_whatsapp
from app.services import documentos as svc_documentos
from app.services import identity_usuarios as svc_identity_usuarios
from app.services import mensageria as svc_mensageria
from app.services import pops as svc_pops
from app.services import prontuarios as svc_prontuarios
from app.services.recusas import AcaoNaoPermitidaError, RegistroNaoEncontradoError

# Item 1.128 do painel Achados de Uso: a rota escolhe o código da recusa pelo tipo (status_da_recusa),
# nunca pelo texto da mensagem; ValueError comum fica 422 (§4.8 de especificacao_crud_lista_gerenciavel.md).

_HTMX = {"HX-Request": "true"}
_JSON = {"Accept": "application/json"}


def _motivo(resp) -> str:
    return unquote(resp.headers.get("X-Toast-Error", ""))


def _recusar(erro):
    def _falso(*args, **kwargs):
        raise erro

    return _falso


def _recusar_async(erro):
    async def _falso(*args, **kwargs):
        raise erro

    return _falso


_PONTOS_DOCUMENTO = [
    (svc_documentos, "finalizar", "/documentos/1/finalizar"),
    (svc_documentos, "reabrir", "/documentos/1/reabrir"),
    (svc_documentos, "remover", "/documentos/1/remover"),
    (svc_documentos, "cancelar", "/documentos/1/cancelar"),
    (svc_prontuarios, "remover", "/prontuarios/1/remover"),
    (svc_prontuarios, "reabrir_prontuario", "/prontuarios/1/reabrir"),
    (svc_prontuarios, "assinar", "/prontuarios/1/assinar"),
    (svc_identity_usuarios, "enviar_convite_whatsapp", "/identity/usuarios/convites/1/enviar-whatsapp"),
    (svc_mensageria, "cancelar", "/mensageria/fila/1/cancelar"),
]


@pytest.mark.parametrize(("modulo", "funcao", "url"), _PONTOS_DOCUMENTO)
def test_recusa_tipada_sem_palavra_chave_da_o_codigo_do_tipo(client_autenticado, monkeypatch, modulo, funcao, url):
    monkeypatch.setattr(modulo, funcao, _recusar(RegistroNaoEncontradoError("Recusa de teste")))
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Recusa de teste")


@pytest.mark.parametrize(("modulo", "funcao", "url"), _PONTOS_DOCUMENTO)
def test_valueerror_comum_com_nao_encontrado_no_texto_fica_422(client_autenticado, monkeypatch, modulo, funcao, url):
    monkeypatch.setattr(modulo, funcao, _recusar(ValueError("Registro não encontrado")))
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "Registro não encontrado")


def test_ficha_nova_recusa_pelo_tipo_e_nao_pelo_texto(client_autenticado, monkeypatch):
    monkeypatch.setattr(svc_prontuarios, "criar", _recusar(RegistroNaoEncontradoError("Recusa de teste")))
    resp = client_autenticado.post("/prontuarios/novo/1", data={"conteudo": "<p>x</p>"}, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Recusa de teste")
    monkeypatch.setattr(svc_prontuarios, "criar", _recusar(ValueError("Agendamento não encontrado")))
    resp = client_autenticado.post("/prontuarios/novo/1", data={"conteudo": "<p>x</p>"}, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "Agendamento não encontrado")


def test_codigo_de_verificacao_recusa_pelo_tipo_e_nao_pelo_texto(client_autenticado, monkeypatch):
    url = "/identity/usuarios/1/enviar-codigo-verificacao"
    erro = RegistroNaoEncontradoError("Recusa de teste")
    monkeypatch.setattr(svc_identity_usuarios, "enviar_codigo_verificacao_admin", _recusar_async(erro))
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Recusa de teste")
    erro = ValueError("Usuário não encontrado.")
    monkeypatch.setattr(svc_identity_usuarios, "enviar_codigo_verificacao_admin", _recusar_async(erro))
    resp = client_autenticado.post(url, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (422, "Usuário não encontrado.")


def test_finalidade_do_modelo_recusa_pelo_tipo_e_nao_pelo_texto(client_autenticado, monkeypatch):
    url = "/mensageria/templates/1/finalidade"
    erro = RegistroNaoEncontradoError("Recusa de teste")
    monkeypatch.setattr(svc_mensageria, "atualizar_finalidade_template", _recusar(erro))
    resp = client_autenticado.post(url, data={"finalidade": ""}, headers=_JSON)
    assert (resp.status_code, resp.json()) == (404, {"erro": "Recusa de teste"})
    monkeypatch.setattr(svc_mensageria, "atualizar_finalidade_template", _recusar(ValueError("Modelo não encontrado")))
    resp = client_autenticado.post(url, data={"finalidade": ""}, headers=_JSON)
    assert (resp.status_code, resp.json()) == (422, {"erro": "Modelo não encontrado"})


def test_cancelar_mensagem_do_whatsapp_recusa_pelo_tipo_e_nao_pelo_texto(client_autenticado, monkeypatch):
    monkeypatch.setattr(rota_whatsapp.repo_msg, "buscar_mensagem_para_cancelar", lambda *a: {"status": "pendente"})
    monkeypatch.setattr(svc_mensageria, "cancelar", _recusar(RegistroNaoEncontradoError("Recusa de teste")))
    resp = client_autenticado.post("/whatsapp/fila/1/cancelar")
    assert resp.status_code == 404
    monkeypatch.setattr(svc_mensageria, "cancelar", _recusar(ValueError("Mensagem não encontrada")))
    resp = client_autenticado.post("/whatsapp/fila/1/cancelar")
    assert resp.status_code == 422


def _criar_modelo_doc(db) -> int:
    cur = db.execute(
        "INSERT INTO documento_modelos (criado_por, titulo, descricao, tipos_compativeis, conteudo, ativo) "
        "VALUES (1, 'Modelo recusa', '', 'laudo', '<p>Conteudo do modelo.</p>', 1)"
    )
    db.commit()
    return cur.lastrowid


def _criar_modelo_ficha(db) -> int:
    cur = db.execute(
        "INSERT INTO prontuario_modelos (titulo, descricao, conteudo, ativo) "
        "VALUES ('Modelo recusa', '', '<p>Conteudo do modelo.</p>', 1)"
    )
    db.commit()
    return cur.lastrowid


@pytest.mark.parametrize(
    ("modulo", "prefixo", "criar", "dados"),
    [
        (svc_documentos, "/documentos/modelos", _criar_modelo_doc, {"tipos_compativeis": "laudo"}),
        (svc_prontuarios, "/prontuarios/modelos", _criar_modelo_ficha, {}),
    ],
)
def test_editar_modelo_recusa_pelo_tipo_e_nao_pelo_texto(
    client_autenticado, db_conn_com_dados, monkeypatch, modulo, prefixo, criar, dados
):
    modelo_id = criar(db_conn_com_dados)
    form = {"titulo": "Novo título", "conteudo": "<p>Texto</p>", **dados}
    url = f"{prefixo}/{modelo_id}/editar"
    monkeypatch.setattr(modulo, "atualizar_modelo", _recusar(RegistroNaoEncontradoError("Recusa de teste")))
    resp = client_autenticado.post(url, data=form, headers=_HTMX)
    assert (resp.status_code, _motivo(resp)) == (404, "Recusa de teste")
    monkeypatch.setattr(modulo, "atualizar_modelo", _recusar(ValueError("Modelo não encontrado")))
    resp = client_autenticado.post(url, data=form, headers=_HTMX)
    assert resp.status_code == 422
    assert "Modelo não encontrado" in resp.text


def _criar_categoria_pop(db) -> int:
    return svc_pops.criar_categoria("Categoria recusa", None, db, usuario_id=1)


def _dados_pop(categoria_id: int, **extra) -> dict:
    return {
        "categoria_id": str(categoria_id),
        "codigo_pop": "POP-REC-001",
        "titulo": "Higienização de mãos",
        "orgao_regulador": "ANVISA",
        "conteudo": "<p>Conteúdo do procedimento</p>",
        "versao": "1.0",
        "fonte_cabecalho": "auto",
        **extra,
    }


def test_pops_recusa_pelo_tipo_e_nao_pelo_texto(client_autenticado, db_conn_com_dados, monkeypatch):
    categoria_id = _criar_categoria_pop(db_conn_com_dados)
    resp = client_autenticado.post("/pops/", data=_dados_pop(categoria_id), follow_redirects=False)
    assert resp.status_code == 303
    pop_id = int(resp.headers["location"].split("pop-row-")[1])
    pontos = [
        ("criar_modelo", "/pops/", _dados_pop(categoria_id, codigo_pop="POP-REC-002")),
        ("atualizar_modelo", f"/pops/{pop_id}", _dados_pop(categoria_id)),
        ("criar_categoria", "/pops/categorias/", {"nome": "Outra categoria"}),
        ("atualizar_categoria", f"/pops/categorias/{categoria_id}", {"nome": "Categoria nova"}),
    ]
    for funcao, url, form in pontos:
        monkeypatch.setattr(svc_pops, funcao, _recusar(AcaoNaoPermitidaError("Recusa de teste")))
        resp = client_autenticado.post(url, data=form, follow_redirects=False)
        assert (funcao, resp.status_code) == (funcao, 409)
        monkeypatch.setattr(svc_pops, funcao, _recusar(ValueError("Categoria 'X' já existe.")))
        resp = client_autenticado.post(url, data=form, follow_redirects=False)
        assert (funcao, resp.status_code) == (funcao, 422)
