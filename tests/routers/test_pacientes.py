import re

import pytest
from fastapi.testclient import TestClient


def _seed(db) -> None:
    """Insere profissional (usuario_id=1) e uma pessoa extra para vincular como paciente."""
    from tests.conftest import senha_hash_teste

    senha = senha_hash_teste()
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo, papel) "
        "VALUES (1, 'p@p.com', ?, 1, 'administrador')",
        (senha,),
    )
    # Pessoa extra disponível para ser vinculada a paciente
    db.execute("INSERT INTO pessoas (nome_completo, data_nascimento, sexo) VALUES ('João Silva', '1990-05-10', 'M')")
    db.commit()


@pytest.fixture
def client_pac(db_conn):
    """Cliente autenticado com dados base para testes de pacientes."""
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    _seed(db_conn)

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    token = criar_cookie_sessao(1)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.cookies.set("qion_session", token)
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client_anonimo_pac(db_conn):
    from app.dependencies import get_db
    from app.main import app

    _seed(db_conn)

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def _dados_paciente_novo() -> dict:
    return {
        "nome_completo": "Maria Souza",
        "data_nascimento": "1985-03-15",
        "sexo": "F",
        "observacoes": "",
    }


# ── listagem ──────────────────────────────────────────────────────────────────


def test_listar_pacientes_retorna_200(client_pac):
    resp = client_pac.get("/pacientes/")
    assert resp.status_code == 200


def test_buscar_pacientes_parcial_retorna_200(client_pac):
    resp = client_pac.get("/pacientes/buscar", params={"q": "Maria"})
    assert resp.status_code == 200


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_pacientes_sem_page_size_usa_default_5(client_pac):
    client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    resp = client_pac.get("/pacientes/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_pacientes_page_size_valido_e_respeitado(client_pac):
    client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    resp = client_pac.get("/pacientes/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_pacientes_page_size_invalido_cai_no_default(client_pac):
    client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    resp = client_pac.get("/pacientes/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_listar_pacientes_profissional_403(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof2@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get("/pacientes/")
    assert resp.status_code == 403


# ── criar ─────────────────────────────────────────────────────────────────────


def test_criar_paciente_novo_redireciona_303(client_pac):
    resp = client_pac.post(
        "/pacientes/novo",
        data=_dados_paciente_novo(),
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "/pacientes/" in resp.headers.get("location", "")


def test_criar_paciente_vinculado_a_pessoa_existente(client_pac, db_conn):
    """Cria paciente vinculado à pessoa_id=2 (já inserida no _seed)."""
    resp = client_pac.post(
        "/pacientes/novo",
        data={"pessoa_id_existente": "2", "q": "João Silva", "observacoes": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_criar_paciente_novo_com_codigo(client_pac, db_conn):
    resp = client_pac.post(
        "/pacientes/novo",
        data={**_dados_paciente_novo(), "codigo": "COD-NOVO"},
        follow_redirects=False,
    )
    paciente_id = resp.headers["location"].rstrip("/").split("/")[-1]
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] == "COD-NOVO"


def test_criar_paciente_vinculado_a_pessoa_existente_com_codigo(client_pac, db_conn):
    """O ramo 'pessoa existente' de post_novo tem extensão própria de codigo (não passa por criar_paciente_completo)."""
    resp = client_pac.post(
        "/pacientes/novo",
        data={"pessoa_id_existente": "2", "q": "João Silva", "observacoes": "", "codigo": "COD-VINC"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    paciente_id = resp.headers["location"].rstrip("/").split("/")[-1]
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] == "COD-VINC"


@pytest.mark.parametrize("busca", ["Prof", ""])
def test_criar_paciente_com_busca_que_nao_confere_nao_grava(client_pac, db_conn, busca):
    resp = client_pac.post(
        "/pacientes/novo",
        data={**_dados_paciente_novo(), "pessoa_id_existente": "2", "q": busca, "codigo": "COD-DIG"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert db_conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    assert "O texto do campo não confere com o cadastro escolhido. Escolha a pessoa de novo." in resp.text
    assert re.search(r'id="pessoa-existente-id"\s+value=""', resp.text)
    assert re.search(rf'name="q"\s+value="{busca}"', resp.text)
    assert '<div id="secao-nova-pessoa" class="">' in resp.text
    for campo in ("nome_completo", "data_nascimento", "sexo"):
        tag = re.search(rf'<(?:input|select)[^>]*id="{campo}"[^>]*>', resp.text, re.S)
        assert "required" in tag.group(0)
    for digitado in ('value="Maria Souza"', 'value="1985-03-15"', 'value="F" selected', 'value="COD-DIG"'):
        assert digitado in resp.text


def test_get_novo_com_pessoa_presel_nao_exige_campos_nova_pessoa(client_pac):
    """Com pessoa_id preselecionada (vínculo), os campos de nova pessoa não podem ter required."""
    resp = client_pac.get("/pacientes/novo", params={"pessoa_id": 2})
    assert resp.status_code == 200
    for campo in ("nome_completo", "data_nascimento", "sexo"):
        tag = re.search(rf'<(?:input|select)[^>]*id="{campo}"[^>]*>', resp.text, re.S)
        assert tag is not None
        assert "required" not in tag.group(0)


def test_get_novo_sem_pessoa_presel_mantem_campos_obrigatorios(client_pac):
    """Sem pessoa_id (cadastro de paciente novo), a validação nativa do navegador deve continuar ativa."""
    resp = client_pac.get("/pacientes/novo")
    assert resp.status_code == 200
    for campo in ("nome_completo", "data_nascimento", "sexo"):
        tag = re.search(rf'<(?:input|select)[^>]*id="{campo}"[^>]*>', resp.text, re.S)
        assert tag is not None
        assert "required" in tag.group(0)


def test_criar_paciente_inline_retorna_json(client_pac):
    resp = client_pac.post(
        "/pacientes/novo-inline",
        data=_dados_paciente_novo(),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "paciente_id" in data
    assert "nome" in data


def test_criar_paciente_inline_com_codigo(client_pac, db_conn):
    resp = client_pac.post(
        "/pacientes/novo-inline",
        data={**_dados_paciente_novo(), "codigo": "COD-INLINE"},
    )
    assert resp.status_code == 200
    paciente_id = resp.json()["paciente_id"]
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] == "COD-INLINE"


def test_criar_paciente_inline_sem_nome_retorna_422(client_pac):
    resp = client_pac.post(
        "/pacientes/novo-inline",
        data={"nome_completo": "", "data_nascimento": "1985-03-15", "sexo": "F"},
    )
    assert resp.status_code == 422


# ── detalhe ───────────────────────────────────────────────────────────────────


def test_detalhe_paciente_retorna_200(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200


def test_detalhe_paciente_mostra_codigo_quando_existe(client_pac):
    r = client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "COD-DET"}, follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert "COD-DET" in resp.text


def test_detalhe_paciente_mostra_travessao_quando_codigo_vazio(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert "<td>Código</td><td>—</td>" in resp.text


def test_editar_paciente_form_preenche_codigo_atual(client_pac):
    r = client_pac.post(
        "/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "COD-FORM"}, follow_redirects=False
    )
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/editar")
    assert 'value="COD-FORM"' in resp.text


def test_lista_pacientes_sem_coluna_codigo(client_pac):
    client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "COD-LISTA"}, follow_redirects=False)
    resp = client_pac.get("/pacientes/")
    assert "<th>Código</th>" not in resp.text
    assert "COD-LISTA" not in resp.text


# ── editar ────────────────────────────────────────────────────────────────────


def test_editar_paciente_profissional_com_vinculo_sem_ret_source_403(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof2@teste.com")
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, ?, '2026-01-01 10:00:00', '2026-01-01 11:00:00')",
        (uid, paciente_id),
    )
    db_conn.commit()
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get(f"/pacientes/{paciente_id}/editar")
    assert resp.status_code == 403


def test_editar_paciente_profissional_sem_vinculo_sem_ret_source_404(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof2@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get(f"/pacientes/{paciente_id}/editar")
    assert resp.status_code == 404
    assert "Paciente não encontrado" in resp.text


def test_editar_paciente_profissional_com_ret_source_atendimento_200(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof2@teste.com")
    # ownership real: o profissional só pode editar via ret_source=atendimento
    # se tiver ao menos um agendamento próprio com esse paciente (ver ID-02).
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, ?, '2026-01-01 10:00:00', '2026-01-01 11:00:00')",
        (uid, paciente_id),
    )
    db_conn.commit()
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get(f"/pacientes/{paciente_id}/editar", params={"ret_source": "atendimento", "ag_id": 1})
    assert resp.status_code == 200


def test_editar_paciente_profissional_ret_source_atendimento_sem_vinculo_404(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof3@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get(f"/pacientes/{paciente_id}/editar", params={"ret_source": "atendimento", "ag_id": 1})
    assert resp.status_code == 404
    assert "Paciente não encontrado" in resp.text


def test_salvar_edicao_paciente_profissional_sem_vinculo_404_sem_gravar(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof4@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "nome_completo": "Nome Trocado", "ret_source": "atendimento"},
        follow_redirects=False,
    )
    assert resp.status_code == 404
    nome = db_conn.execute(
        "SELECT pe.nome_completo FROM pacientes pa JOIN pessoas pe ON pe.id = pa.pessoa_id WHERE pa.id = ?",
        (paciente_id,),
    ).fetchone()["nome_completo"]
    assert nome != "Nome Trocado"


def test_salvar_edicao_paciente_profissional_com_vinculo_sem_ret_source_403(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof5@teste.com")
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, ?, '2026-01-01 10:00:00', '2026-01-01 11:00:00')",
        (uid, paciente_id),
    )
    db_conn.commit()
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "nome_completo": "Nome Trocado"},
        follow_redirects=False,
    )
    assert resp.status_code == 403


def test_desativar_paciente_profissional_sem_vinculo_403(client_pac, db_conn):
    """Regressão do achado ID-02 (auditoria estática 360, 2026-07-22): desativar/reativar
    paciente não checava papel/ownership — qualquer usuário podia desativar o cadastro de
    qualquer paciente."""
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof_sem_vinculo@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.post(f"/pacientes/{paciente_id}/desativar", follow_redirects=False)
    assert resp.status_code == 403

    ativo = db_conn.execute("SELECT ativo FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()["ativo"]
    assert ativo == 1


def test_reativar_paciente_profissional_sem_vinculo_403(client_pac, db_conn):
    """Regressão do achado ID-02 (auditoria estática 360, 2026-07-22)."""
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    client_pac.post(f"/pacientes/{paciente_id}/desativar")

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof_sem_vinculo2@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.post(f"/pacientes/{paciente_id}/reativar", follow_redirects=False)
    assert resp.status_code == 403


def test_responsaveis_paciente_profissional_sem_vinculo_404(client_pac, db_conn):
    """Regressão do achado ID-03 (auditoria estática 360, 2026-07-22): CRUD de responsáveis
    do paciente não checava papel/ownership."""
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    pessoa_id_responsavel = db_conn.execute("SELECT id FROM pessoas WHERE nome_completo = 'João Silva'").fetchone()[
        "id"
    ]

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof_sem_vinculo3@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_pac.get(f"/pacientes/{paciente_id}/responsaveis").status_code == 404
    assert (
        client_pac.post(
            f"/pacientes/{paciente_id}/responsaveis",
            data={"pessoa_id": pessoa_id_responsavel, "grau": "pai"},
        ).status_code
        == 404
    )
    assert client_pac.post(f"/pacientes/{paciente_id}/responsaveis/1/principal").status_code == 404
    assert client_pac.delete(f"/pacientes/{paciente_id}/responsaveis/1").status_code == 404

    assert (
        db_conn.execute("SELECT COUNT(*) FROM paciente_responsaveis WHERE paciente_id = ?", (paciente_id,)).fetchone()[
            0
        ]
        == 0
    )


def test_editar_paciente_redireciona_303(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "nome_completo": "Maria Atualizada"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_editar_paciente_define_codigo(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "codigo": "COD-EDIT"},
        follow_redirects=False,
    )
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] == "COD-EDIT"


def test_editar_paciente_altera_codigo(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "ANTIGO"}, follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "codigo": "NOVO"},
        follow_redirects=False,
    )
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] == "NOVO"


