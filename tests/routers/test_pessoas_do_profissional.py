# Item 25.6 (F3b-03): o profissional só vê CPF e telefone, e só mexe no consentimento, de quem ele atende — paciente
# com agendamento dele ou responsável ativo de um paciente dele. Administrador e colaborador seguem vendo todos.
import pytest

from app.repositories import pessoas as repo_pessoas
from tests.conftest import criar_usuario_com_papel

_CPF_ALVO = "52998224725"
_TEL_ALVO = "+5511988887777"
_CPF_PACIENTE = "39053344705"
_CPF_MAE = "11144477735"


@pytest.fixture
def cenario(db_conn_com_dados):
    db = db_conn_com_dados
    db.execute("UPDATE pessoas SET cpf = ?, telefone = '+5511999990000' WHERE id = 2", (_CPF_PACIENTE,))
    prof_id = criar_usuario_com_papel(db, "profissional", "prof2@teste.com")
    db.execute(
        "INSERT INTO pessoas (id, nome_completo, cpf, telefone) VALUES (4, 'ALVO SEM VINCULO', ?, ?)",
        (_CPF_ALVO, _TEL_ALVO),
    )
    db.execute(
        "INSERT INTO pessoas (id, nome_completo, cpf, telefone) VALUES (5, 'MAE DO PACIENTE', ?, '+5511977776666')",
        (_CPF_MAE,),
    )
    db.execute(
        "INSERT INTO paciente_responsaveis (paciente_id, pessoa_id, grau_proximidade, principal) "
        "VALUES (1, 5, 'mae', 1)"
    )
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, 1, '2026-01-01 10:00:00', '2026-01-01 11:00:00')",
        (prof_id,),
    )
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (4, ?, 1, 'manual')", (_TEL_ALVO,)
    )
    db.commit()
    return {"db": db, "prof_id": prof_id}


@pytest.fixture
def client_prof(client_autenticado, cenario):
    from app.dependencies import criar_cookie_sessao

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(cenario["prof_id"]))
    return client_autenticado


def _optin_do_alvo(db):
    return db.execute(
        "SELECT optin FROM wapp_optin WHERE pessoa_id = 4 AND numero_telefone = ?", (_TEL_ALVO,)
    ).fetchall()


def test_pessoa_atendida_conta_paciente_e_responsavel_ativo(cenario):
    db, prof_id = cenario["db"], cenario["prof_id"]
    assert repo_pessoas.pessoa_atendida_por_usuario(2, prof_id, db)
    assert repo_pessoas.pessoa_atendida_por_usuario(5, prof_id, db)
    assert not repo_pessoas.pessoa_atendida_por_usuario(4, prof_id, db)
    db.execute("UPDATE paciente_responsaveis SET ativo = 0 WHERE pessoa_id = 5")
    db.commit()
    assert not repo_pessoas.pessoa_atendida_por_usuario(5, prof_id, db)


def test_widget_de_consentimento_de_quem_o_profissional_nao_atende_e_403(client_prof):
    resp = client_prof.get("/pessoas/4/optin-widget")
    assert resp.status_code == 403
    assert "não é paciente seu" in resp.text
    assert _TEL_ALVO not in resp.text
    assert "ALVO SEM VINCULO" not in resp.text


@pytest.mark.parametrize("pessoa_id", [2, 5], ids=["paciente", "responsavel"])
def test_widget_de_consentimento_de_quem_o_profissional_atende_abre(client_prof, pessoa_id):
    assert client_prof.get(f"/pessoas/{pessoa_id}/optin-widget").status_code == 200


def test_conceder_consentimento_de_quem_o_profissional_nao_atende_e_403(client_prof, cenario):
    db = cenario["db"]
    db.execute("DELETE FROM wapp_optin WHERE pessoa_id = 4")
    db.commit()
    resp = client_prof.post("/pessoas/4/optin", data={"numero": _TEL_ALVO, "nome": "x"})
    assert resp.status_code == 403
    assert _optin_do_alvo(db) == []


def test_revogar_consentimento_de_quem_o_profissional_nao_atende_e_403(client_prof, cenario):
    resp = client_prof.post("/pessoas/4/optout", data={"numero": _TEL_ALVO, "nome": "x"})
    assert resp.status_code == 403
    assert [r["optin"] for r in _optin_do_alvo(cenario["db"])] == [1]


def test_administrador_segue_abrindo_o_consentimento_de_qualquer_pessoa(client_autenticado, cenario):
    assert client_autenticado.get("/pessoas/4/optin-widget").status_code == 200


def test_consentimento_de_pessoa_que_nao_existe_segue_404_para_o_profissional(client_prof):
    assert client_prof.get("/pessoas/999/optin-widget").status_code == 404


def test_busca_do_profissional_por_nome_traz_sem_cpf_e_telefone_quem_ele_nao_atende(client_prof):
    resp = client_prof.post("/pessoas/buscar-pessoa", data={"q": "alvo"})
    assert resp.status_code == 200
    assert 'data-nome="ALVO SEM VINCULO"' in resp.text
    assert 'data-cpf=""' in resp.text
    assert 'data-telefone=""' in resp.text
    assert "529" not in resp.text
    assert "98888" not in resp.text


