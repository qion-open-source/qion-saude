import io
import re

import pytest
from fastapi.testclient import TestClient


def _png_minimo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _seed(db) -> None:
    from tests.conftest import senha_hash_teste

    senha = senha_hash_teste()
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo, papel) "
        "VALUES (1, 'p@p.com', ?, 1, 'administrador')",
        (senha,),
    )
    db.commit()


@pytest.fixture
def client_pj(db_conn):
    """Cliente autenticado com dados base para testes de pessoas jurídicas."""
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


def _dados_pj_novo() -> dict:
    return {
        "cnpj": "11222333000181",
        "nome_fantasia": "Clínica Teste",
    }


# ── guarda de papel (D — exclusivo administrador) ──────────────────────────────


def test_lista_pjs_colaborador_403(client_pj, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "colaborador", "colab@teste.com")
    client_pj.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pj.get("/pessoas-juridicas/")
    assert resp.status_code == 403


def test_lista_pjs_profissional_403(client_pj, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, "profissional", "prof2@teste.com")
    client_pj.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_pj.get("/pessoas-juridicas/")
    assert resp.status_code == 403


# ── lista ─────────────────────────────────────────────────────────────────────


def test_lista_pjs_mostra_coluna_codigo(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/")
    assert "<th>Código</th>" in resp.text


def test_lista_pjs_mostra_codigo_quando_existe(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-LISTA"}, follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/")
    assert "PJ-LISTA" in resp.text


def test_lista_pjs_mostra_travessao_quando_codigo_vazio(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/")
    assert "<td>—</td>" in resp.text


# ── detalhe ───────────────────────────────────────────────────────────────────


def test_detalhe_pj_mostra_codigo_quando_existe(client_pj):
    r = client_pj.post("/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-DET"}, follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}")
    assert "<td>Código</td><td>PJ-DET</td>" in resp.text


def test_detalhe_pj_mostra_travessao_quando_codigo_vazio(client_pj):
    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}")
    assert "<td>Código</td><td>—</td>" in resp.text


# Item 19.130: exceção escrita do §4.7 — a de outro usuário responde como a que não existe.
def test_detalhe_pj_de_outro_usuario_responde_404_como_inexistente(client_pj, db_conn):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    db_conn.execute("UPDATE usuarios SET papel = 'colaborador' WHERE id = 1")
    outro_uid = criar_usuario_com_papel(db_conn, "administrador", "outroadmin2@teste.com")
    client_pj.cookies.set("qion_session", criar_cookie_sessao(outro_uid))
    de_outro = client_pj.get(f"/pessoas-juridicas/{pj_id}")
    inexistente = client_pj.get("/pessoas-juridicas/999999")
    assert de_outro.status_code == inexistente.status_code == 404
    assert "Pessoa jurídica não encontrada." in de_outro.text


# ── editar ────────────────────────────────────────────────────────────────────


def test_editar_pj_form_preenche_codigo_atual(client_pj):
    r = client_pj.post(
        "/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-FORM"}, follow_redirects=False
    )
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}/editar")
    assert 'value="PJ-FORM"' in resp.text


# ── busca ─────────────────────────────────────────────────────────────────────