def test_editar_paciente_limpa_codigo(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "ANTIGO"}, follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "codigo": ""},
        follow_redirects=False,
    )
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (paciente_id,)).fetchone()
    assert row["codigo"] is None


# ── cpf duplicado ───────────────────────────────────────────────────────────────


def test_criar_paciente_cpf_duplicado_retorna_422(client_pac):
    client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "cpf": "52998224725"}, follow_redirects=False)
    resp = client_pac.post(
        "/pacientes/novo",
        data={**_dados_paciente_novo(), "nome_completo": "Outra Pessoa", "cpf": "52998224725"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Este CPF já está cadastrado" in resp.text


def test_criar_paciente_inline_cpf_duplicado_retorna_409(client_pac):
    client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "cpf": "52998224725"}, follow_redirects=False)
    resp = client_pac.post(
        "/pacientes/novo-inline",
        data={**_dados_paciente_novo(), "nome_completo": "Outra Pessoa", "cpf": "52998224725"},
    )
    assert resp.status_code == 409
    assert resp.json()["erro"] == "Este CPF já está cadastrado."


def test_editar_paciente_cpf_duplicado_retorna_422(client_pac):
    client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "cpf": "52998224725"}, follow_redirects=False)
    r2 = client_pac.post(
        "/pacientes/novo", data={**_dados_paciente_novo(), "nome_completo": "Carlos"}, follow_redirects=False
    )
    paciente_id = r2.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "nome_completo": "Carlos", "cpf": "52998224725"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "CPF já cadastrado" in resp.text


# ── desativar / reativar ──────────────────────────────────────────────────────


