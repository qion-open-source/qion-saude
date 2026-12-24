from pathlib import Path

import pytest

_CPF = "52998224725"
_ROTA = "/pessoas/possiveis-duplicadas"
_CONFIRMAR = "É outra pessoa — cadastrar mesmo assim"
_TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"
_GET_DO_AVISO = 'hx-get="/pessoas/possiveis-duplicadas'


@pytest.fixture
def conn(db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone, data_nascimento) "
        "VALUES ('MARIA SOUZA', ?, 'maria@teste.com', '+5511999998888', '1985-03-15')",
        (_CPF,),
    )
    db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('CARLOS DIAS')")
    db_conn_com_dados.commit()
    return db_conn_com_dados


def _novo(**extra) -> dict:
    return {
        "nome_completo": "Maria Souza",
        "data_nascimento": "1985-03-15",
        "sexo": "F",
        "telefone": "(11) 98888-7777",
        **extra,
    }


def _total(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]


def test_rota_aviso_lista_candidata_com_motivo(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"nome_completo": "Maria Souza", "data_nascimento": "1985-03-15"})

    assert resp.status_code == 200
    assert "Possível cadastro duplicado" in resp.text
    assert "MARIA SOUZA" in resp.text
    assert "15/03/1985" in resp.text
    assert "mesmo nome e data de nascimento" in resp.text


def test_rota_aviso_sem_candidata_vazio(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"nome_completo": "Ninguem Aqui"})

    assert resp.status_code == 200
    assert resp.text.strip() == ""


def test_rota_aviso_nao_mostra_cpf_email_telefone_da_outra_pessoa(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"nome_completo": "Maria Souza", "data_nascimento": "1985-03-15"})

    assert "MARIA SOUZA" in resp.text
    for dado in (_CPF, "529.982.247-25", "maria@teste.com", "99999-8888", "+5511999998888"):
        assert dado not in resp.text


def test_rota_aviso_paciente_oferece_usar_cadastro(client_autenticado, conn):
    resp = client_autenticado.post(f"{_ROTA}?contexto=paciente", data={"cpf": _CPF})

    assert "Usar este cadastro" in resp.text
    assert 'data-cpf=""' in resp.text
    assert 'data-acao="selecionarResponsavel" data-acao-com-elemento' in resp.text


def test_rota_aviso_contato_aceita_nome_e_numero(client_autenticado, conn):
    campos = {"nome": "Carlos Dias", "numero": "+5511977776666"}
    resp = client_autenticado.post(f"{_ROTA}?contexto=contato", data=campos)

    assert resp.status_code == 200
    assert "CARLOS DIAS" in resp.text
    assert "Usar este cadastro" not in resp.text


def test_rota_aviso_convite_acha_pelo_telefone(client_autenticado, conn):
    resp = client_autenticado.post(f"{_ROTA}?contexto=convite", data={"telefone": "(11) 99999-8888"})

    assert resp.status_code == 200
    assert "MARIA SOUZA" in resp.text
    assert "mesmo telefone" in resp.text
    assert "Usar este cadastro" in resp.text
    assert "99999-8888" not in resp.text


def test_rota_aviso_mesmo_cpf_sem_botao_de_confirmacao(client_autenticado, conn):
    resp = client_autenticado.post(_ROTA, data={"cpf": "529.982.247-25"})

    assert "Este CPF já está cadastrado" in resp.text
    assert "confirmar_nova" not in resp.text


def test_rota_aviso_nao_aceita_get(client_autenticado, conn):
    resp = client_autenticado.get(_ROTA, params={"cpf": _CPF})

    assert resp.status_code in (405, 422)
    assert "Possível cadastro duplicado" not in resp.text


