import pytest

from app.repositories import mensageria as repo_msg
from app.services import identity as svc_identity
from app.services import pessoas as svc
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services.implantacao import optin_importacao
from app.whatsapp import optin_manager
from tests.conftest import criar_usuario_com_papel, senha_hash_teste

_A = "+5511900001111"
_B = "+5511988887777"
_DADOS = {"nome_completo": "Ana Beatriz", "data_nascimento": "1990-05-10", "sexo": "F"}


@pytest.fixture
def ana(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, email, telefone) VALUES ('Ana', 'a@t.com', ?)", (_A,))
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'a@t.com', ?)", (senha_hash_teste(),)
    )
    db_conn.commit()
    return db_conn


def _optin(conn, numero, optin, origem, quando, pessoa_id=1):
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem, data_consentimento, data_revogacao) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (pessoa_id, numero, optin, origem, "2026-01-01 10:00:00" if optin == 0 else quando, None if optin else quando),
    )
    conn.commit()


async def _recebe(conn, numero, pessoa_id=1):
    return await optin_manager.verificar_optin(pessoa_id, numero, conn)


# Item 25.22: fora do perfil, nem a própria Ana troca o telefone; quem troca é o administrador.
def _pela_pessoa(conn, telefone=_B):
    admin_id = criar_usuario_com_papel(conn, "administrador", "adm@t.com")
    svc.atualizar_pessoa_standalone(1, {**_DADOS, "telefone": telefone}, conn, admin_id)


def _pelo_perfil(conn):
    svc_identity.atualizar_perfil(
        1, {"nome_completo": "Ana", "email": "a@t.com", "telefone": _B}, conn, senha_atual="senha123"
    )


@pytest.mark.parametrize("trocar", [_pela_pessoa, _pelo_perfil], ids=["pessoa", "perfil"])
async def test_quem_revogou_nao_volta_a_receber_ao_trocar_de_telefone(ana, trocar):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    trocar(ana)
    assert await _recebe(ana, _B) is False


async def test_revogar_um_numero_vale_para_os_outros_da_pessoa(ana):
    _optin(ana, _A, 1, "sistema", "2026-01-01 10:00:00")
    _optin(ana, _B, 1, "manual", "2026-01-02 10:00:00")
    await optin_manager.revogar_optin(1, _A, "pedido", ana)
    assert await _recebe(ana, _B) is False
    assert ana.execute("SELECT COUNT(*) FROM wapp_optin WHERE optin = 1").fetchone()[0] == 0


async def test_consentimento_automatico_depois_da_revogacao_nao_vale(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    _optin(ana, _B, 1, "sistema", "2026-03-01 10:00:00")
    assert await _recebe(ana, _B) is False
    status = repo_msg.buscar_optin_status(1, _B, ana)
    assert (status["optin"], status["data_revogacao"]) == (0, "2026-02-01 10:00:00")


async def test_consentimento_dado_de_proposito_depois_da_revogacao_vale(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    await optin_manager.conceder_optin(1, _B, "manual", None, ana)
    assert await _recebe(ana, _B) is True
    _pela_pessoa(ana, "+5511977776666")
    assert await _recebe(ana, "+5511977776666") is True


async def test_consentimento_no_mesmo_segundo_da_revogacao_vale(ana):
    _optin(ana, _B, 0, "sistema", "2026-02-01 10:00:00")
    _optin(ana, _A, 1, "manual", "2026-02-01 10:00:00")
    assert await _recebe(ana, _A) is True


async def test_numero_revogado_so_volta_com_consentimento_nele(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    await optin_manager.conceder_optin(1, _B, "manual", None, ana)
    assert (await _recebe(ana, _B), await _recebe(ana, _A)) == (True, False)
    await optin_manager.conceder_optin(1, _A, "manual", None, ana)
    assert await _recebe(ana, _A) is True


async def test_revogar_sem_consentimento_anterior_fica_gravado(ana):
    await optin_manager.revogar_optin(1, _A, "pedido", ana)
    linha = ana.execute("SELECT numero_telefone, optin, motivo_revogacao FROM wapp_optin").fetchone()
    assert linha is not None
    assert tuple(linha) == (_A, 0, "pedido")
    _pela_pessoa(ana)
    assert await _recebe(ana, _B) is False


async def test_registro_automatico_nao_desfaz_a_revogacao_do_mesmo_numero(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    optin_manager.registrar_optin_sync(1, _A, "sistema", None, ana)
    assert await _recebe(ana, _A) is False


async def test_importacao_nao_reativa_quem_revogou_em_outro_numero(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    ocorrencias = []
    assert optin_importacao.registrar("pacientes", 1, _B, 2, ana, ocorrencias) is False
    assert "por esta pessoa" in ocorrencias[0].mensagem
    assert await _recebe(ana, _B) is False


async def test_a_revogacao_do_cadastro_que_sai_vale_depois_da_mesclagem(ana):
    _optin(ana, _A, 1, "sistema", "2026-03-01 10:00:00")
    outra = ana.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana B', ?)", (_B,)).lastrowid
    _optin(ana, _B, 0, "manual", "2026-02-01 10:00:00", pessoa_id=outra)
    svc_mesclagem.mesclar_pessoas(1, outra, {}, 1, ana)
    assert await _recebe(ana, _A) is False


async def test_a_revogacao_de_uma_pessoa_nao_vale_para_outra_com_o_mesmo_numero(ana):
    _optin(ana, _A, 0, "manual", "2026-02-01 10:00:00")
    filho = ana.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Filho', ?)", (_A,)).lastrowid
    _optin(ana, _A, 1, "sistema", "2026-01-01 10:00:00", pessoa_id=filho)
    assert await _recebe(ana, _A, pessoa_id=filho) is True