def test_desativar_e_reativar_paciente(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp_desativar = client_pac.post(f"/pacientes/{paciente_id}/desativar", follow_redirects=False)
    assert resp_desativar.status_code in (302, 303, 307)
    resp_reativar = client_pac.post(f"/pacientes/{paciente_id}/reativar", follow_redirects=False)
    assert resp_reativar.status_code in (302, 303, 307)


# ── responsáveis ──────────────────────────────────────────────────────────────


def test_listar_responsaveis_retorna_200(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/responsaveis")
    assert resp.status_code == 200


def test_responsaveis_form_nao_propaga_hx_disabled_elt_para_campo_de_busca(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/responsaveis")
    assert resp.status_code == 200
    assert 'hx-disinherit="hx-disabled-elt"' in resp.text


def test_adicionar_responsavel(client_pac, db_conn):
    """Adiciona a pessoa_id=2 como responsável do paciente criado."""
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/responsaveis",
        data={"pessoa_id": "2", "grau": "pai"},
    )
    assert resp.status_code == 200


def test_adicionar_responsavel_duplicado_avisa_por_toast(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    payload = {"pessoa_id": "2", "grau": "pai"}
    assert client_pac.post(f"/pacientes/{paciente_id}/responsaveis", data=payload).status_code == 200
    resp = client_pac.post(f"/pacientes/{paciente_id}/responsaveis", data=payload)
    assert resp.status_code == 422
    assert "X-Toast-Error" in resp.headers


# ── perfil clínico ────────────────────────────────────────────────────────────

_PERFIL_SUBROTAS = [
    "/perfil-clinico",
    "/perfil-clinico/evolucao",
    "/perfil-clinico/evolucao/buscar",
    "/perfil-clinico/agendamentos",
    "/perfil-clinico/agendamentos/buscar",
    "/perfil-clinico/documentos",
    "/perfil-clinico/documentos/buscar",
    "/perfil-clinico/mensagens",
    "/perfil-clinico/mensagens/buscar",
    "/perfil-clinico/arquivos",
    "/perfil-clinico/arquivos/buscar",
    "/perfil-clinico/galeria",
    "/perfil-clinico/galeria/buscar",
]


def test_perfil_clinico_paciente_inexistente_retorna_404(client_pac):
    for sub in _PERFIL_SUBROTAS:
        resp = client_pac.get(f"/pacientes/99999{sub}")
        assert resp.status_code == 404, f"Esperado 404 para /pacientes/99999{sub}, recebido {resp.status_code}"


def test_perfil_clinico_pagina_completa_retorna_200(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert resp.status_code == 200
    assert "Perfil Clínico" in resp.text


def test_perfil_clinico_todas_subrotas_retornam_200(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    for sub in _PERFIL_SUBROTAS:
        resp = client_pac.get(f"/pacientes/{paciente_id}{sub}")
        assert resp.status_code == 200, f"Esperado 200 para {sub}, recebido {resp.status_code}"


def test_perfil_clinico_subrotas_data_invalida_ignoram_e_avisam(client_pac):
    from urllib.parse import unquote

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    for sub in _PERFIL_SUBROTAS:
        resp = client_pac.get(f"/pacientes/{paciente_id}{sub}", params={"data_inicio": "01-01-2026"})
        assert resp.status_code == 200, f"{sub}: {resp.status_code}"
        assert "inicial" in unquote(resp.headers["X-Toast-Warning"]), sub


def test_perfil_clinico_data_valida_sem_aviso(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/evolucao/buscar", params={"data_inicio": "2026-01-01"}
    )
    assert resp.status_code == 200
    assert "X-Toast-Warning" not in resp.headers


def test_perfil_clinico_mostra_codigo_quando_existe(client_pac):
    r = client_pac.post(
        "/pacientes/novo", data={**_dados_paciente_novo(), "codigo": "COD-PERFIL"}, follow_redirects=False
    )
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert "COD-PERFIL" in resp.text


def test_perfil_clinico_omite_codigo_quando_ausente(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert "· None" not in resp.text


def test_perfil_clinico_voltar_sem_origem_aponta_para_pacientes(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert f'href="/pacientes/{paciente_id}"' in resp.text


def test_perfil_clinico_voltar_com_origem_atendimento_aponta_para_atendimento(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico?ret_source=atendimento&ag_id=123")
    assert 'href="/atendimento/123"' in resp.text


# ── page_size configurável (perfil clínico — sub-rota representativa) ──────────
# resolver_page_size já cobre a combinatória das 7 opções (Lote 1); aqui só se
# valida que a propagação de page_size chega ao ctx de um sub-recurso do perfil
# clínico — mesmo mecanismo (_ctx_*) usado pelos demais 5 sub-recursos.


def _criar_paciente_com_agendamento_concluido(client_pac, db_conn) -> str:
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    db_conn.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, ?, '2026-06-01T09:00', '2026-06-01T09:30', 'concluido')",
        (paciente_id,),
    )
    db_conn.commit()
    return paciente_id


def test_perfil_clinico_agendamentos_buscar_sem_page_size_usa_default_5(client_pac, db_conn):
    paciente_id = _criar_paciente_com_agendamento_concluido(client_pac, db_conn)
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_perfil_clinico_agendamentos_buscar_page_size_valido_e_respeitado(client_pac, db_conn):
    paciente_id = _criar_paciente_com_agendamento_concluido(client_pac, db_conn)
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_perfil_clinico_agendamentos_buscar_page_size_invalido_cai_no_default(client_pac, db_conn):
    paciente_id = _criar_paciente_com_agendamento_concluido(client_pac, db_conn)
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_perfil_clinico_voltar_com_origem_paciente_aponta_para_pacientes(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico?ret_source=paciente")
    assert f'href="/pacientes/{paciente_id}"' in resp.text


def test_perfil_clinico_voltar_com_origem_atendimento_sem_ag_id_aponta_para_pacientes(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico?ret_source=atendimento")
    assert f'href="/pacientes/{paciente_id}"' in resp.text


def test_perfil_clinico_galeria_buscar_aplica_filtro_de_profissional(client_pac, db_conn):
    from app.repositories import atendimento as repo_atendimento

    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    ag_id = db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (paciente_id,),
    ).lastrowid
    repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "raiox.jpg",
            "nome_arquivo_armazenado": "stored-raiox.jpg",
            "caminho_arquivo": "/tmp/raiox.jpg",
            "mime_type": "image/jpeg",
            "tamanho_bytes": 10,
        },
        db_conn,
    )
    db_conn.commit()

    resp_match = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria/buscar", params={"busca": "Prof"})
    assert resp_match.status_code == 200
    assert "raiox.jpg" in resp_match.text

    resp_sem_match = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/galeria/buscar", params={"busca": "Inexistente"}
    )
    assert resp_sem_match.status_code == 200
    assert "raiox.jpg" not in resp_sem_match.text


def test_perfil_clinico_evolucao_buscar_aplica_filtros(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    ag_id = db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (paciente_id,),
    ).lastrowid
    db_conn.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento)"
        " VALUES (?, ?, 1, 'Queixa de cefaleia', '2026-12-10')",
        (ag_id, paciente_id),
    )
    db_conn.commit()

    resp = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/evolucao/buscar",
        params={"busca": "cefaleia", "data_inicio": "2026-12-01", "data_fim": "2026-12-15"},
    )
    assert resp.status_code == 200
    assert "cefaleia" in resp.text

    resp_fora_do_periodo = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/evolucao/buscar",
        params={"busca": "cefaleia", "data_inicio": "2026-12-11", "data_fim": "2026-12-15"},
    )
    assert resp_fora_do_periodo.status_code == 200
    assert "Nenhuma evolução registrada." in resp_fora_do_periodo.text


