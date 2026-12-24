import pytest

from app.services import identity as svc_identity
from app.services import pessoas as svc
from app.services import pessoas_mesclagem as svc_mesclagem
from tests.conftest import senha_hash_teste

_ANTIGO = "+5511900001111"
_NOVO = "+5511988887777"
_DADOS = {"nome_completo": "Ana Beatriz", "data_nascimento": "1990-05-10", "sexo": "F"}


@pytest.fixture
def cadastro(db_conn):
    """Pessoa 1 = administrador que faz a troca; pessoa 2 = paciente com usuário próprio, para o perfil também valer."""
    for nome, email, papel, telefone in (
        ("Admin", "a@t.com", "administrador", None),
        ("Ana Beatriz", "b@t.com", "profissional", _ANTIGO),
    ):
        pessoa_id = db_conn.execute(
            "INSERT INTO pessoas (nome_completo, email, telefone) VALUES (?, ?, ?)", (nome, email, telefone)
        ).lastrowid
        db_conn.execute(
            "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, ?, ?)",
            (pessoa_id, email, senha_hash_teste(), papel),
        )
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()
    return db_conn


def _mensagem(conn, numero=_ANTIGO, status="pendente", finalidade="lembrete_consulta", pessoa_id=2):
    cur = conn.execute(
        "INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, finalidade, "
        "agendado_para) VALUES (1, ?, '', 'template', ?, ?, ?, '2099-01-01T09:00:00')",
        (pessoa_id, numero, status, finalidade),
    )
    conn.commit()
    return cur.lastrowid


def _ler(conn, msg_id):
    return conn.execute("SELECT * FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()


def _pela_pessoa(conn, telefone):
    svc.atualizar_pessoa_standalone(2, {**_DADOS, "telefone": telefone}, conn, 1)


def _pelo_paciente(conn, telefone):
    svc.atualizar_dados_paciente(1, {**_DADOS, "telefone": telefone}, None, conn, 1)


def _pelo_perfil(conn, telefone):
    dados = {"nome_completo": "Ana Beatriz", "email": "b@t.com", "telefone": telefone}
    svc_identity.atualizar_perfil(2, dados, conn, senha_atual="senha123")


def _pela_conversa(conn, telefone):
    assert svc.vincular_contato_whatsapp(2, telefone, conn, 1, substituir=True)


def _pela_mesclagem(conn, telefone):
    outra = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana B', ?)", (telefone,)).lastrowid
    conn.commit()
    svc_mesclagem.mesclar_pessoas(2, outra, {"telefone": "absorvida"}, 1, conn)


@pytest.mark.parametrize(
    "trocar",
    [_pela_pessoa, _pelo_paciente, _pelo_perfil, _pela_conversa, _pela_mesclagem],
    ids=["pessoa", "paciente", "perfil", "conversa", "mesclagem"],
)
def test_a_mensagem_pendente_passa_para_o_telefone_novo(cadastro, trocar):
    msg_id = _mensagem(cadastro)
    trocar(cadastro, _NOVO)
    assert (_ler(cadastro, msg_id)["numero_destino"], _ler(cadastro, msg_id)["status"]) == (_NOVO, "pendente")
    registro = cadastro.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'mensagem_fila' AND entidade_id = ? AND acao = 'UPDATE'",
        (msg_id,),
    ).fetchone()
    assert registro[0] == 1


def test_mesclagem_leva_a_pendente_do_cadastro_que_sai(cadastro):
    outra = cadastro.execute(
        "INSERT INTO pessoas (nome_completo, telefone) VALUES ('Ana B', ?)", ("+5511977776666",)
    ).lastrowid
    msg_id = _mensagem(cadastro, numero="+5511977776666", pessoa_id=outra)
    svc_mesclagem.mesclar_pessoas(2, outra, {}, 1, cadastro)
    assert (_ler(cadastro, msg_id)["pessoa_id"], _ler(cadastro, msg_id)["numero_destino"]) == (2, _ANTIGO)


def test_o_numero_antigo_sem_o_nono_digito_tambem_muda(cadastro):
    msg_id = _mensagem(cadastro, numero="(11) 90000-1111")
    _pela_pessoa(cadastro, _NOVO)
    assert _ler(cadastro, msg_id)["numero_destino"] == _NOVO


def test_telefone_apagado_cancela_a_pendente_com_o_motivo(cadastro):
    msg_id = _mensagem(cadastro)
    _pela_pessoa(cadastro, "")
    msg = _ler(cadastro, msg_id)
    assert (msg["status"], msg["erro_mensagem"]) == ("cancelado", "Cancelada: o telefone do cadastro foi apagado.")
    assert msg["cancelado_em"]


@pytest.mark.parametrize(
    "campos",
    [
        {"numero": "+5511955554444"},
        {"status": "enviado"},
        {"finalidade": "mensagem_resposta"},
        {"pessoa_id": 1},
    ],
    ids=["outro_numero", "ja_enviada", "resposta_da_conversa", "outra_pessoa"],
)
def test_o_que_nao_e_do_telefone_trocado_fica_como_esta(cadastro, campos):
    msg_id = _mensagem(cadastro, **campos)
    antes = dict(_ler(cadastro, msg_id))
    _pela_pessoa(cadastro, _NOVO)
    assert dict(_ler(cadastro, msg_id)) == antes


def test_editar_sem_trocar_o_telefone_nao_mexe_na_fila(cadastro):
    msg_id = _mensagem(cadastro, numero="(11) 90000-1111")
    _pela_pessoa(cadastro, "11900001111")
    assert _ler(cadastro, msg_id)["numero_destino"] == "(11) 90000-1111"
