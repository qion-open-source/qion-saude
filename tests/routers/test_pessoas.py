from app.settings import settings


def test_criar_paciente(client_autenticado):
    resp = client_autenticado.post(
        "/pessoas/novo",
        data={
            "nome_completo": "Maria Silva",
            "cpf": "52998224725",
            "email": "maria@teste.com",
            "data_nascimento": "1990-06-15",
            "sexo": "F",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "/pessoas/" in resp.headers["location"]


def test_criar_pessoa_com_celular_sem_o_nono_digito_grava_com_o_nove(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/novo",
        data={
            "nome_completo": "Celular Antigo",
            "telefone": "(31) 8414-8990",
            "data_nascimento": "1990-06-15",
            "sexo": "F",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT telefone FROM pessoas WHERE nome_completo = 'CELULAR ANTIGO'").fetchone()
    assert row["telefone"] == "+5531984148990"


def test_criar_paciente_cpf_invalido(client_autenticado):
    resp = client_autenticado.post(
        "/pessoas/novo",
        data={
            "nome_completo": "João",
            "cpf": "123",
            "email": "joao@teste.com",
        },
    )
    assert resp.status_code == 422


def test_buscar_pacientes(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/buscar?q=Paciente")
    assert resp.status_code == 200
    assert "Paciente Teste" in resp.text


def test_detalhes_paciente(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert "Paciente Teste" in resp.text


def test_adicionar_responsavel(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Mae Teste', '33333333333', 'mae@teste.com')"
    )
    db_conn_com_dados.commit()
    responsavel_pessoa = db_conn_com_dados.execute("SELECT id FROM pessoas WHERE cpf='33333333333'").fetchone()
    resp = client_autenticado.post(
        "/pacientes/1/responsaveis",
        data={"pessoa_id": str(responsavel_pessoa["id"]), "grau": "tutor"},
    )
    assert resp.status_code == 200


def test_criar_pessoa_cpf_duplicado_retorna_422(client_autenticado):
    client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Maria Silva", "cpf": "52998224725", "data_nascimento": "1990-06-15", "sexo": "F"},
        follow_redirects=False,
    )
    resp = client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Outra Pessoa", "cpf": "52998224725", "data_nascimento": "1985-03-20", "sexo": "M"},
    )
    assert resp.status_code == 422
    assert "Este CPF já está cadastrado" in resp.text


def test_criar_pessoa_inline_cpf_duplicado_retorna_409(client_autenticado):
    client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Maria Silva", "cpf": "52998224725", "data_nascimento": "1990-06-15", "sexo": "F"},
        follow_redirects=False,
    )
    resp = client_autenticado.post(
        "/pessoas/novo-inline",
        data={
            "nome_completo": "Outra Pessoa",
            "cpf": "52998224725",
            "data_nascimento": "1985-03-20",
            "sexo": "M",
            "telefone": "11999999999",
        },
    )
    assert resp.status_code == 409
    assert resp.json()["erro"] == "Este CPF já está cadastrado."


def test_editar_pessoa_cpf_duplicado_retorna_422(client_autenticado):
    client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Maria Silva", "cpf": "52998224725", "data_nascimento": "1990-06-15", "sexo": "F"},
        follow_redirects=False,
    )
    r2 = client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M"},
        follow_redirects=False,
    )
    pessoa_id = r2.headers["location"].rstrip("/").split("/")[-1]
    resp = client_autenticado.post(
        f"/pessoas/{pessoa_id}/editar",
        data={"nome_completo": "Carlos", "cpf": "52998224725", "data_nascimento": "1985-03-20", "sexo": "M"},
    )
    assert resp.status_code == 422
    assert "CPF já cadastrado" in resp.text


def test_remover_responsavel(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/pacientes/1/responsaveis",
        data={"pessoa_id": "2", "grau": "outros"},
    )
    rel_id = db_conn_com_dados.execute("SELECT id FROM paciente_responsaveis LIMIT 1").fetchone()
    if rel_id:
        resp = client_autenticado.delete(f"/pacientes/1/responsaveis/{rel_id['id']}")
        assert resp.status_code == 204


# ── Tornar usuário ────────────────────────────────────────────────────────────


def test_botao_tornar_usuario_aparece_para_pessoa_sem_usuario(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert "Tornar usuário" in resp.text


def test_botao_tornar_usuario_some_para_pessoa_ja_usuario(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/1")
    assert resp.status_code == 200
    assert "Tornar usuário" not in resp.text


def test_post_tornar_usuario_sucesso(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/2/tornar-usuario",
        data={"papel": "profissional", "email": "paciente-novo@teste.com"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "mensagem" in body
    assert "paciente-novo@teste.com" in body["mensagem"]
    # Sem senha em texto puro na resposta — o acesso agora é por código de verificação.
    assert "Senha temporária" not in body["mensagem"]
    assert "código de verificação" in body["mensagem"].lower()
    row = db_conn_com_dados.execute(
        "SELECT papel, requer_troca_senha, senha_hash FROM usuarios WHERE pessoa_id = 2"
    ).fetchone()
    assert row["papel"] == "profissional"
    assert row["requer_troca_senha"] == 1
    assert row["senha_hash"]


def test_post_tornar_usuario_sem_canal_diz_que_o_codigo_nao_saiu(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/2/tornar-usuario",
        data={"papel": "profissional", "email": "sem-canal@teste.com"},
    )

    mensagem = resp.json()["mensagem"]
    assert resp.status_code == 200
    assert "enviado por WhatsApp" not in mensagem
    assert "não pôde ser enviado" in mensagem
    assert "/identity/recuperar-senha/codigo" in mensagem
    assert "sem-canal%40teste.com" not in mensagem


def test_post_tornar_usuario_mensagem_usa_nome_da_marca(client_autenticado, db_conn_com_dados, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    resp = client_autenticado.post(
        "/pessoas/2/tornar-usuario",
        data={"papel": "profissional", "email": "paciente-marca@teste.com"},
    )
    assert resp.status_code == 200
    assert "Seu acesso ao Clínica Exemplo foi criado" in resp.json()["mensagem"]


def test_post_tornar_usuario_pessoa_ja_usuario_retorna_409(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/1/tornar-usuario",
        data={"papel": "profissional", "email": "outro@teste.com"},
    )
    assert resp.status_code == 409
    assert "erro" in resp.json()


def test_post_tornar_usuario_email_duplicado_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/pessoas/2/tornar-usuario",
        data={"papel": "profissional", "email": "prof@teste.com"},
    )
    assert resp.status_code == 422
    assert "erro" in resp.json()


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_pessoas_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/buscar")
    assert resp.status_code == 200
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_pessoas_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/buscar?page_size=20")
    assert resp.status_code == 200
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_pessoas_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/buscar?page_size=999")
    assert resp.status_code == 200
    assert '<option value="5" selected>5</option>' in resp.text


def test_detalhes_pessoa_bloqueado_para_profissional(client_autenticado, db_conn_com_dados):
    # ID-01: profissional não deve acessar detalhe de nenhuma pessoa (guarda de papel no backend,
    # não só ocultação do botão "Tornar usuário" na UI).
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-viewer@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 403


def test_post_tornar_usuario_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-viewer2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.post(
        "/pessoas/2/tornar-usuario",
        data={"papel": "profissional", "email": "bloqueado@teste.com"},
    )
    assert resp.status_code == 403


def test_index_busca_inclui_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/pessoas/")
    assert 'id="busca"' in resp.text
    assert "[name='page_size']" in resp.text


def test_buscar_pessoas_select_tamanho_tem_primeiro_visivel_correto(client_autenticado, db_conn_com_dados):
    for i in range(13):
        db_conn_com_dados.execute(
            "INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)",
            (f"Pessoa Extra {i}", f"{90000000000 + i}", f"extra{i}@teste.com"),
        )
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/pessoas/buscar?page=3&page_size=5")
    assert resp.status_code == 200
    assert 'data-primeiro-visivel="11"' in resp.text
    assert "hx-vals='{\"page\": 1}'" not in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_pessoa_preserva_page_size_no_retorno(client_autenticado):
    r = client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Ana Ret PS", "cpf": "11144477735", "data_nascimento": "1992-01-01", "sexo": "F"},
        follow_redirects=False,
    )
    pessoa_id = r.headers["location"].rstrip("/").split("/")[-1]

    resp = client_autenticado.get(f"/pessoas/{pessoa_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/pessoas/{pessoa_id}/editar",
        data={
            "nome_completo": "Ana Ret PS Editada",
            "cpf": "11144477735",
            "data_nascimento": "1992-01-01",
            "sexo": "F",
            "ret_page": "1",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


# ── ret_page no link "Editar" de detalhes.html (Lote 3) ────────────────────────


def test_detalhes_pessoa_editar_link_propaga_ret_page(client_autenticado):
    r = client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Bia Ret Editar", "cpf": "52998224725", "data_nascimento": "1991-05-10", "sexo": "F"},
        follow_redirects=False,
    )
    pessoa_id = r.headers["location"].rstrip("/").split("/")[-1]

    resp = client_autenticado.get(f"/pessoas/{pessoa_id}?ret_page=2&ret_q=bia&ret_page_size=10")
    assert resp.status_code == 200
    assert f'href="/pessoas/{pessoa_id}/editar?ret_page=2&amp;ret_q=bia&amp;ret_page_size=10"' in resp.text


def test_detalhes_pessoa_editar_link_sem_ret_page_fica_limpo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pessoas/2")
    assert resp.status_code == 200
    assert 'href="/pessoas/2/editar"' in resp.text


def test_editar_pessoa_erro_reexibe_o_digitado(client_autenticado):
    client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Maria Silva", "cpf": "52998224725", "data_nascimento": "1990-06-15", "sexo": "F"},
        follow_redirects=False,
    )
    r2 = client_autenticado.post(
        "/pessoas/novo",
        data={"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M"},
        follow_redirects=False,
    )
    pessoa_id = r2.headers["location"].rstrip("/").split("/")[-1]

    resp = client_autenticado.post(
        f"/pessoas/{pessoa_id}/editar",
        data={
            "nome_completo": "Carlos Digitado",
            "cpf": "52998224725",
            "data_nascimento": "1985-03-20",
            "sexo": "F",
            "email": "digitado@teste.com",
            "cidade": "Cidade Digitada",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "CPF já cadastrado" in resp.text
    assert 'value="Carlos Digitado"' in resp.text
    assert 'value="digitado@teste.com"' in resp.text
    assert 'value="Cidade Digitada"' in resp.text
    assert 'value="F" selected' in resp.text
    assert f'action="/pessoas/{pessoa_id}/editar"' in resp.text


def test_editar_pessoa_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.post(
        "/pessoas/999999/editar",
        data={"nome_completo": "Ninguém", "data_nascimento": "1985-03-20", "sexo": "M"},
        follow_redirects=False,
    )

    assert resp.status_code == 404