def _criar_agendamento_pc(db_conn, paciente_id: int, status: str) -> int:
    return db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', ?)
        """,
        (paciente_id, status),
    ).lastrowid


def test_perfil_clinico_agendamentos_aplica_default_de_status(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_agendamento_pc(db_conn, paciente_id, "agendado")
    _criar_agendamento_pc(db_conn, paciente_id, "concluido")
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos")
    assert resp.status_code == 200
    assert "Concluído" in resp.text
    assert "Nenhum agendamento encontrado." not in resp.text
    assert 'style="opacity:' not in resp.text


def test_perfil_clinico_agendamentos_buscar_sem_status_aplica_default(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_agendamento_pc(db_conn, paciente_id, "agendado")
    _criar_agendamento_pc(db_conn, paciente_id, "concluido")
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar")
    assert resp.status_code == 200
    assert "Concluído" in resp.text
    assert "Nenhum agendamento encontrado." not in resp.text


def test_perfil_clinico_agendamentos_buscar_status_tocado_sem_selecao_fica_vazio(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_agendamento_pc(db_conn, paciente_id, "concluido")
    db_conn.commit()

    resp = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar", params={"status_tocado": "true"}
    )
    assert resp.status_code == 200
    assert "Nenhum agendamento encontrado." in resp.text


def test_perfil_clinico_agendamentos_buscar_filtra_por_status_explicito(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_agendamento_pc(db_conn, paciente_id, "agendado")
    _criar_agendamento_pc(db_conn, paciente_id, "concluido")
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos/buscar", params={"status": "agendado"})
    assert resp.status_code == 200
    assert "Agendado" in resp.text
    assert "Concluído" not in resp.text


def test_perfil_clinico_agendamentos_sem_coluna_tipo_com_coluna_profissional(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-12345')")
    _criar_agendamento_pc(db_conn, paciente_id, "concluido")
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/agendamentos")
    assert resp.status_code == 200
    assert "<th>Tipo</th>" not in resp.text
    assert "<th>Profissional</th>" in resp.text
    assert "Prof - CRM-12345" in resp.text


def _criar_documento_pc(db_conn, pessoa_id: int, status: str = "rascunho") -> int:
    from app.repositories import documentos as repo_documentos

    doc_id = repo_documentos.criar_documento(
        {"usuario_id": 1, "pessoa_id": pessoa_id, "titulo": "Laudo", "tipos_compativeis": "", "conteudo": "texto"},
        db_conn,
    )
    db_conn.execute("UPDATE documentos SET status = ? WHERE id = ?", (status, doc_id))
    db_conn.commit()
    return doc_id


def test_perfil_clinico_documentos_aplica_default_de_status(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _criar_documento_pc(db_conn, pessoa_id, "rascunho")
    _criar_documento_pc(db_conn, pessoa_id, "finalizado")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos")
    assert resp.status_code == 200
    assert "Finalizado" in resp.text
    assert "Nenhum documento encontrado." not in resp.text
    assert 'style="opacity:' not in resp.text


def test_perfil_clinico_documentos_buscar_sem_status_aplica_default(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _criar_documento_pc(db_conn, pessoa_id, "rascunho")
    _criar_documento_pc(db_conn, pessoa_id, "finalizado")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos/buscar")
    assert resp.status_code == 200
    assert "Finalizado" in resp.text
    assert "Nenhum documento encontrado." not in resp.text


def test_perfil_clinico_documentos_buscar_status_tocado_sem_selecao_fica_vazio(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _criar_documento_pc(db_conn, pessoa_id, "finalizado")

    resp = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/documentos/buscar", params={"status_tocado": "true"}
    )
    assert resp.status_code == 200
    assert "Nenhum documento encontrado." in resp.text


def test_perfil_clinico_documentos_titulo_sem_link(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    doc_id = _criar_documento_pc(db_conn, pessoa_id, "finalizado")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}"' not in resp.text
    assert "Laudo" in resp.text


def test_perfil_clinico_documentos_botoes_assinatura_condicionais(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    doc_finalizado = _criar_documento_pc(db_conn, pessoa_id, "finalizado")
    doc_assinado_com_icp = _criar_documento_pc(db_conn, pessoa_id, "assinado")
    doc_assinado_sem_icp = _criar_documento_pc(db_conn, pessoa_id, "assinado")
    db_conn.execute(
        "INSERT INTO documentos_arquivos (documento_id, tipo, caminho, hash) "
        "VALUES (?, 'assinado_icp', '/tmp/x.pdf', 'h')",
        (doc_assinado_com_icp,),
    )
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos")
    assert resp.status_code == 200
    assert resp.text.count(f'href="/documentos/{doc_finalizado}/imprimir"') == 1
    assert f'href="/documentos/{doc_finalizado}/download-icp"' not in resp.text
    assert resp.text.count(f'href="/documentos/{doc_assinado_com_icp}/imprimir"') == 1
    assert resp.text.count(f'href="/documentos/{doc_assinado_com_icp}/download-icp"') == 1
    assert resp.text.count(f'href="/documentos/{doc_assinado_sem_icp}/imprimir"') == 1
    assert f'href="/documentos/{doc_assinado_sem_icp}/download-icp"' not in resp.text


def _enfileirar_mensagem_pc(db_conn, pessoa_id: int, status: str = "enviado", **kwargs) -> int:
    from app.repositories import mensageria as repo_mensageria

    dados = {"pessoa_id": pessoa_id, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511987654321"}
    dados.update(kwargs)
    msg_id = repo_mensageria.enfileirar(dados, 1, db_conn)
    db_conn.execute("UPDATE mensagem_fila SET status = ? WHERE id = ?", (status, msg_id))
    db_conn.commit()
    return msg_id


def test_perfil_clinico_mensagens_filtra_apenas_enviado(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "pendente")
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/mensagens")
    assert resp.status_code == 200
    assert "Enviado" in resp.text
    assert "Pendente" not in resp.text

    resp_buscar = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/mensagens/buscar", params={"busca": "Olá"})
    assert resp_buscar.status_code == 200
    assert "Pendente" not in resp_buscar.text


def test_perfil_clinico_mensagens_coluna_mensagem_nao_vazia(client_pac, db_conn):
    """Regressão do Bug #1: a coluna Mensagem exibe o corpo, não fica vazia."""
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado", corpo="Confirmação de consulta amanhã")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/mensagens")
    assert resp.status_code == 200
    assert "Confirmação de consulta amanhã" in resp.text


def test_perfil_clinico_mensagens_buscar_filtra_por_corpo_e_template(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado", corpo="Lembrete de retorno")
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado", tipo="template", template_nome="confirmacao_agendamento")

    resp_corpo = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/mensagens/buscar", params={"busca": "lembrete"}
    )
    assert "Lembrete de retorno" in resp_corpo.text
    assert "confirmacao_agendamento" not in resp_corpo.text

    resp_template = client_pac.get(
        f"/pacientes/{paciente_id}/perfil-clinico/mensagens/buscar", params={"busca": "confirmacao_agendamento"}
    )
    assert "confirmacao_agendamento" in resp_template.text
    assert "Lembrete de retorno" not in resp_template.text


def test_perfil_clinico_mensagens_paginacao_referencia_form_de_filtros(client_pac, db_conn):
    """A paginação usa hx-include apontando para o form de filtros, garantindo que
    busca/datas sejam reenviadas junto ao trocar de página (Primeira/Anterior/Próxima/Última)."""
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    for _ in range(11):
        _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/mensagens")
    assert resp.status_code == 200
    assert 'hx-include="#form-filtros-mensagens-pc"' in resp.text
    assert 'hx-get="/pacientes/' in resp.text
    assert "/perfil-clinico/mensagens/buscar" in resp.text