def test_novo_pessoa_com_candidata_forte_volta_422_sem_gravar(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post("/pessoas/novo", data=_novo(cidade="Cidade Digitada"), follow_redirects=False)

    assert resp.status_code == 422
    assert "Possível cadastro duplicado" in resp.text
    assert 'name="confirmar_nova" value="1"' in resp.text
    assert _CONFIRMAR in resp.text
    assert "Cidade Digitada" in resp.text
    assert resp.text.index(">Salvar</button>") < resp.text.index('name="confirmar_nova"')
    assert _total(conn) == antes


def test_novo_pessoa_com_confirmar_nova_grava(client_autenticado, conn):
    sem_confirmar = client_autenticado.post("/pessoas/novo", data=_novo(), follow_redirects=False)
    assert sem_confirmar.status_code == 422
    antes = _total(conn)

    resp = client_autenticado.post("/pessoas/novo", data=_novo(confirmar_nova="1"), follow_redirects=False)

    assert resp.status_code == 303
    assert _total(conn) == antes + 1


def test_novo_pessoa_com_candidata_media_grava(client_autenticado, conn):
    aviso = client_autenticado.post(_ROTA, data={"nome_completo": "Carlos Dias"})
    assert "mesmo nome" in aviso.text
    antes = _total(conn)

    resp = client_autenticado.post("/pessoas/novo", data=_novo(nome_completo="Carlos Dias"), follow_redirects=False)

    assert resp.status_code == 303
    assert _total(conn) == antes + 1


def test_novo_paciente_com_candidata_forte_volta_422_sem_gravar(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post(
        "/pacientes/novo",
        data=_novo(logradouro="Rua Digitada", observacoes="Observação digitada"),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert 'name="confirmar_nova" value="1"' in resp.text
    assert "Usar este cadastro" in resp.text
    assert "Rua Digitada" in resp.text
    assert "Observação digitada" in resp.text
    assert _total(conn) == antes


def test_novo_paciente_com_confirmar_nova_grava(client_autenticado, conn):
    sem_confirmar = client_autenticado.post("/pacientes/novo", data=_novo(), follow_redirects=False)
    assert sem_confirmar.status_code == 422
    antes = _total(conn)

    resp = client_autenticado.post("/pacientes/novo", data=_novo(confirmar_nova="1"), follow_redirects=False)

    assert resp.status_code == 303
    assert _total(conn) == antes + 1


def test_novo_paciente_com_pessoa_existente_nao_avisa(client_autenticado, conn):
    nova = client_autenticado.post("/pacientes/novo", data=_novo(), follow_redirects=False)
    assert nova.status_code == 422
    pessoa_id = conn.execute("SELECT id FROM pessoas WHERE cpf = ?", (_CPF,)).fetchone()["id"]

    resp = client_autenticado.post(
        "/pacientes/novo", data=_novo(pessoa_id_existente=str(pessoa_id), q="Maria Souza"), follow_redirects=False
    )

    assert resp.status_code == 303


def test_novo_inline_pessoa_responde_409_com_lista(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post("/pessoas/novo-inline", data=_novo())

    assert resp.status_code == 409
    corpo = resp.json()
    assert corpo["erro"] == "Possível cadastro duplicado."
    assert corpo["pode_confirmar"] is True
    assert corpo["possiveis_duplicadas"][0]["nome_completo"] == "MARIA SOUZA"
    assert not {"cpf", "email", "telefone"} & set(corpo["possiveis_duplicadas"][0])
    assert _total(conn) == antes


def test_novo_inline_paciente_responde_409_com_lista(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post("/pacientes/novo-inline", data=_novo())

    assert resp.status_code == 409
    corpo = resp.json()
    assert corpo["pode_confirmar"] is True
    assert corpo["possiveis_duplicadas"][0]["motivos"] == ["nome_nascimento"]
    assert _total(conn) == antes


def test_novo_inline_paciente_com_confirmar_nova_grava(client_autenticado, conn):
    assert client_autenticado.post("/pacientes/novo-inline", data=_novo()).status_code == 409
    antes = _total(conn)

    resp = client_autenticado.post("/pacientes/novo-inline", data=_novo(confirmar_nova="1"))

    assert resp.status_code == 200
    assert "paciente_id" in resp.json()
    assert _total(conn) == antes + 1


def test_novo_pessoa_mesmo_cpf_com_confirmar_nova_nao_grava(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post(
        "/pessoas/novo",
        data=_novo(nome_completo="Outra Pessoa", cpf=_CPF, confirmar_nova="1"),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Este CPF já está cadastrado" in resp.text
    assert _total(conn) == antes


def test_novo_paciente_mesmo_cpf_com_confirmar_nova_nao_grava(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post(
        "/pacientes/novo",
        data=_novo(nome_completo="Outra Pessoa", cpf=_CPF, confirmar_nova="1"),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Este CPF já está cadastrado" in resp.text
    assert _total(conn) == antes


def test_novo_pessoa_mesmo_cpf_sem_botao_de_confirmacao(client_autenticado, conn):
    resp = client_autenticado.post(
        "/pessoas/novo", data=_novo(nome_completo="Outra Pessoa", cpf=_CPF), follow_redirects=False
    )

    assert "Este CPF já está cadastrado" in resp.text
    assert 'name="confirmar_nova"' not in resp.text


def test_novo_inline_pessoa_mesmo_cpf_409_pode_confirmar_falso(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post(
        "/pessoas/novo-inline", data=_novo(nome_completo="Outra Pessoa", cpf=_CPF, confirmar_nova="1")
    )

    assert resp.status_code == 409
    assert resp.json()["erro"] == "Este CPF já está cadastrado."
    assert resp.json()["pode_confirmar"] is False
    assert _total(conn) == antes


def test_novo_inline_paciente_mesmo_cpf_409_pode_confirmar_falso(client_autenticado, conn):
    antes = _total(conn)

    resp = client_autenticado.post(
        "/pacientes/novo-inline", data=_novo(nome_completo="Outra Pessoa", cpf=_CPF, confirmar_nova="1")
    )

    assert resp.status_code == 409
    assert resp.json()["erro"] == "Este CPF já está cadastrado."
    assert resp.json()["pode_confirmar"] is False
    assert _total(conn) == antes


@pytest.mark.parametrize(
    ("template", "campos"),
    [
        ("pessoas/form.html", "nome_completo,cpf,data_nascimento,email,telefone"),
        ("pacientes/form.html", "nome_completo,cpf,data_nascimento,email,telefone"),
        ("identity/usuarios/convites.html", "email,telefone"),
        ("partials/mensageria/chat_modal_salvar_contato.html", "nome,numero"),
    ],
)
def test_templates_do_aviso_usam_post_com_campos_limitados(template, campos):
    texto = (_TEMPLATES / template).read_text(encoding="utf-8")

    assert 'hx-post="/pessoas/possiveis-duplicadas?contexto=' in texto
    assert f'hx-params="{campos}"' in texto
    assert _GET_DO_AVISO not in texto


def test_nenhum_template_consulta_o_aviso_por_get():
    com_get = [p.as_posix() for p in _TEMPLATES.rglob("*.html") if _GET_DO_AVISO in p.read_text(encoding="utf-8")]

    assert com_get == []
