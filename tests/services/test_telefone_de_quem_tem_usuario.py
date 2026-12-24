import pytest

from app.services import pessoas as svc
from app.services.recusas import AcessoNegadoError
from tests.conftest import criar_usuario_com_papel

_ANTIGO = "+5511911111111"
_NOVO = "+5511922222222"


def _pessoa(conn, usuario_id):
    return conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[0]


def _telefone(conn, pessoa_id):
    return conn.execute("SELECT telefone FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()[0]


@pytest.fixture
def equipe(db_conn):
    papeis = ("administrador", "colaborador", "profissional")
    ids = {papel: criar_usuario_com_papel(db_conn, papel, f"{papel}@t.com") for papel in papeis}
    ids["alvo"] = criar_usuario_com_papel(db_conn, "profissional", "alvo@t.com")
    db_conn.execute("UPDATE pessoas SET telefone = ?", (_ANTIGO,))
    db_conn.commit()
    return ids


def _pela_pessoa(conn, pessoa_id, telefone, ator):
    dados = {"nome_completo": "Nome Novo", "sexo": "F", "data_nascimento": "1980-01-01", "telefone": telefone}
    svc.atualizar_pessoa_standalone(pessoa_id, dados, conn, usuario_id=ator)


def _pelo_paciente(conn, pessoa_id, telefone, ator):
    paciente = conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,)).lastrowid
    conn.commit()
    svc.atualizar_dados_paciente(paciente, {"nome_completo": "Nome Novo", "telefone": telefone}, None, conn, ator)


def _pela_conversa(conn, pessoa_id, telefone, ator):
    svc.vincular_contato_whatsapp(pessoa_id, telefone, conn, usuario_id=ator, substituir=True)


_CAMINHOS = {"pessoa": _pela_pessoa, "paciente": _pelo_paciente, "conversa": _pela_conversa}
_todos_os_caminhos = pytest.mark.parametrize("trocar", _CAMINHOS.values(), ids=_CAMINHOS.keys())


@_todos_os_caminhos
@pytest.mark.parametrize("ator", ["colaborador", "profissional"])
@pytest.mark.parametrize("alvo", ["administrador", "alvo"])
def test_quem_nao_e_o_dono_nem_administrador_nao_troca(db_conn, equipe, trocar, ator, alvo):
    pessoa = _pessoa(db_conn, equipe[alvo])
    with pytest.raises(AcessoNegadoError, match="tem acesso ao sistema"):
        trocar(db_conn, pessoa, _NOVO, equipe[ator])
    assert _telefone(db_conn, pessoa) == _ANTIGO
    assert db_conn.execute("SELECT COUNT(*) FROM wapp_optin").fetchone()[0] == 0


@_todos_os_caminhos
def test_administrador_troca_o_telefone_de_outro_usuario(db_conn, equipe, trocar):
    pessoa = _pessoa(db_conn, equipe["alvo"])
    trocar(db_conn, pessoa, _NOVO, equipe["administrador"])
    assert _telefone(db_conn, pessoa) == _NOVO


# Item 25.22: o próprio usuário troca o telefone só no perfil, que pede a senha atual (item 25.21).
@_todos_os_caminhos
@pytest.mark.parametrize("papel", ["administrador", "colaborador"])
def test_o_proprio_usuario_nao_troca_o_telefone_fora_do_perfil(db_conn, equipe, trocar, papel):
    pessoa = _pessoa(db_conn, equipe[papel])
    with pytest.raises(AcessoNegadoError, match="no seu perfil"):
        trocar(db_conn, pessoa, _NOVO, equipe[papel])
    assert _telefone(db_conn, pessoa) == _ANTIGO


def test_usuario_inativo_ou_sem_telefone_tambem_e_protegido(db_conn, equipe):
    pessoa = _pessoa(db_conn, equipe["alvo"])
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (equipe["alvo"],))
    db_conn.execute("UPDATE pessoas SET telefone = NULL WHERE id = ?", (pessoa,))
    db_conn.commit()
    with pytest.raises(AcessoNegadoError):
        _pela_pessoa(db_conn, pessoa, _NOVO, equipe["colaborador"])
    assert _telefone(db_conn, pessoa) is None


def test_colaborador_segue_editando_o_resto_e_quem_nao_tem_usuario(db_conn, equipe):
    pessoa = _pessoa(db_conn, equipe["alvo"])
    _pela_pessoa(db_conn, pessoa, "(11) 91111-1111", equipe["colaborador"])
    assert db_conn.execute("SELECT nome_completo FROM pessoas WHERE id = ?", (pessoa,)).fetchone()[0] == "NOME NOVO"

    sem_usuario = db_conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES ('P', ?)", (_ANTIGO,)).lastrowid
    db_conn.commit()
    _pela_pessoa(db_conn, sem_usuario, _NOVO, equipe["colaborador"])
    assert _telefone(db_conn, sem_usuario) == _NOVO


def test_a_tela_de_pessoas_devolve_o_motivo_com_o_que_foi_digitado(client, db_conn, equipe):
    from app.dependencies import criar_cookie_sessao

    pessoa = _pessoa(db_conn, equipe["administrador"])
    client.cookies.set("qion_session", criar_cookie_sessao(equipe["colaborador"]))
    dados = {"nome_completo": "Nome Digitado", "sexo": "F", "data_nascimento": "1980-01-01", "telefone": "11922222222"}
    resp = client.post(f"/pessoas/{pessoa}/editar", data=dados, follow_redirects=False)
    assert resp.status_code == 422
    assert "tem acesso ao sistema" in resp.text
    assert "Nome Digitado" in resp.text
    assert _telefone(db_conn, pessoa) == _ANTIGO


def test_a_tela_de_pessoas_manda_o_proprio_usuario_para_o_perfil(client, db_conn, equipe):
    from app.dependencies import criar_cookie_sessao

    pessoa = _pessoa(db_conn, equipe["colaborador"])
    client.cookies.set("qion_session", criar_cookie_sessao(equipe["colaborador"]))
    dados = {"nome_completo": "Nome Digitado", "sexo": "F", "data_nascimento": "1980-01-01", "telefone": "11922222222"}
    resp = client.post(f"/pessoas/{pessoa}/editar", data=dados, follow_redirects=False)
    assert resp.status_code == 422
    assert "no seu perfil" in resp.text
    assert _telefone(db_conn, pessoa) == _ANTIGO