def test_perfil_clinico_mensagens_colunas_na_ordem_e_telefone_formatado(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    _enfileirar_mensagem_pc(db_conn, pessoa_id, "enviado", numero_destino="+5511987654321")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/mensagens")
    assert resp.status_code == 200
    idx_agendado = resp.text.index("<th>Agendado</th>")
    idx_enviado = resp.text.index("<th>Enviado</th>")
    idx_mensagem = resp.text.index("<th>Mensagem</th>")
    idx_telefone = resp.text.index("<th>Telefone</th>")
    idx_tipo = resp.text.index("<th>Tipo</th>")
    idx_status = resp.text.index("<th>Status</th>")
    assert idx_agendado < idx_enviado < idx_mensagem < idx_telefone < idx_tipo < idx_status
    assert "(11) 98765-4321" in resp.text


def test_perfil_clinico_mensagens_css_referenciado_no_head(client_pac, db_conn):
    """Regressão do Bug #2: mensageria.css carregado no shell do Perfil Clínico."""
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert resp.status_code == 200
    assert "/static/css/mensageria.css" in resp.text


def _criar_anexo_pc(db_conn, paciente_id: int, status: str, nome_arquivo: str = "doc.pdf") -> int:
    from app.repositories import atendimento as repo_atendimento

    ag_id = db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', ?)
        """,
        (paciente_id, status),
    ).lastrowid
    repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": nome_arquivo,
            "nome_arquivo_armazenado": f"stored-{nome_arquivo}",
            "caminho_arquivo": f"/tmp/{nome_arquivo}",
            "mime_type": "application/pdf",
            "tamanho_bytes": 10,
        },
        db_conn,
    )
    db_conn.commit()
    return ag_id


def test_perfil_clinico_arquivos_filtra_apenas_concluido(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_anexo_pc(db_conn, paciente_id, "agendado", "agendado.pdf")
    _criar_anexo_pc(db_conn, paciente_id, "concluido", "concluido.pdf")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/arquivos")
    assert resp.status_code == 200
    assert "concluido.pdf" in resp.text
    assert "agendado.pdf" not in resp.text


def test_perfil_clinico_arquivos_buscar_preserva_filtros_na_paginacao(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_anexo_pc(db_conn, paciente_id, "concluido")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/arquivos")
    assert resp.status_code == 200
    assert 'hx-include="#form-filtros-arquivos-pc"' in resp.text
    assert "/perfil-clinico/arquivos/buscar" in resp.text


def test_perfil_clinico_arquivos_colunas_na_ordem_e_badge_concluido(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    _criar_anexo_pc(db_conn, paciente_id, "concluido")

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/arquivos")
    assert resp.status_code == 200
    idx_profissional = resp.text.index("<th>Profissional</th>")
    idx_arquivo = resp.text.index("<th>Arquivo</th>")
    idx_tipo = resp.text.index("<th>Tipo</th>")
    idx_tamanho = resp.text.index("<th>Tamanho</th>")
    idx_data = resp.text.index("<th>Data</th>")
    idx_status = resp.text.index("<th>Status</th>")
    assert idx_profissional < idx_arquivo < idx_tipo < idx_tamanho < idx_data < idx_status
    assert 'class="status-badge status-concluido"' in resp.text
    assert "Concluído" in resp.text


def test_perfil_clinico_arquivos_inclui_anexo_direto_sem_agendamento_concluido(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    _inserir_anexo_paciente_direto(
        db_conn, paciente_id, data_aquisicao="2026-03-10", nome_arquivo_original="direto.pdf"
    )

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/arquivos")
    assert resp.status_code == 200
    assert "direto.pdf" in resp.text
    assert "Anexo direto" in resp.text
    assert f"/pacientes/{paciente_id}/anexos/" in resp.text


# ── controle de acesso ────────────────────────────────────────────────────────


def test_pacientes_anonimo_redireciona(client_anonimo_pac):
    resp = client_anonimo_pac.get("/pacientes/")
    assert resp.status_code in (302, 307)
    assert "/identity/" in resp.headers.get("location", "")


# ── anexos diretos do paciente (paciente_anexos) ──────────────────────────────


def _criar_paciente_simples(client_pac) -> int:
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    return int(r.headers["location"].rstrip("/").split("/")[-1])


def test_detalhes_paciente_input_data_aquisicao_com_default_hoje(client_pac):
    from datetime import date

    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200
    assert 'id="input-data-aquisicao-paciente"' in resp.text
    assert f'value="{date.today().isoformat()}"' in resp.text


def _inserir_anexo_paciente_direto(db_conn, paciente_id: int, **overrides) -> int:
    from app.repositories import pessoas as repo_pessoas

    dados = {
        "paciente_id": paciente_id,
        "data_aquisicao": "2026-03-10",
        "criado_por": 1,
        "nome_arquivo_original": "doc.pdf",
        "nome_arquivo_armazenado": "stored-doc.pdf",
        "caminho_arquivo": "/tmp/nao_existe.pdf",
        "mime_type": "application/pdf",
        "tamanho_bytes": 8,
        "caminho_preview": None,
    }
    dados.update(overrides)
    anexo_id = repo_pessoas.inserir_anexo_paciente(dados, db_conn)
    db_conn.commit()
    return anexo_id


def test_detalhes_paciente_exibe_anexos_diretos_existentes_no_load_inicial(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    _inserir_anexo_paciente_direto(db_conn, paciente_id, nome_arquivo_original="laudo-ressonancia.pdf")
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200
    assert "laudo-ressonancia.pdf" in resp.text
    assert "Nenhum anexo direto vinculado" not in resp.text


def test_detalhes_paciente_sem_anexos_exibe_estado_vazio(client_pac):
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200
    assert "Nenhum anexo direto vinculado" in resp.text


def test_detalhes_paciente_anexos_mostra_visualizar_so_para_imagem_e_pdf(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    pdf_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, nome_arquivo_original="laudo.pdf")
    jpg_id = _inserir_anexo_paciente_direto(
        db_conn,
        paciente_id,
        nome_arquivo_original="foto.jpg",
        nome_arquivo_armazenado="foto.jpg",
        mime_type="image/jpeg",
    )
    csv_id = _inserir_anexo_paciente_direto(
        db_conn,
        paciente_id,
        nome_arquivo_original="lista.csv",
        nome_arquivo_armazenado="lista.csv",
        mime_type="text/csv",
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200
    base = f"/pacientes/{paciente_id}/anexos"
    assert f'data-galeria-src="{base}/{pdf_id}/preview"' in resp.text
    assert f'data-galeria-src="{base}/{jpg_id}/preview"' in resp.text
    assert 'data-galeria-tipo="pdf"' in resp.text
    assert 'data-galeria-data="10/03/2026"' in resp.text
    assert f"{base}/{csv_id}/preview" not in resp.text
    assert 'id="galeria-viewer"' in resp.text
    assert "/static/js/pages/perfil-clinico-galeria.js" in resp.text
    assert "/static/css/galeria-viewer.css" in resp.text


def test_detalhes_paciente_anexos_mostra_visualizar_para_video_mp4(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    mp4_id = _inserir_anexo_paciente_direto(
        db_conn,
        paciente_id,
        nome_arquivo_original="consulta.mp4",
        nome_arquivo_armazenado="consulta.mp4",
        mime_type="video/mp4",
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}")
    assert resp.status_code == 200
    assert f'data-galeria-src="/pacientes/{paciente_id}/anexos/{mp4_id}/preview"' in resp.text
    assert 'data-galeria-tipo="video"' in resp.text
    assert "data-viewer-video" in resp.text


def test_tabela_anexos_paciente_apos_editar_data_mantem_visualizar(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    anexo_id = _inserir_anexo_paciente_direto(
        db_conn,
        paciente_id,
        nome_arquivo_original="foto.png",
        nome_arquivo_armazenado="foto.png",
        mime_type="image/png",
    )
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos/{anexo_id}/editar-data",
        data={"data_aquisicao": "2026-05-01"},
    )
    assert resp.status_code == 200
    assert f'data-galeria-src="/pacientes/{paciente_id}/anexos/{anexo_id}/preview"' in resp.text
    assert 'data-galeria-data="01/05/2026"' in resp.text


def test_upload_anexos_paciente_sucesso(client_pac, db_conn, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
    )
    assert resp.status_code == 200
    assert "exame.pdf" in resp.text
    total = db_conn.execute("SELECT COUNT(*) FROM paciente_anexos WHERE paciente_id = ?", (paciente_id,)).fetchone()[0]
    assert total == 1


def test_upload_anexos_paciente_multiplos_arquivos(client_pac, db_conn, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files=[
            ("arquivos", ("exame1.pdf", b"%PDF-1.4 um", "application/pdf")),
            ("arquivos", ("exame2.pdf", b"%PDF-1.4 dois", "application/pdf")),
        ],
    )
    assert resp.status_code == 200
    total = db_conn.execute("SELECT COUNT(*) FROM paciente_anexos WHERE paciente_id = ?", (paciente_id,)).fetchone()[0]
    assert total == 2


def test_upload_anexos_paciente_tipo_nao_permitido_422(client_pac, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")},
    )
    assert resp.status_code == 422
    assert resp.headers.get("HX-Retarget") == "#anexos-paciente-erro"


def test_upload_anexos_paciente_paciente_inexistente_404(client_pac, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    resp = client_pac.post(
        "/pacientes/99999/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
    )
    assert resp.status_code == 404


def test_upload_anexos_paciente_rejeitado_seguido_de_sucesso_reseta_banner_erro(client_pac, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    paciente_id = _criar_paciente_simples(client_pac)
    resp_erro = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")},
    )
    assert resp_erro.status_code == 422
    resp_ok = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")},
    )
    assert resp_ok.status_code == 200
    assert 'id="anexos-paciente-erro" class="d-none' in resp_ok.text
    assert 'hx-swap-oob="true"' in resp_ok.text


def test_excluir_anexo_paciente_apos_erro_reseta_banner_erro(client_pac, db_conn, tmp_path, monkeypatch):
    from app.services import pessoas as svc_pessoas

    monkeypatch.setattr(svc_pessoas, "_pasta_anexos", lambda: tmp_path)
    paciente_id = _criar_paciente_simples(client_pac)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"conteudo")
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, caminho_arquivo=str(arquivo))
    resp_erro = client_pac.post(
        f"/pacientes/{paciente_id}/anexos",
        data={"data_aquisicao": "2026-03-10"},
        files={"arquivos": ("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")},
    )
    assert resp_erro.status_code == 422
    resp_del = client_pac.delete(f"/pacientes/{paciente_id}/anexos/{anexo_id}")
    assert resp_del.status_code == 200
    assert 'id="anexos-paciente-erro" class="d-none' in resp_del.text
    assert 'hx-swap-oob="true"' in resp_del.text


def test_baixar_anexo_paciente_sucesso(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"%PDF-1.4 conteudo")
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, caminho_arquivo=str(arquivo))
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/baixar")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_baixar_anexo_paciente_inexistente_404(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/999999/baixar")
    assert resp.status_code == 404


def test_preview_anexo_paciente_usa_preview_quando_existe(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    original = tmp_path / "foto.heic"
    original.write_bytes(b"heic-bytes")
    preview = tmp_path / "foto-preview.webp"
    preview.write_bytes(b"webp-bytes")
    anexo_id = _inserir_anexo_paciente_direto(
        db_conn,
        paciente_id,
        nome_arquivo_original="foto.heic",
        mime_type="image/heic",
        caminho_arquivo=str(original),
        caminho_preview=str(preview),
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/webp"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_preview_anexo_paciente_sem_preview_serve_original(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    original = tmp_path / "doc.pdf"
    original.write_bytes(b"%PDF-1.4 conteudo")
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, caminho_arquivo=str(original))
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_preview_anexo_paciente_pdf_abre_no_navegador(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    original = tmp_path / "laudo.pdf"
    original.write_bytes(b"%PDF-1.4 conteudo")
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, caminho_arquivo=str(original))
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("inline")
    assert resp.headers["x-content-type-options"] == "nosniff"


def test_preview_anexo_paciente_mp4_atende_pedido_em_pedacos(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    original = tmp_path / "consulta.mp4"
    original.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 100)
    anexo_id = _inserir_anexo_paciente_direto(
        db_conn, paciente_id, nome_arquivo_original="consulta.mp4", mime_type="video/mp4", caminho_arquivo=str(original)
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview", headers={"Range": "bytes=0-7"})
    assert resp.status_code == 206
    assert resp.headers["content-range"] == "bytes 0-7/112"
    assert resp.content == b"\x00\x00\x00\x18ftyp"
    assert resp.headers["content-disposition"].startswith("inline")


def test_editar_data_anexo_paciente_sucesso(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos/{anexo_id}/editar-data",
        data={"data_aquisicao": "2026-05-01"},
    )
    assert resp.status_code == 200
    nova_data = db_conn.execute("SELECT data_aquisicao FROM paciente_anexos WHERE id = ?", (anexo_id,)).fetchone()[0]
    assert nova_data == "2026-05-01"


def test_editar_data_anexo_paciente_inexistente_404(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/anexos/999999/editar-data",
        data={"data_aquisicao": "2026-05-01"},
    )
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Anexo não encontrado"}


def test_excluir_anexo_paciente_sucesso(client_pac, db_conn, tmp_path):
    paciente_id = _criar_paciente_simples(client_pac)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"conteudo")
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id, caminho_arquivo=str(arquivo))
    resp = client_pac.delete(f"/pacientes/{paciente_id}/anexos/{anexo_id}")
    assert resp.status_code == 200
    row = db_conn.execute("SELECT id FROM paciente_anexos WHERE id = ?", (anexo_id,)).fetchone()
    assert row is None
    assert not arquivo.exists()


def test_excluir_anexo_paciente_inexistente_404(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.delete(f"/pacientes/{paciente_id}/anexos/999999")
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Anexo não encontrado"}


_ANEXOS_PACIENTE_SUBROTAS_GET = [
    "/anexos/1/baixar",
    "/anexos/1/preview",
]


def test_anexos_paciente_paciente_inexistente_404(client_pac):
    for sub in _ANEXOS_PACIENTE_SUBROTAS_GET:
        resp = client_pac.get(f"/pacientes/99999{sub}")
        assert resp.status_code == 404, f"Esperado 404 para /pacientes/99999{sub}, recebido {resp.status_code}"
    resp_editar = client_pac.post("/pacientes/99999/anexos/1/editar-data", data={"data_aquisicao": "2026-05-01"})
    assert resp_editar.status_code == 404
    resp_del = client_pac.delete("/pacientes/99999/anexos/1")
    assert resp_del.status_code == 404


def test_anexos_paciente_profissional_sem_vinculo_404(client_pac, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    paciente_id = _criar_paciente_simples(client_pac)
    anexo_id = _inserir_anexo_paciente_direto(db_conn, paciente_id)

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof_anexos_sem_vinculo@teste.com")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp_baixar = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/baixar")
    assert resp_baixar.status_code == 404
    resp_preview = client_pac.get(f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview")
    assert resp_preview.status_code == 404
    resp_editar = client_pac.post(
        f"/pacientes/{paciente_id}/anexos/{anexo_id}/editar-data", data={"data_aquisicao": "2026-05-01"}
    )
    assert resp_editar.status_code == 404
    resp_del = client_pac.delete(f"/pacientes/{paciente_id}/anexos/{anexo_id}")
    assert resp_del.status_code == 404


# ── Galeria: agrupamento unificado agendamento + anexo direto (D4) ────────────


def test_perfil_clinico_galeria_agrupa_anexo_direto_separado_do_agendamento(client_pac, db_conn):
    from app.repositories import atendimento as repo_atendimento

    paciente_id = _criar_paciente_simples(client_pac)
    ag_id = db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (paciente_id,),
    ).lastrowid
    repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "raiox.jpg",
            "nome_arquivo_armazenado": "stored-raiox.jpg",
            "caminho_arquivo": "/tmp/raiox.jpg",
            "mime_type": "image/jpeg",
            "tamanho_bytes": 10,
        },
        db_conn,
    )
    db_conn.commit()
    _inserir_anexo_paciente_direto(
        db_conn, paciente_id, data_aquisicao="2026-12-10", nome_arquivo_original="direto.jpg", mime_type="image/jpeg"
    )

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    assert "raiox.jpg" in resp.text
    assert "direto.jpg" in resp.text
    assert "Anexo direto" in resp.text
    idx_raiox = resp.text.index("raiox.jpg")
    idx_anexo_direto_badge = resp.text.index("Anexo direto")
    idx_direto = resp.text.index("direto.jpg")
    assert idx_raiox < idx_anexo_direto_badge < idx_direto


def test_perfil_clinico_galeria_anexo_direto_usa_url_de_pacientes(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    anexo_id = _inserir_anexo_paciente_direto(
        db_conn, paciente_id, data_aquisicao="2026-12-10", nome_arquivo_original="direto.jpg", mime_type="image/jpeg"
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    assert f"/pacientes/{paciente_id}/anexos/{anexo_id}/preview" in resp.text
    assert f"/atendimento/None/anexos/{anexo_id}/preview" not in resp.text


def test_perfil_clinico_galeria_mostra_video_mp4_com_icone(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    anexo_id = _inserir_anexo_paciente_direto(
        db_conn, paciente_id, data_aquisicao="2026-12-10", nome_arquivo_original="consulta.mp4", mime_type="video/mp4"
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    assert f'data-galeria-src="/pacientes/{paciente_id}/anexos/{anexo_id}/preview"' in resp.text
    assert 'data-galeria-tipo="video"' in resp.text
    assert "galeria-thumb-video" in resp.text
    assert "fa-file-video" in resp.text
    assert f'<img src="/pacientes/{paciente_id}/anexos/{anexo_id}/preview"' not in resp.text


def test_perfil_clinico_galeria_sem_anexo_direto_mantem_comportamento_atual(client_pac, db_conn):
    from app.repositories import atendimento as repo_atendimento

    paciente_id = _criar_paciente_simples(client_pac)
    ag_id = db_conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (paciente_id,),
    ).lastrowid
    repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "raiox.jpg",
            "nome_arquivo_armazenado": "stored-raiox.jpg",
            "caminho_arquivo": "/tmp/raiox.jpg",
            "mime_type": "image/jpeg",
            "tamanho_bytes": 10,
        },
        db_conn,
    )
    db_conn.commit()
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    assert "raiox.jpg" in resp.text
    assert "Anexo direto" not in resp.text
    assert f"/atendimento/{ag_id}/anexos/" in resp.text


# ── Galeria: “Ver agendamento” só para quem abre o atendimento (item 1.28) ───


def _imagem_em_agendamento_concluido(db, usuario_id: int, paciente_id: int, nome: str) -> int:
    from app.repositories import atendimento as repo_atendimento

    ag_id = db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (?, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (usuario_id, paciente_id),
    ).lastrowid
    repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": usuario_id,
            "nome_arquivo_original": nome,
            "nome_arquivo_armazenado": f"stored-{nome}",
            "caminho_arquivo": f"/tmp/{nome}",
            "mime_type": "image/jpeg",
            "tamanho_bytes": 10,
        },
        db,
    )
    db.commit()
    return ag_id


@pytest.mark.parametrize("sufixo", ["", "/buscar"])
def test_perfil_clinico_galeria_profissional_so_ve_link_do_proprio_agendamento(client_pac, db_conn, sufixo):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    paciente_id = _criar_paciente_simples(client_pac)
    uid = criar_usuario_com_papel(db_conn, "profissional", "prof-galeria@teste.com")
    ag_proprio = _imagem_em_agendamento_concluido(db_conn, uid, paciente_id, "propria.jpg")
    ag_outro = _imagem_em_agendamento_concluido(db_conn, 1, paciente_id, "outra.jpg")
    client_pac.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria{sufixo}")
    assert resp.status_code == 200
    assert "outra.jpg" in resp.text
    assert f'data-galeria-agendamento="{ag_proprio}"' in resp.text
    assert f'data-galeria-agendamento="{ag_outro}"' not in resp.text


def test_perfil_clinico_galeria_administrador_ve_link_de_todos_os_agendamentos(client_pac, db_conn):
    from tests.conftest import criar_usuario_com_papel

    paciente_id = _criar_paciente_simples(client_pac)
    uid = criar_usuario_com_papel(db_conn, "profissional", "prof-galeria-adm@teste.com")
    ag_prof = _imagem_em_agendamento_concluido(db_conn, uid, paciente_id, "do-prof.jpg")
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    assert f'data-galeria-agendamento="{ag_prof}"' in resp.text


# ── PDF na Galeria e visualizador nas abas (itens 1.31 e 1.32) ───────────────


def _anexo_em_agendamento_concluido(db, paciente_id: int, nome: str, mime: str) -> tuple[int, int]:
    from app.repositories import atendimento as repo_atendimento

    ag_id = db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, ?, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """,
        (paciente_id,),
    ).lastrowid
    anexo_id = repo_atendimento.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": nome,
            "nome_arquivo_armazenado": f"stored-{nome}",
            "caminho_arquivo": f"/tmp/{nome}",
            "mime_type": mime,
            "tamanho_bytes": 10,
        },
        db,
    )
    db.commit()
    return ag_id, anexo_id


