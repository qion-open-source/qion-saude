import pytest

from app.services import documentos as svc_documentos
from app.services import identity_usuarios as svc_identity_usuarios
from app.services import mensageria as svc_mensageria
from app.services import pops as svc_pops
from app.services import prontuarios as svc_prontuarios
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from tests.conftest import criar_usuario_com_papel

# Item 1.128 do painel Achados de Uso: o serviço diz o tipo da recusa; a rota não lê mais o texto da mensagem.


def _recusa(chamada) -> ValueError:
    with pytest.raises(ValueError) as exc:
        chamada()
    return exc.value


@pytest.mark.parametrize(
    "chamada",
    [
        lambda c: svc_documentos.finalizar(999999, 1, c),
        lambda c: svc_documentos.reabrir(999999, 1, c, "administrador"),
        lambda c: svc_documentos.remover(999999, 1, c, "administrador"),
        lambda c: svc_documentos.cancelar(999999, 1, c, "administrador"),
        lambda c: svc_documentos.atualizar_modelo(999999, "Título", "Desc", "laudo", "<p>x</p>", c),
        lambda c: svc_prontuarios.criar(999999, 1, "<p>x</p>", c),
        lambda c: svc_prontuarios.remover(999999, 1, c),
        lambda c: svc_prontuarios.assinar(999999, 1, c),
        lambda c: svc_prontuarios.reabrir_prontuario(999999, 1, c),
        lambda c: svc_prontuarios.atualizar_modelo(999999, "Título", "Desc", "<p>x</p>", c),
        lambda c: svc_pops.atualizar_categoria(999999, "Categoria", None, c),
        lambda c: svc_identity_usuarios.enviar_convite_whatsapp(999999, 1, c),
        lambda c: svc_mensageria.cancelar(999999, c),
        lambda c: svc_mensageria.atualizar_finalidade_template(999999, None, c),
    ],
)
def test_registro_que_nao_existe_e_recusa_do_tipo_nao_encontrado(db_conn_com_dados, chamada):
    assert isinstance(_recusa(lambda: chamada(db_conn_com_dados)), RegistroNaoEncontradoError)


async def test_codigo_de_verificacao_para_usuario_que_nao_existe_e_nao_encontrado(db_conn_com_dados):
    with pytest.raises(ValueError) as exc:
        await svc_identity_usuarios.enviar_codigo_verificacao_admin(999999, 1, db_conn_com_dados)
    assert isinstance(exc.value, RegistroNaoEncontradoError)


def _criar_documento(conn) -> int:
    return svc_documentos.criar_documento("Laudo", "<p>Texto</p>", 2, "laudo", 1, conn)


def test_documento_de_outro_profissional_e_acesso_negado(db_conn_com_dados):
    doc_id = _criar_documento(db_conn_com_dados)
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro@teste.com")
    assert isinstance(_recusa(lambda: svc_documentos.finalizar(doc_id, outro_id, db_conn_com_dados)), AcessoNegadoError)


@pytest.mark.parametrize(
    "chamada",
    [
        lambda c, d: svc_documentos.cancelar(d, 1, c, "administrador"),
        lambda c, d: svc_documentos.reabrir(d, 1, c, "administrador"),
    ],
)
def test_documento_em_rascunho_recusa_de_estado_e_acao_nao_permitida(db_conn_com_dados, chamada):
    doc_id = _criar_documento(db_conn_com_dados)
    assert isinstance(_recusa(lambda: chamada(db_conn_com_dados, doc_id)), AcaoNaoPermitidaError)


def test_documento_finalizado_nao_pode_ser_removido_nem_finalizado_de_novo(db_conn_com_dados):
    doc_id = _criar_documento(db_conn_com_dados)
    svc_documentos.finalizar(doc_id, 1, db_conn_com_dados)
    erro_remover = _recusa(lambda: svc_documentos.remover(doc_id, 1, db_conn_com_dados, "administrador"))
    erro_finalizar = _recusa(lambda: svc_documentos.finalizar(doc_id, 1, db_conn_com_dados))
    assert isinstance(erro_remover, AcaoNaoPermitidaError)
    assert isinstance(erro_finalizar, AcaoNaoPermitidaError)


def test_categoria_de_pop_repetida_e_acao_nao_permitida(db_conn_com_dados):
    svc_pops.criar_categoria("Categoria repetida", None, db_conn_com_dados)
    erro = _recusa(lambda: svc_pops.criar_categoria("Categoria repetida", None, db_conn_com_dados))
    assert isinstance(erro, AcaoNaoPermitidaError)


def test_regra_de_formulario_continua_valueerror_comum(db_conn_com_dados):
    erro = _recusa(lambda: svc_pops.criar_categoria("", None, db_conn_com_dados))
    assert type(erro) is ValueError