def test_buscar_pjs_por_codigo(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-BUSCA"}, follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/buscar", params={"q": "PJ-BUSCA"})
    assert "PJ-BUSCA" in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_pjs_sem_page_size_usa_default_5(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_pjs_page_size_valido_e_respeitado(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_pjs_page_size_invalido_cai_no_default(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.get("/pessoas-juridicas/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


# ── cnpj duplicado ────────────────────────────────────────────────────────────


def test_criar_pj_cnpj_duplicado_retorna_422(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    resp = client_pj.post(
        "/pessoas-juridicas/nova",
        data={**_dados_pj_novo(), "nome_fantasia": "Outra Clínica"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "CNPJ já cadastrado" in resp.text


# ── logomarca ─────────────────────────────────────────────────────────────────


def test_post_logomarca_jpeg_valida_redireciona(client_pj, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.post(
        f"/pessoas-juridicas/{pj_id}/logomarca",
        files={"logomarca_foto": ("logo.jpg", _png_minimo(), "image/jpeg")},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert next(tmp_path.iterdir()).suffix == ".png"


def test_get_logomarca_apos_upload_retorna_200(client_pj, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    client_pj.post(
        f"/pessoas-juridicas/{pj_id}/logomarca",
        files={"logomarca_foto": ("logo.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name
    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}/logomarca/{nome_arquivo}")
    assert resp.status_code == 200


def test_get_logomarca_inexistente_retorna_404(client_pj):
    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}/logomarca/nao-existe.png")
    assert resp.status_code == 404


def test_get_logomarca_de_pj_de_outro_usuario_retorna_404(client_pj, db_conn, tmp_path, monkeypatch):
    from tests.conftest import criar_usuario_com_papel

    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    r = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    client_pj.post(
        f"/pessoas-juridicas/{pj_id}/logomarca",
        files={"logomarca_foto": ("logo.png", _png_minimo(), "image/png")},
    )
    nome_arquivo = next(tmp_path.iterdir()).name

    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    db_conn.execute("UPDATE usuarios SET papel = 'colaborador' WHERE id = 1")
    outro_uid = criar_usuario_com_papel(db_conn, "administrador", "outroadmin@teste.com")
    db_conn.commit()

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    token = criar_cookie_sessao(outro_uid)
    with TestClient(app, raise_server_exceptions=False) as c2:
        c2.cookies.set("qion_session", token)
        resp = c2.get(f"/pessoas-juridicas/{pj_id}/logomarca/{nome_arquivo}")
    assert resp.status_code == 404


def test_editar_pj_cnpj_duplicado_retorna_422(client_pj):
    client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    r2 = client_pj.post(
        "/pessoas-juridicas/nova",
        data={"cnpj": "11444777000161", "nome_fantasia": "Outra Clínica"},
        follow_redirects=False,
    )
    pj_id = r2.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]
    resp = client_pj.post(
        f"/pessoas-juridicas/{pj_id}/editar",
        data={**_dados_pj_novo(), "nome_fantasia": "Outra Clínica"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "CNPJ já cadastrado" in resp.text


def _valor_do_input(html: str, id_campo: str) -> str:
    tag = re.search(rf'<input[^>]*\bid="{id_campo}"[^>]*>', html).group(0)
    achado = re.search(r'\bvalue="([^"]*)"', tag)
    return achado.group(1) if achado else ""


@pytest.mark.parametrize("campo", ["cnpj", "nome_fantasia"])
def test_editar_pj_campo_limpo_volta_vazio(client_pj, campo):
    criada = client_pj.post("/pessoas-juridicas/nova", data=_dados_pj_novo(), follow_redirects=False)
    pj_id = criada.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]

    resp = client_pj.post(
        f"/pessoas-juridicas/{pj_id}/editar", data={**_dados_pj_novo(), campo: ""}, follow_redirects=False
    )

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, campo) == ""


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_pj_preserva_page_size_no_retorno(client_pj):
    r = client_pj.post(
        "/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-RET-PS"}, follow_redirects=False
    )
    pj_id = r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0]

    resp = client_pj.get(f"/pessoas-juridicas/{pj_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_pj.post(
        f"/pessoas-juridicas/{pj_id}/editar",
        data={**_dados_pj_novo(), "ret_page": "1", "ret_page_size": "20"},
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


# ── CR10: erro de toggle sinalizado por X-Toast-Error (categoria D do Lote 3) ──


def test_desativar_pj_vinculada_mantem_linha_e_avisa_por_toast(client_pj, db_conn):
    from urllib.parse import unquote

    r = client_pj.post(
        "/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-VINC"}, follow_redirects=False
    )
    pj_id = int(r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0])
    db_conn.execute("UPDATE usuarios SET pj_ativa_id = ? WHERE id = 1", (pj_id,))
    db_conn.commit()

    resp = client_pj.post(f"/pessoas-juridicas/{pj_id}/desativar")
    assert resp.status_code == 200
    assert "Desvincule" in unquote(resp.headers["X-Toast-Error"])
    ativo = db_conn.execute("SELECT ativo FROM pessoas_juridicas WHERE id = ?", (pj_id,)).fetchone()["ativo"]
    assert ativo == 1


# ── BR6 categoria G: form HTML puro sinaliza erro via ?erro= no redirect 303 ──


def test_vincular_pj_inexistente_404(client_pj):
    resp = client_pj.post("/pessoas-juridicas/999999/vincular", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Pessoa jurídica não encontrada."}


def test_vincular_pj_inativa_pagina_destino_mostra_alert_error(client_pj, db_conn):
    r = client_pj.post(
        "/pessoas-juridicas/nova", data={**_dados_pj_novo(), "codigo": "PJ-INATIVA"}, follow_redirects=False
    )
    pj_id = int(r.headers["location"].split("/pessoas-juridicas/")[1].split("?")[0])
    db_conn.execute("UPDATE pessoas_juridicas SET ativo = 0 WHERE id = ?", (pj_id,))
    db_conn.commit()

    resp = client_pj.post(f"/pessoas-juridicas/{pj_id}/vincular", follow_redirects=True)
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert "Não é possível vincular uma pessoa jurídica inativa." in resp.text


def test_logomarca_remover_pj_inexistente_404(client_pj):
    resp = client_pj.post("/pessoas-juridicas/999999/logomarca/remover", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Pessoa jurídica não encontrada."}


# Item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado.
def test_post_nova_pj_com_erro_devolve_o_enviado(client_autenticado):
    dados = {
        "cnpj": "123",
        "nome_fantasia": "Clinica Digitada",
        "email": "digitado@teste.com",
        "cep": "01000-000",
        "logradouro": "Rua Digitada",
        "numero": "42",
        "complemento": "Sala Digitada",
        "bairro": "Bairro Digitado",
        "cidade": "Cidade Digitada",
        "estado": "MG",
    }

    resp = client_autenticado.post("/pessoas-juridicas/nova", data=dados)

    assert resp.status_code == 422
    for campo, valor in dados.items():
        if campo != "estado":
            assert f'value="{valor}"' in resp.text, campo
    assert re.search(r'value="MG"\s+selected', resp.text)