def test_perfil_clinico_pagina_tem_visualizador_de_arquivos(client_pac):
    paciente_id = _criar_paciente_simples(client_pac)
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico")
    assert resp.status_code == 200
    assert 'id="galeria-viewer"' in resp.text
    assert "data-viewer-pdf" in resp.text


def test_perfil_clinico_galeria_mostra_pdf_sem_miniatura_de_imagem(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    ag_id, anexo_id = _anexo_em_agendamento_concluido(db_conn, paciente_id, "laudo.pdf", "application/pdf")
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/galeria")
    assert resp.status_code == 200
    src = f"/atendimento/{ag_id}/anexos/{anexo_id}/preview"
    assert f'data-galeria-src="{src}"' in resp.text
    assert 'data-galeria-tipo="pdf"' in resp.text
    assert f'<img src="{src}"' not in resp.text
    assert "1 arquivo encontrado" in resp.text


def test_perfil_clinico_arquivos_mostra_visualizar_so_para_imagem_e_pdf(client_pac, db_conn):
    paciente_id = _criar_paciente_simples(client_pac)
    ag_pdf, pdf_id = _anexo_em_agendamento_concluido(db_conn, paciente_id, "laudo.pdf", "application/pdf")
    ag_csv, csv_id = _anexo_em_agendamento_concluido(db_conn, paciente_id, "lista.csv", "text/csv")
    direto_id = _inserir_anexo_paciente_direto(
        db_conn, paciente_id, nome_arquivo_original="foto.jpg", mime_type="image/jpeg"
    )
    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/arquivos")
    assert resp.status_code == 200
    assert f'data-galeria-src="/atendimento/{ag_pdf}/anexos/{pdf_id}/preview"' in resp.text
    assert f'data-galeria-src="/pacientes/{paciente_id}/anexos/{direto_id}/preview"' in resp.text
    assert f"/atendimento/{ag_csv}/anexos/{csv_id}/preview" not in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_paciente_preserva_page_size_no_retorno(client_pac):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = r.headers["location"].rstrip("/").split("/")[-1]

    resp = client_pac.get(f"/pacientes/{paciente_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={**_dados_paciente_novo(), "ret_page": "1", "ret_page_size": "20"},
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


def test_perfil_clinico_documentos_mostra_importados_com_selo_e_data_original(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    doc_id = _criar_documento_pc(db_conn, pessoa_id, "rascunho")
    db_conn.execute(
        "UPDATE documentos SET importado = 1, data_hora_emissao = '2024-03-05 10:00:00' WHERE id = ?", (doc_id,)
    )
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos")

    assert resp.status_code == 200
    assert 'name="status" value="importado"' in resp.text
    assert "status-importado" in resp.text
    assert "05/03/2024 10:00" in resp.text
    assert f'href="/documentos/{doc_id}"' in resp.text


def test_perfil_clinico_documentos_ver_do_importado_abre_em_nova_aba(client_pac, db_conn):
    r = client_pac.post("/pacientes/novo", data=_dados_paciente_novo(), follow_redirects=False)
    paciente_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    doc_id = _criar_documento_pc(db_conn, pessoa_id, "rascunho")
    db_conn.execute("UPDATE documentos SET importado = 1 WHERE id = ?", (doc_id,))
    db_conn.commit()

    resp = client_pac.get(f"/pacientes/{paciente_id}/perfil-clinico/documentos")

    assert resp.status_code == 200
    esperado = f'<a href="/documentos/{doc_id}" target="_blank" rel="noopener" class="btn btn-ghost btn-sm">Ver</a>'
    assert esperado in resp.text


def test_detalhes_paciente_envio_de_anexos_confere_tamanho_e_mostra_progresso(client_pac):
    paciente_id = _criar_paciente_simples(client_pac)
    html = client_pac.get(f"/pacientes/{paciente_id}").text

    assert html.count('data-envio-anexos="#anexos-paciente-progresso"') == 1
    assert '<div id="anexos-paciente-progresso" class="envio-progresso d-none" role="status"' in html
    assert 'data-erro="#anexos-paciente-erro"' in html
    assert 'data-max-envio="104792064"' in html
    assert 'data-extensoes-grandes=".mp4,.rar,.stl"' in html
    assert "STL, RAR e MP4 até 100 MB; até 100 MB por envio)" in html
    assert "um por vez" not in html


def test_editar_paciente_erro_reexibe_o_digitado(client_pac):
    client_pac.post("/pacientes/novo", data={**_dados_paciente_novo(), "cpf": "52998224725"}, follow_redirects=False)
    r2 = client_pac.post(
        "/pacientes/novo", data={**_dados_paciente_novo(), "nome_completo": "Carlos"}, follow_redirects=False
    )
    paciente_id = r2.headers["location"].rstrip("/").split("/")[-1]

    resp = client_pac.post(
        f"/pacientes/{paciente_id}/editar",
        data={
            **_dados_paciente_novo(),
            "nome_completo": "Carlos Digitado",
            "cpf": "52998224725",
            "email": "digitado@teste.com",
            "cidade": "Cidade Digitada",
            "codigo": "COD-DIG",
            "observacoes": "Observação digitada",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "CPF já cadastrado" in resp.text
    assert 'value="Carlos Digitado"' in resp.text
    assert 'value="digitado@teste.com"' in resp.text
    assert 'value="Cidade Digitada"' in resp.text
    assert 'value="COD-DIG"' in resp.text
    assert "Observação digitada" in resp.text
    assert f'action="/pacientes/{paciente_id}/editar"' in resp.text


def test_editar_paciente_inexistente_retorna_404(client_pac):
    resp = client_pac.post("/pacientes/999999/editar", data=_dados_paciente_novo(), follow_redirects=False)

    assert resp.status_code == 404


@pytest.mark.parametrize(
    ("cpf", "esperado"),
    [(None, "João Silva"), ("52998224725", "João Silva — 52998224725")],
)
def test_get_novo_pessoa_presel_sem_cpf_nao_mostra_none(client_pac, db_conn, cpf, esperado):
    db_conn.execute("UPDATE pessoas SET cpf = ? WHERE id = 2", (cpf,))
    db_conn.commit()

    resp = client_pac.get("/pacientes/novo", params={"pessoa_id": 2})

    tag = re.search(r'<input[^>]*id="pessoa-existente-busca"[^>]*>', resp.text, re.S).group(0)
    assert re.search(r'value="([^"]*)"', tag).group(1) == esperado


def test_detalhes_observacoes_mantem_quebra_de_linha(client_autenticado, db_conn_com_dados):
    observacoes = "Linha 1\nCódigo anterior: 42"
    db_conn_com_dados.execute("UPDATE pacientes SET observacoes = ? WHERE id = 1", (observacoes,))
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/pacientes/1")

    assert f'<p class="content-viewer">{observacoes}</p>' in resp.text


# ── item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado ──


def _pessoa_de_paciente(client_pac, db_conn) -> tuple[int, int]:
    paciente_id = _criar_paciente_simples(client_pac)
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()[0]
    return paciente_id, pessoa_id


def test_novo_paciente_para_pessoa_ja_paciente_devolve_o_enviado(client_pac, db_conn):
    _, pessoa_id = _pessoa_de_paciente(client_pac, db_conn)

    resp = client_pac.post(
        "/pacientes/novo",
        data={
            **_dados_paciente_novo(),
            "pessoa_id_existente": str(pessoa_id),
            "q": "Maria Souza - texto enviado",
            "codigo": "COD-DIG",
            "observacoes": "Obs digitada",
            "cidade": "Cidade Digitada",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    for digitado in ('value="COD-DIG"', 'value="Cidade Digitada"', 'value="1985-03-15"', 'value="F" selected'):
        assert digitado in resp.text, digitado
    assert re.search(r"<textarea[^>]*>Obs digitada</textarea>", resp.text)
    assert re.search(rf'id="pessoa-existente-id"\s+value="{pessoa_id}"', resp.text)
    assert re.search(r'name="q"\s+value="Maria Souza - texto enviado"', resp.text)


def test_novo_paciente_sem_pessoa_escolhida_devolve_o_texto_digitado(client_pac):
    resp = client_pac.post(
        "/pacientes/novo",
        data={**_dados_paciente_novo(), "pessoa_id_existente": "", "q": "Texto Digitado", "cpf": "123"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert re.search(r'name="q"\s+value="Texto Digitado"', resp.text)
    assert re.search(r'id="pessoa-existente-id"\s+value=""', resp.text)


@pytest.mark.parametrize(
    ("busca", "da_propria", "id_de_volta"), [("Maria Souza", True, True), ("Texto Solto", False, False)]
)
def test_adicionar_responsavel_com_erro_devolve_o_enviado(client_pac, db_conn, busca, da_propria, id_de_volta):
    paciente_id, pessoa_id = _pessoa_de_paciente(client_pac, db_conn)
    escolhida = pessoa_id if da_propria else 1

    resp = client_pac.post(
        f"/pacientes/{paciente_id}/responsaveis", data={"pessoa_id": str(escolhida), "grau": "avo", "q": busca}
    )

    assert resp.status_code == 422
    campo_busca = re.search(r'<input[^>]*id="resp-busca"[^>]*>', resp.text).group(0)
    assert f'value="{busca}"' in campo_busca
    campo_id = re.search(r'<input[^>]*id="resp-pessoa-id"[^>]*>', resp.text).group(0)
    assert f'value="{escolhida if id_de_volta else ""}"' in campo_id
    assert re.search(r'value="avo"\s+selected', resp.text)


# Item 1.121 do painel Achados de Uso: responsável que não é do paciente dá 404 e não mexe no principal.


def test_marcar_principal_com_responsavel_de_outro_paciente_404_sem_mexer(client_pac, db_conn):
    from app.services import pessoas as svc_pessoas

    paciente_id = _criar_paciente_simples(client_pac)
    outro_id = svc_pessoas.criar_paciente_completo(
        {"nome_completo": "Bruno Costa", "data_nascimento": "1979-08-20", "sexo": "M"}, None, db_conn
    )
    rel_id = svc_pessoas.vincular_responsavel(paciente_id, 2, "pai", db_conn)
    rel_alheio = svc_pessoas.vincular_responsavel(outro_id, 2, "pai", db_conn)
    resp = client_pac.post(
        f"/pacientes/{paciente_id}/responsaveis/{rel_alheio}/principal", headers={"HX-Request": "true"}
    )
    assert resp.status_code == 404
    assert "X-Toast-Error" in resp.headers
    gravado = db_conn.execute("SELECT id, principal FROM paciente_responsaveis ORDER BY id").fetchall()
    assert [tuple(r) for r in gravado] == [(rel_id, 1), (rel_alheio, 1)]
