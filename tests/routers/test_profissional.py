import io

# ── GET /profissional/ ────────────────────────────────────────────────────────


def test_get_profissional_requer_autenticacao(client):
    resp = client.get("/profissional/", follow_redirects=False)
    assert resp.status_code == 302


def test_get_profissional_sem_cadastro_retorna_200(client_autenticado):
    resp = client_autenticado.get("/profissional/")
    assert resp.status_code == 200
    assert "Dados Profissionais" in resp.text


def test_get_profissional_pendencia_agendamento_exibe_aviso(client_autenticado):
    resp = client_autenticado.get("/profissional/?pendencia=agendamento")
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert "necessário cadastrar seus dados profissionais" in resp.text


def test_get_profissional_sem_pendencia_nao_exibe_aviso(client_autenticado):
    resp = client_autenticado.get("/profissional/")
    assert "necessário cadastrar seus dados profissionais" not in resp.text


def test_get_profissional_exibe_dados_salvos(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "UPDATE profissional SET ocupacao = 'Médico', especialidade = 'Ortopedia', "
        "identidade = 'CRM/SP 1' WHERE usuario_id = 1"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/")
    assert "Médico" in resp.text
    assert "Ortopedia" in resp.text
    assert "CRM/SP 1" in resp.text


# ── POST /profissional/ ───────────────────────────────────────────────────────


def test_post_profissional_salva_e_redireciona(client_autenticado):
    resp = client_autenticado.post(
        "/profissional/",
        data={"ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 99"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/profissional/?ok=1"


def test_post_profissional_persiste_dados(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/profissional/",
        data={"ocupacao": "Fisioterapeuta", "especialidade": "Ortopedia", "identidade": "CREFITO-3 1"},
    )
    row = db_conn_com_dados.execute("SELECT * FROM profissional WHERE usuario_id=1").fetchone()
    assert row is not None
    assert row["ocupacao"] == "Fisioterapeuta"
    assert row["identidade"] == "CREFITO-3 1"


def test_post_profissional_todos_vazios_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/profissional/",
        data={"ocupacao": "", "especialidade": "", "identidade": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "Preencha os campos obrigatórios" in resp.text


def test_post_profissional_especialidade_ausente_retorna_422_preserva_valores(client_autenticado):
    resp = client_autenticado.post(
        "/profissional/",
        data={"ocupacao": "Fisioterapeuta", "especialidade": "  ", "identidade": "CREFITO-3 1"},
    )
    assert resp.status_code == 422
    assert "Especialidade" in resp.text
    assert 'value="Fisioterapeuta"' in resp.text
    assert 'value="CREFITO-3 1"' in resp.text


def test_post_profissional_falha_nao_persiste(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/profissional/",
        data={"ocupacao": "", "especialidade": "Ortopedia", "identidade": "CREFITO-3 1"},
    )
    row = db_conn_com_dados.execute("SELECT ocupacao FROM profissional WHERE usuario_id=1").fetchone()
    assert row["ocupacao"] == "Teste"


def test_get_profissional_campos_marcados_como_obrigatorios(client_autenticado):
    resp = client_autenticado.get("/profissional/")
    assert resp.text.count('class="required" for="ocupacao"') == 1
    assert resp.text.count('class="required" for="especialidade"') == 1
    assert resp.text.count('class="required" for="identidade"') == 1
    assert 'id="ocupacao" name="ocupacao" required' in resp.text
    assert 'id="especialidade" name="especialidade" required' in resp.text
    assert 'id="identidade" name="identidade" required' in resp.text


def test_get_profissional_percentual_comissao_sempre_somente_leitura(client_autenticado):
    resp = client_autenticado.get("/profissional/")
    assert 'class="required" for="percentual_comissao"' not in resp.text
    assert 'name="percentual_comissao"' not in resp.text
    assert 'id="percentual_comissao"' in resp.text
    assert "disabled" in resp.text


def test_post_profissional_percentual_comissao_nao_altera_valor_existente(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET percentual_comissao = 30 WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    client_autenticado.post(
        "/profissional/",
        data={
            "ocupacao": "Médico",
            "especialidade": "Clínica Geral",
            "identidade": "CRM/SP 99",
            "percentual_comissao": "90",
        },
    )
    row = db_conn_com_dados.execute("SELECT percentual_comissao FROM profissional WHERE usuario_id = 1").fetchone()
    assert row["percentual_comissao"] == 30


# ── POST /profissional/assinatura ─────────────────────────────────────────────


def _png_minimo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_post_assinatura_formato_invalido_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert resp.status_code == 422


def test_post_assinatura_gif_informado_como_png_retorna_422(client_autenticado, tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="GIF")
    resp = client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.png", buf.getvalue(), "image/png")},
    )
    assert resp.status_code == 422
    assert list(tmp_path.iterdir()) == []


def test_post_assinatura_imagem_invalida_retorna_422(client_autenticado):
    resp = client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.png", b"nao imagem", "image/png")},
    )
    assert resp.status_code == 422


def test_post_assinatura_valida_redireciona(client_autenticado, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    resp = client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.png", _png_minimo(), "image/png")},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/profissional/?ok=1"


# ── GET /profissional/assinatura/{nome_arquivo} ────────────────────────────────


def test_get_assinatura_imagem_apos_upload_retorna_200(client_autenticado, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name
    resp = client_autenticado.get(f"/profissional/assinatura/{nome_arquivo}")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "private, no-store"
    assert resp.content == _png_minimo() or len(resp.content) > 0


def test_get_assinatura_imagem_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.get("/profissional/assinatura/nao-existe.png")
    assert resp.status_code == 404


def test_get_assinatura_imagem_de_outro_usuario_retorna_404(
    client_autenticado, db_conn_com_dados, tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient

    from app.dependencies import criar_cookie_sessao
    from app.main import app
    from tests.conftest import criar_usuario_com_papel

    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    client_autenticado.post(
        "/profissional/assinatura",
        files={"assinatura_foto": ("rubrica.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name

    outro_uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "outro@teste.com")
    token = criar_cookie_sessao(outro_uid)
    with TestClient(app, raise_server_exceptions=False) as c2:
        c2.cookies.set("qion_session", token)
        resp = c2.get(f"/profissional/assinatura/{nome_arquivo}")
    assert resp.status_code == 404


# ── POST /profissional/assinatura/remover ─────────────────────────────────────


def test_post_assinatura_remover_redireciona(client_autenticado):
    resp = client_autenticado.post("/profissional/assinatura/remover", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/profissional/?ok=1"


# ── GET /profissional/buscar-responsavel ────────────────────────────────────────


def test_buscar_responsavel_requer_autenticacao(client):
    resp = client.get("/profissional/buscar-responsavel?q=Teste", follow_redirects=False)
    assert resp.status_code == 302


def test_buscar_responsavel_menos_de_2_caracteres_retorna_vazio(client_autenticado):
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=T")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_responsavel_encontra_por_nome(client_autenticado):
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=Profissional")
    assert resp.status_code == 200
    assert "dropdown-item" in resp.text
    assert "Profissional Teste" in resp.text


def test_buscar_responsavel_encontra_por_identidade(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET identidade = 'CRM-321' WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=CRM-321")
    assert resp.status_code == 200
    assert "dropdown-item" in resp.text


def test_buscar_responsavel_nao_retorna_inativos(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET ativo = 0 WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=Profissional")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_responsavel_lista_ao_colaborador(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE usuarios SET papel = 'colaborador' WHERE id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=Profissional")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_buscar_responsavel_nao_lista_ao_papel_profissional(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE usuarios SET papel = 'profissional' WHERE id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/profissional/buscar-responsavel?q=Profissional")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_responsavel_aceita_q_profissional(client_autenticado):
    resp = client_autenticado.get("/profissional/buscar-responsavel?q_profissional=Profissional")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text