def test_busca_do_profissional_pelo_cpf_de_quem_ele_nao_atende_vem_vazia(client_prof):
    resp = client_prof.post("/pessoas/buscar-pessoa", data={"q": _CPF_ALVO[:6]})
    assert resp.status_code == 200
    assert "ALVO SEM VINCULO" not in resp.text


@pytest.mark.parametrize(
    ("q", "nome", "cpf"),
    [
        ("paciente teste", "Paciente Teste", _CPF_PACIENTE),
        (_CPF_PACIENTE[:6], "Paciente Teste", _CPF_PACIENTE),
        ("mae do", "MAE DO PACIENTE", _CPF_MAE),
    ],
    ids=["paciente-por-nome", "paciente-por-cpf", "responsavel-por-nome"],
)
def test_busca_do_profissional_traz_o_cpf_de_quem_ele_atende(client_prof, q, nome, cpf):
    resp = client_prof.post("/pessoas/buscar-pessoa", data={"q": q})
    assert f'data-nome="{nome}"' in resp.text
    assert f'data-cpf="{cpf}"' in resp.text


def test_busca_do_administrador_segue_achando_pelo_cpf(client_autenticado, cenario):
    resp = client_autenticado.post("/pessoas/buscar-pessoa", data={"q": _CPF_ALVO[:6]})
    assert 'data-nome="ALVO SEM VINCULO"' in resp.text
    assert f'data-cpf="{_CPF_ALVO}"' in resp.text
    assert f'data-telefone="{_TEL_ALVO}"' in resp.text


def test_novo_paciente_do_profissional_ignora_a_pessoa_da_url(client_prof):
    resp = client_prof.get("/pacientes/novo?pessoa_id=4")
    assert resp.status_code == 200
    assert "ALVO SEM VINCULO" not in resp.text
    assert _CPF_ALVO not in resp.text


def test_novo_paciente_do_administrador_segue_com_a_pessoa_da_url(client_autenticado, cenario):
    resp = client_autenticado.get("/pacientes/novo?pessoa_id=4")
    assert "ALVO SEM VINCULO" in resp.text


# Item 25.21: no aviso de cadastro duplicado e no cadastro rápido, quem o profissional não atende aparece só pelo
# motivo, sem nome, nascimento nem botão para usar o cadastro.
_NOVA_PESSOA = {
    "nome_completo": "Outro Nome",
    "cpf": _CPF_ALVO,
    "telefone": "11955554444",
    "data_nascimento": "1990-01-01",
    "sexo": "F",
}


def test_aviso_de_duplicidade_do_profissional_nao_mostra_quem_ele_nao_atende(client_prof):
    resp = client_prof.post("/pessoas/possiveis-duplicadas", data={"cpf": _CPF_ALVO})
    assert resp.status_code == 200
    assert "Este CPF já está cadastrado" in resp.text
    assert "Cadastro de pessoa que você não atende" in resp.text
    assert "ALVO SEM VINCULO" not in resp.text


def test_aviso_de_duplicidade_de_paciente_nao_oferece_o_cadastro_que_o_profissional_nao_atende(client_prof):
    resp = client_prof.post("/pessoas/possiveis-duplicadas?contexto=paciente", data={"cpf": _CPF_ALVO})
    assert "Usar este cadastro" not in resp.text


def test_aviso_de_duplicidade_do_profissional_mostra_quem_ele_atende(client_prof):
    assert "MAE DO PACIENTE" in client_prof.post("/pessoas/possiveis-duplicadas", data={"cpf": _CPF_MAE}).text


def test_aviso_de_duplicidade_do_administrador_segue_mostrando_todos(client_autenticado, cenario):
    resp = client_autenticado.post("/pessoas/possiveis-duplicadas", data={"cpf": _CPF_ALVO})
    assert "ALVO SEM VINCULO" in resp.text


@pytest.mark.parametrize("rota", ["/pessoas/novo-inline", "/pacientes/novo-inline"], ids=["pessoa", "paciente"])
def test_cadastro_rapido_do_profissional_nao_traz_quem_ele_nao_atende(client_prof, rota):
    resp = client_prof.post(rota, data=_NOVA_PESSOA)
    assert resp.status_code == 409
    achadas = resp.json()["possiveis_duplicadas"]
    assert [(a["id"], a["nome_completo"], a["data_nascimento"], a["paciente_id"]) for a in achadas] == [
        (None, "Cadastro de pessoa que você não atende", None, None)
    ]
    assert achadas[0]["motivos"] == ["cpf"]
    assert "ALVO" not in resp.text


def test_novo_paciente_do_profissional_com_o_cpf_de_quem_ele_nao_atende_nao_mostra_o_nome(client_prof):
    resp = client_prof.post("/pacientes/novo", data=_NOVA_PESSOA)
    assert resp.status_code == 422
    assert "Este CPF já está cadastrado" in resp.text
    assert "ALVO SEM VINCULO" not in resp.text


def test_cadastro_rapido_do_administrador_segue_trazendo_o_nome(client_autenticado, cenario):
    resp = client_autenticado.post("/pessoas/novo-inline", data=_NOVA_PESSOA)
    assert resp.status_code == 409
    assert [a["nome_completo"] for a in resp.json()["possiveis_duplicadas"]] == ["ALVO SEM VINCULO"]
