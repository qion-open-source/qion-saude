import re

import pytest

from app.dependencies import criar_cookie_sessao
from app.settings import settings
from tests.conftest import consentir_whatsapp, criar_usuario_com_papel


def _seed_template_convite(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-convite', 'tpl_convite', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, voce foi convidado"}]', 'enviar_convite')
        """
    )
    conn.commit()


def _seed_template_codigo_nova_senha(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-cod-nova-senha', 'tpl_cod_nova_senha', 'pt_BR', 'AUTHENTICATION', 'APPROVED',
                '[{"type": "BODY", "text": "Seu codigo e {{1}}"},
                  {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Copiar codigo",
                   "url": "https://q.example/{{1}}"}]}]', 'enviar_nova_senha')
        """
    )
    conn.commit()


def test_listar_usuarios_administrador_200(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/")
    assert resp.status_code == 200


def test_listar_usuarios_profissional_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/usuarios/")
    assert resp.status_code == 403


def test_listar_usuarios_colaborador_200(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/usuarios/")
    assert resp.status_code == 200


def test_ver_link_na_listagem_inclui_ret_context(client_autenticado):
    # client_autenticado já depende de db_conn_com_dados (tests/conftest.py), que semeia
    # o usuário administrador id=1 -- a listagem sempre tem essa linha.
    resp = client_autenticado.get("/identity/usuarios/?page_size=20")
    assert resp.status_code == 200
    assert "?ret_page=1" in resp.text
    assert "ret_page_size=20" in resp.text


def test_get_detalhes_com_ret_context_preenche_back_url(client_autenticado):
    usuario_id = 1  # administrador semeado por db_conn_com_dados (tests/conftest.py)
    resp = client_autenticado.get(f"/identity/usuarios/{usuario_id}?ret_page=2&ret_q=ana&ret_page_size=20")
    assert resp.status_code == 200
    assert "page=2" in resp.text
    assert "page_size=20" in resp.text
    assert "q=ana" in resp.text
    assert f"usuario-row-{usuario_id}" in resp.text


def test_get_detalhes_sem_ret_context_mantem_comportamento_atual(client_autenticado):
    usuario_id = 1  # administrador semeado por db_conn_com_dados (tests/conftest.py)
    resp = client_autenticado.get(f"/identity/usuarios/{usuario_id}")
    assert resp.status_code == 200
    # a string exata abaixo só bate se "?_anchor=" for o primeiro (e único) param -- garante que
    # nenhum ret_page/page_size/q foi inserido antes dele quando ret_page está ausente.
    assert f'href="/identity/usuarios/?_anchor=usuario-row-{usuario_id}"' in resp.text


def test_post_convite_cria_convite_pendente(client_autenticado):
    resp = client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "convidado@teste.com", "papel": "profissional"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/usuarios/convites?ok=1"
    resp2 = client_autenticado.get("/identity/usuarios/convites")
    assert "convidado@teste.com" in resp2.text


def test_post_convite_papel_invalido_422(client_autenticado):
    resp = client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "convidado2@teste.com", "papel": "administrador"},
    )
    assert resp.status_code == 422


def test_get_convites_200_lista_link_com_token(client_autenticado):
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "linkado@teste.com", "papel": "colaborador"},
    )
    resp = client_autenticado.get("/identity/usuarios/convites")
    assert resp.status_code == 200
    assert "linkado@teste.com" in resp.text
    assert "http://testserver/identity/aceitar-convite/" in resp.text


def test_get_convites_mensagem_usa_nome_da_marca(client_autenticado, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "marca@teste.com", "papel": "colaborador"},
    )
    resp = client_autenticado.get("/identity/usuarios/convites")
    assert "criar seu acesso no Clínica Exemplo." in resp.text
    assert "acesso no QiON" not in resp.text


def test_get_convites_link_usa_https_quando_secure_cookies(client_autenticado, monkeypatch):
    import app.routers.identity_usuarios as identity_usuarios_router

    monkeypatch.setattr(identity_usuarios_router.settings, "secure_cookies", True)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "seguro@teste.com", "papel": "colaborador"},
    )
    resp = client_autenticado.get("/identity/usuarios/convites")
    assert resp.status_code == 200
    assert "https://testserver/identity/aceitar-convite/" in resp.text


def test_post_revogar_convite_redireciona_para_convites(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "revogar@teste.com", "papel": "profissional"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'revogar@teste.com'"
    ).fetchone()["id"]
    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/revogar", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/identity/usuarios/convites?ok=1"


def test_post_revogar_convite_inexistente_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/identity/usuarios/convites/999999/revogar", follow_redirects=False)
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Convite não encontrado."}


def test_post_revogar_convite_inexistente_mostra_pagina_do_sistema(client_autenticado, db_conn_com_dados):
    navegacao = {"sec-fetch-mode": "navigate", "accept": "text/html"}
    resp = client_autenticado.post("/identity/usuarios/convites/999999/revogar", headers=navegacao)
    assert resp.status_code == 404
    assert "Convite não encontrado." in resp.text


def test_post_convite_com_telefone_valido_grava_normalizado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "comtel@teste.com", "papel": "profissional", "telefone": "11999998888"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT telefone FROM convites_usuario WHERE email = 'comtel@teste.com'").fetchone()
    assert row["telefone"] == "+5511999998888"


def test_post_convite_com_telefone_invalido_422_nao_grava(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "telinvalido@teste.com", "papel": "profissional", "telefone": "123"},
    )
    assert resp.status_code == 422
    row = db_conn_com_dados.execute("SELECT id FROM convites_usuario WHERE email = 'telinvalido@teste.com'").fetchone()
    assert row is None


# ── POST /convites/{id}/enviar-whatsapp ─────────────────────────────────────


def test_post_enviar_convite_whatsapp_sucesso_200(client_autenticado, db_conn_com_dados, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "envwapp@teste.com", "papel": "profissional", "telefone": "11999997777"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'envwapp@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/enviar-whatsapp")

    assert resp.status_code == 200
    assert resp.json() == {"enviado": True}
    fila = db_conn_com_dados.execute("SELECT tipo, finalidade, numero_destino, pessoa_id FROM mensagem_fila").fetchone()
    assert fila["tipo"] == "template"
    assert fila["finalidade"] == "enviar_convite"
    assert fila["numero_destino"] == "+5511999997777"
    assert fila["pessoa_id"] is None


def test_post_enviar_convite_whatsapp_grava_na_fila_com_commit(client_autenticado, db_conn_com_dados, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://clinica.example")
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "commitwapp@teste.com", "papel": "profissional", "telefone": "11999993333"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'commitwapp@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/enviar-whatsapp")

    assert resp.status_code == 200
    assert not db_conn_com_dados.in_transaction
    db_conn_com_dados.rollback()
    total = db_conn_com_dados.execute(
        "SELECT COUNT(*) AS n FROM mensagem_fila WHERE finalidade = 'enviar_convite'"
    ).fetchone()["n"]
    assert total == 1


def test_post_enviar_convite_whatsapp_sem_template_422(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "semtpl@teste.com", "papel": "profissional", "telefone": "11999996666"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'semtpl@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/enviar-whatsapp")

    assert resp.status_code == 422
    assert "modelo" in resp.json()["erro"]


def test_post_enviar_convite_whatsapp_sem_telefone_422(client_autenticado, db_conn_com_dados):
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "semtel3@teste.com", "papel": "profissional"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'semtel3@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/enviar-whatsapp")

    assert resp.status_code == 422
    assert "telefone" in resp.json()["erro"]


def test_post_enviar_convite_whatsapp_inexistente_404(client_autenticado):
    resp = client_autenticado.post("/identity/usuarios/convites/999999/enviar-whatsapp")
    assert resp.status_code == 404


# ── Botão "Enviar via WhatsApp" na listagem ─────────────────────────────────


def test_botao_whatsapp_visivel_com_template_e_telefone(client_autenticado, db_conn_com_dados):
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "botaovisivel@teste.com", "papel": "profissional", "telefone": "11999994444"},
    )
    convite_id = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'botaovisivel@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.get("/identity/usuarios/convites")

    assert resp.status_code == 200
    assert f'data-convite-id="{convite_id}"' in resp.text
    assert "Enviar via WhatsApp" in resp.text
    assert "Copiar mensagem" in resp.text


def test_botao_whatsapp_ausente_sem_template(client_autenticado, db_conn_com_dados):
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "semtplbotao@teste.com", "papel": "profissional", "telefone": "11999993333"},
    )
    resp = client_autenticado.get("/identity/usuarios/convites")
    assert resp.status_code == 200
    assert "Enviar via WhatsApp" not in resp.text
    assert "Copiar mensagem" in resp.text


def test_botao_whatsapp_ausente_para_convite_sem_telefone(client_autenticado, db_conn_com_dados):
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "semtelbotao@teste.com", "papel": "profissional"},
    )
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "comtelbotao@teste.com", "papel": "profissional", "telefone": "11999992222"},
    )
    convite_sem = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'semtelbotao@teste.com'"
    ).fetchone()["id"]
    convite_com = db_conn_com_dados.execute(
        "SELECT id FROM convites_usuario WHERE email = 'comtelbotao@teste.com'"
    ).fetchone()["id"]

    resp = client_autenticado.get("/identity/usuarios/convites")

    assert resp.status_code == 200
    assert f'data-convite-id="{convite_sem}"' not in resp.text
    assert f'data-convite-id="{convite_com}"' in resp.text
    assert "Copiar mensagem" in resp.text


def test_post_enviar_convite_whatsapp_profissional_403(client_autenticado, db_conn_com_dados):
    _seed_template_convite(db_conn_com_dados)
    client_autenticado.post(
        "/identity/usuarios/convite",
        data={"email": "rbac@teste.com", "papel": "profissional", "telefone": "11999995555"},
    )
    convite_id = db_conn_com_dados.execute("SELECT id FROM convites_usuario WHERE email = 'rbac@teste.com'").fetchone()[
        "id"
    ]
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "profguarda@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.post(f"/identity/usuarios/convites/{convite_id}/enviar-whatsapp")

    assert resp.status_code == 403


def test_index_usuarios_nao_contem_form_convite(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/")
    assert "Convidar usuário" not in resp.text
    assert 'action="/identity/usuarios/convite"' not in resp.text


def test_desativar_e_ativar_usuario_via_htmx(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof3@teste.com")
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/desativar")
    assert resp.status_code == 200
    assert "usuario-row-" in resp.text
    row = db_conn_com_dados.execute("SELECT ativo FROM usuarios WHERE id = ?", (prof_id,)).fetchone()
    assert row["ativo"] == 0

    resp2 = client_autenticado.post(f"/identity/usuarios/{prof_id}/ativar")
    assert resp2.status_code == 200
    row2 = db_conn_com_dados.execute("SELECT ativo FROM usuarios WHERE id = ?", (prof_id,)).fetchone()
    assert row2["ativo"] == 1


def test_transferir_administrador_get_confirmacao_200(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof4@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}/transferir-administrador")
    assert resp.status_code == 200


def test_transferir_administrador_colaborador_403(client_autenticado, db_conn_com_dados):
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab2@teste.com")
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof5@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/transferir-administrador")
    assert resp.status_code == 403


def test_transferir_administrador_troca_papeis(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof6@teste.com")
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/transferir-administrador", follow_redirects=False)
    assert resp.status_code == 303
    atual = db_conn_com_dados.execute("SELECT papel FROM usuarios WHERE id = 1").fetchone()
    alvo = db_conn_com_dados.execute("SELECT papel FROM usuarios WHERE id = ?", (prof_id,)).fetchone()
    assert atual["papel"] == "colaborador"
    assert alvo["papel"] == "administrador"


def test_get_post_profissional_terceiro(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof7@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}/profissional")
    assert resp.status_code == 200
    assert 'class="required" for="ocupacao"' in resp.text
    assert 'class="required" for="especialidade"' in resp.text
    assert 'class="required" for="identidade"' in resp.text
    assert 'class="required" for="percentual_comissao"' in resp.text
    resp2 = client_autenticado.post(
        f"/identity/usuarios/{prof_id}/profissional",
        data={
            "ocupacao": "Fisioterapeuta",
            "especialidade": "Ortopedia",
            "identidade": "CREFITO 123",
            "percentual_comissao": "15.5",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT ocupacao, percentual_comissao FROM profissional WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert row["ocupacao"] == "Fisioterapeuta"
    assert row["percentual_comissao"] == 15.5


def test_get_profissional_terceiro_colaborador_campo_somente_leitura(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof10@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab3@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}/profissional")
    assert resp.status_code == 200
    assert 'class="required" for="percentual_comissao"' not in resp.text
    assert 'id="percentual_comissao" disabled' in resp.text or "disabled>" in resp.text
    assert 'name="percentual_comissao"' not in resp.text


def test_post_profissional_terceiro_colaborador_nao_altera_percentual(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof11@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab4@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.post(
        f"/identity/usuarios/{prof_id}/profissional",
        data={
            "ocupacao": "Fisioterapeuta",
            "especialidade": "Ortopedia",
            "identidade": "CREFITO 456",
            "percentual_comissao": "99",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT percentual_comissao FROM profissional WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert row["percentual_comissao"] == 0


def test_post_profissional_terceiro_auditoria_ator_e_administrador(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof12@teste.com")
    client_autenticado.post(
        f"/identity/usuarios/{prof_id}/profissional",
        data={
            "ocupacao": "Fisioterapeuta",
            "especialidade": "Ortopedia",
            "identidade": "CREFITO 789",
            "percentual_comissao": "20",
        },
    )
    log = db_conn_com_dados.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'profissional' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert log["acao"] == "CREATE"
    assert log["usuario_id"] == 1


def test_post_profissional_terceiro_campo_ausente_retorna_422_preserva_valores(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof9@teste.com")
    resp = client_autenticado.post(
        f"/identity/usuarios/{prof_id}/profissional",
        data={"ocupacao": "Fisioterapeuta", "especialidade": "Ortopedia", "identidade": ""},
    )
    assert resp.status_code == 422
    assert "Registro profissional" in resp.text
    assert 'value="Fisioterapeuta"' in resp.text
    assert 'value="Ortopedia"' in resp.text
    row = db_conn_com_dados.execute("SELECT identidade FROM profissional WHERE usuario_id = ?", (prof_id,)).fetchone()
    assert row is None


# ── /identity/horarios com alvo_usuario_id ────────────────────────────────────


def test_horarios_administrador_ve_horarios_de_terceiro(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof8@teste.com")
    resp = client_autenticado.get(f"/identity/horarios?alvo_usuario_id={prof_id}")
    assert resp.status_code == 200
    assert "Prof" in resp.text or "profissional" in resp.text.lower()


def test_horarios_profissional_ignora_alvo_usuario_id_de_outro(client_autenticado, db_conn_com_dados):
    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono9@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro9@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    resp = client_autenticado.get(f"/identity/horarios?alvo_usuario_id={outro_id}")
    assert resp.status_code == 200
    assert "Horários de Atendimento</h1>" in resp.text or "<h1>Horários de Atendimento" in resp.text


# ── aceitar-convite (rota pública, sem sessão) ─────────────────────────────────


def test_fluxo_aceitar_convite_publico(client, db_conn):
    from app.services import identity_usuarios as svc_usuarios

    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'admin@x.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'admin@x.com', 'x', 'administrador')"
    )
    db_conn.commit()
    token = svc_usuarios.convidar("convidado@x.com", "profissional", 1, db_conn)

    resp_get = client.get(f"/identity/aceitar-convite/{token}")
    assert resp_get.status_code == 200
    assert "convidado@x.com" in resp_get.text

    resp_post = client.post(
        f"/identity/aceitar-convite/{token}",
        data={
            "cpf": "52998224725",
            "nome_completo": "Novo Convidado",
            "telefone": "11999999999",
            "senha": "senha1234",
            "senha_confirm": "senha1234",
        },
        follow_redirects=False,
    )
    assert resp_post.status_code == 303
    row = db_conn.execute("SELECT papel FROM usuarios WHERE email = 'convidado@x.com'").fetchone()
    assert row["papel"] == "profissional"


def test_aceitar_convite_token_invalido_retorna_410(client):
    resp = client.get("/identity/aceitar-convite/token-que-nao-existe")
    assert resp.status_code == 410


def test_index_usuarios_nao_contem_botoes_removidos_e_contem_ver(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/usuarios/")
    assert "Dados profissionais" not in resp.text
    assert "Horários</a>" not in resp.text
    assert "Tornar administrador</a>" not in resp.text
    assert ">Ver<" in resp.text


def test_get_detalhes_usuario_administrador_200(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/usuarios/1")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_get_detalhes_usuario_colaborador_200(client_autenticado, db_conn_com_dados):
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-det@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.get("/identity/usuarios/1")
    assert resp.status_code == 200


def test_get_detalhes_usuario_profissional_403(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-det@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.get("/identity/usuarios/1")
    assert resp.status_code == 403


def test_get_detalhes_usuario_inativo_oculta_botoes_de_acao(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "inativo-det@teste.com")
    db_conn_com_dados.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (prof_id,))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")
    assert resp.status_code == 200
    assert "Gerar nova senha" not in resp.text
    assert "Dados Profissionais" not in resp.text


def test_get_detalhes_tornar_administrador_ausente_quando_alvo_ja_admin(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/usuarios/1")
    assert resp.status_code == 200
    assert "Tornar Administrador" not in resp.text


def test_get_detalhes_tornar_administrador_ausente_para_viewer_nao_admin(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-alvo@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-viewer@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")
    assert resp.status_code == 200
    assert "Tornar Administrador" not in resp.text


def test_get_detalhes_tornar_administrador_presente_para_admin_com_alvo_nao_admin(
    client_autenticado, db_conn_com_dados
):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-alvo2@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")
    assert resp.status_code == 200
    assert "Tornar Administrador" in resp.text


# ── trocar papel (profissional ↔ colaborador) ────────────────────────────────


def _papel(conn, usuario_id) -> str:
    return conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()["papel"]


def test_get_detalhes_admin_ve_tornar_colaborador_para_profissional(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca1@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")
    assert resp.status_code == 200
    assert f'href="/identity/usuarios/{prof_id}/trocar-papel"' in resp.text
    assert "Tornar Colaborador" in resp.text
    assert "Tornar Profissional" not in resp.text


def test_get_detalhes_admin_ve_tornar_profissional_para_colaborador(client_autenticado, db_conn_com_dados):
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "troca2@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{colab_id}")
    assert resp.status_code == 200
    assert "Tornar Profissional" in resp.text
    assert "Tornar Colaborador" not in resp.text


def test_get_detalhes_trocar_papel_ausente_quando_alvo_e_admin(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/usuarios/1")
    assert resp.status_code == 200
    assert "trocar-papel" not in resp.text


def test_get_detalhes_trocar_papel_ausente_para_viewer_colaborador(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca3@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "troca-viewer@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")
    assert resp.status_code == 200
    assert "trocar-papel" not in resp.text


def test_trocar_papel_get_confirmacao_200(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca4@teste.com")
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}/trocar-papel")
    assert resp.status_code == 200
    assert 'name="papel" value="colaborador"' in resp.text
    assert "Confirmar troca" in resp.text


def test_trocar_papel_get_alvo_admin_400(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/identity/usuarios/1/trocar-papel")
    assert resp.status_code == 400


def test_trocar_papel_get_colaborador_403(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca5@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "troca6@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}/trocar-papel")
    assert resp.status_code == 403


def test_trocar_papel_post_colaborador_403(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca7@teste.com")
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "troca8@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colab_id))
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/trocar-papel", data={"papel": "colaborador"})
    assert resp.status_code == 403
    assert _papel(db_conn_com_dados, prof_id) == "profissional"


def test_trocar_papel_post_profissional_403(client_autenticado, db_conn_com_dados):
    colab_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "troca9@teste.com")
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca10@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp = client_autenticado.post(f"/identity/usuarios/{colab_id}/trocar-papel", data={"papel": "profissional"})
    assert resp.status_code == 403
    assert _papel(db_conn_com_dados, colab_id) == "colaborador"


def test_trocar_papel_post_admin_troca_e_redireciona(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "troca11@teste.com")
    resp = client_autenticado.post(
        f"/identity/usuarios/{prof_id}/trocar-papel", data={"papel": "colaborador"}, follow_redirects=False
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/identity/usuarios/{prof_id}?ok=papel"
    assert _papel(db_conn_com_dados, prof_id) == "colaborador"
    detalhe = client_autenticado.get(resp.headers["location"])
    assert "Papel alterado com sucesso." in detalhe.text


def test_trocar_papel_post_alvo_admin_400(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/identity/usuarios/1/trocar-papel", data={"papel": "colaborador"})
    assert resp.status_code == 400
    assert _papel(db_conn_com_dados, 1) == "administrador"


def test_post_enviar_codigo_verificacao_sucesso_200(client_autenticado, db_conn_com_dados):
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "codverif@teste.com")
    db_conn_com_dados.execute(
        "UPDATE pessoas SET telefone = '+5511999991111' WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (prof_id,),
    )
    consentir_whatsapp(db_conn_com_dados)

    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/enviar-codigo-verificacao")

    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["enviado"] is True
    assert corpo.get("canal") == "whatsapp"
    assert "por WhatsApp" in corpo.get("mensagem", "")
    cod = db_conn_com_dados.execute(
        "SELECT finalidade FROM codigos_verificacao_whatsapp WHERE usuario_id = ?", (prof_id,)
    ).fetchone()
    assert cod["finalidade"] == "enviar_nova_senha"


def test_post_enviar_codigo_verificacao_inexistente_404(client_autenticado, db_conn_com_dados):
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    resp = client_autenticado.post("/identity/usuarios/999999/enviar-codigo-verificacao")
    assert resp.status_code == 404


def test_post_enviar_codigo_verificacao_sem_template_422(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "semtplcodverif@teste.com")
    db_conn_com_dados.execute(
        "UPDATE pessoas SET telefone = '+5511999992222' WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (prof_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/enviar-codigo-verificacao")
    assert resp.status_code == 422


def test_post_enviar_codigo_verificacao_sem_telefone_422(client_autenticado, db_conn_com_dados):
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "semtelcodverif@teste.com")
    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/enviar-codigo-verificacao")
    assert resp.status_code == 422


def test_post_enviar_codigo_verificacao_profissional_403(client_autenticado, db_conn_com_dados):
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "rbaccodverif@teste.com")
    db_conn_com_dados.execute(
        "UPDATE pessoas SET telefone = '+5511999993333' WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (prof_id,),
    )
    db_conn_com_dados.commit()
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "guardacodverif@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.post(f"/identity/usuarios/{prof_id}/enviar-codigo-verificacao")

    assert resp.status_code == 403


# ── Botão "Enviar código de verificação" na tela de detalhes ────────────────


def test_botao_codigo_verificacao_visivel_com_template_e_telefone(client_autenticado, db_conn_com_dados):
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "botaocred@teste.com")
    db_conn_com_dados.execute(
        "UPDATE pessoas SET telefone = '+5511999988887' WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (prof_id,),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")

    assert resp.status_code == 200
    assert "Enviar código de verificação" in resp.text


def test_botao_codigo_verificacao_visivel_mesmo_sem_template(client_autenticado, db_conn_com_dados):
    # Decisão 17 (fallback de e-mail): o botão não depende mais de template WhatsApp
    # aprovado — todo usuário ativo tem pelo menos o e-mail como canal tentável.
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "semtplcred@teste.com")
    db_conn_com_dados.execute(
        "UPDATE pessoas SET telefone = '+5511999988886' WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (prof_id,),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")

    assert resp.status_code == 200
    assert "Enviar código de verificação" in resp.text


def test_botao_codigo_verificacao_visivel_mesmo_sem_telefone(client_autenticado, db_conn_com_dados):
    # Decisão 17 (fallback de e-mail): o botão não depende mais de telefone cadastrado.
    _seed_template_codigo_nova_senha(db_conn_com_dados)
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "semtelcred@teste.com")

    resp = client_autenticado.get(f"/identity/usuarios/{prof_id}")

    assert resp.status_code == 200
    assert "Enviar código de verificação" in resp.text


def test_aceitar_convite_cpf_duplicado_retorna_422(client, db_conn):
    from app.services import identity_usuarios as svc_usuarios

    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'admin2@x.com')")
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'admin2@x.com', 'x', 'administrador')"
    )
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11144477735', 'paciente2@x.com')"
    )
    db_conn.commit()
    token = svc_usuarios.convidar("convidado2@x.com", "profissional", 1, db_conn)

    resp = client.post(
        f"/identity/aceitar-convite/{token}",
        data={
            "cpf": "111.444.777-35",
            "nome_completo": "Outro Convidado",
            "telefone": "11999999999",
            "senha": "senha1234",
            "senha_confirm": "senha1234",
        },
    )
    assert resp.status_code == 422
    assert "CPF" in resp.text
    convite = db_conn.execute("SELECT usado_em FROM convites_usuario WHERE token = ?", (token,)).fetchone()
    assert convite["usado_em"] is None


# ── Auditoria ──────────────────────────────────────────────────────────────


def test_auditoria_administrador_200(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria")
    assert resp.status_code == 200


def test_auditoria_colaborador_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-audit@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/usuarios/auditoria")
    assert resp.status_code == 403


def test_auditoria_profissional_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-audit@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/identity/usuarios/auditoria")
    assert resp.status_code == 403


def test_auditoria_tem_botao_limpar_filtros(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria")
    assert (
        'data-clear="#filtro-usuario-busca, #filtro-usuario-id, #filtro-entidade, #filtro-acao, '
        '#filtro-origem, #filtro-data-inicio, #filtro-data-fim"' in resp.text
    )
    assert 'aria-label="Limpar filtros"' in resp.text


def test_auditoria_buscar_usuario_q_vazio_sem_resultados(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar-usuario")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_auditoria_buscar_usuario_q_curto_sem_resultados(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar-usuario?q=a")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_auditoria_buscar_usuario_q_valido_retorna_resultado(client_autenticado, db_conn_com_dados):
    row = db_conn_com_dados.execute(
        "SELECT u.id, p.nome_completo FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id LIMIT 1"
    ).fetchone()
    termo = row["nome_completo"][:3]
    resp = client_autenticado.get(f"/identity/usuarios/auditoria/buscar-usuario?q={termo}")
    assert resp.status_code == 200
    assert f'data-id="{row["id"]}"' in resp.text
    assert row["nome_completo"] in resp.text


def test_auditoria_index_usuario_id_filtro_preenche_nome(client_autenticado, db_conn_com_dados):
    row = db_conn_com_dados.execute(
        "SELECT u.id, p.nome_completo FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id LIMIT 1"
    ).fetchone()
    resp = client_autenticado.get(f"/identity/usuarios/auditoria?usuario_id_filtro={row['id']}")
    assert resp.status_code == 200
    assert 'id="filtro-usuario-busca" autocomplete="off"' in resp.text
    assert f'value="{row["nome_completo"]}"' in resp.text


def test_auditoria_buscar_retorna_partial(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar")
    assert resp.status_code == 200


def test_auditoria_lista_registro_apos_acao_de_negocio(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/servicos/novo",
        data={"codigo": "AUD1", "descricao": "Serviço Auditado"},
    )
    assert resp.status_code in (200, 303)
    resp = client_autenticado.get("/identity/usuarios/auditoria")
    assert resp.status_code == 200
    assert "servicos" in resp.text


def test_auditoria_filtro_por_entidade(client_autenticado, db_conn_com_dados):
    client_autenticado.post("/servicos/novo", data={"codigo": "AUD2", "descricao": "Serviço 2"})
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar?entidade=servicos")
    assert resp.status_code == 200
    assert "servicos" in resp.text
    resp_vazio = client_autenticado.get("/identity/usuarios/auditoria/buscar?entidade=prontuarios")
    assert "Nenhum registro" in resp_vazio.text


# ── Regressão: filtro "Usuário" vazio ("Todos") não deve gerar 422 ───────────


def test_auditoria_buscar_usuario_id_filtro_vazio_200(client_autenticado):
    resp = client_autenticado.get(
        "/identity/usuarios/auditoria/buscar?usuario_id_filtro=&page=1&entidade=&acao=&origem=&data_inicio=&data_fim="
    )
    assert resp.status_code == 200


def test_auditoria_buscar_usuario_id_filtro_valido_filtra(client_autenticado, db_conn_com_dados):
    client_autenticado.post("/servicos/novo", data={"codigo": "AUD3", "descricao": "Serviço 3"})
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar?usuario_id_filtro=1")
    assert resp.status_code == 200
    assert "servicos" in resp.text
    resp_outro = client_autenticado.get("/identity/usuarios/auditoria/buscar?usuario_id_filtro=9999")
    assert resp_outro.status_code == 200
    assert "Nenhum registro" in resp_outro.text


def test_auditoria_buscar_usuario_id_filtro_nao_numerico_tratado_como_todos(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar?usuario_id_filtro=abc")
    assert resp.status_code == 200


def test_auditoria_index_usuario_id_filtro_vazio_200(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/auditoria?usuario_id_filtro=")
    assert resp.status_code == 200


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_usuarios_sem_page_size_usa_default_5(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_usuarios_page_size_valido_e_respeitado(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_usuarios_page_size_invalido_cai_no_default(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_auditoria_buscar_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    client_autenticado.post("/servicos/novo", data={"codigo": "PS-AUD1", "descricao": "Servico PS"})
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_auditoria_buscar_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    client_autenticado.post("/servicos/novo", data={"codigo": "PS-AUD2", "descricao": "Servico PS2"})
    resp = client_autenticado.get("/identity/usuarios/auditoria/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


# ── convite ligado a pessoa já cadastrada (item 3.3) ─────────────────────────


def _convidar_pessoa_2(client, email="ligado@teste.com", **extra):
    dados = {"email": email, "papel": "colaborador", "pessoa_id": "2", "q": "Paciente Teste", **extra}
    return client.post("/identity/usuarios/convite", data=dados, follow_redirects=False)


def test_post_convite_com_pessoa_id_liga_convite(client_autenticado, db_conn_com_dados):
    resp = _convidar_pessoa_2(client_autenticado)
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT pessoa_id FROM convites_usuario").fetchone()
    assert row["pessoa_id"] == 2


def test_tela_convites_mostra_cadastro_ligado(client_autenticado, db_conn_com_dados):
    _convidar_pessoa_2(client_autenticado)
    resp = client_autenticado.get("/identity/usuarios/convites")
    assert "Cadastro: Paciente Teste" in resp.text


def test_post_convite_com_erro_preserva_pessoa_escolhida(client_autenticado, db_conn_com_dados):
    resp = _convidar_pessoa_2(client_autenticado, telefone="123")
    assert resp.status_code == 422
    assert 'name="pessoa_id" id="pessoa-existente-id" value="2"' in resp.text
    assert 'value="Paciente Teste"' in resp.text


@pytest.mark.parametrize(("pessoa_id", "busca"), [("", "Maria Digitada"), ("2", "Paciente Teste - 111")])
def test_post_convite_com_erro_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados, pessoa_id, busca):
    resp = _convidar_pessoa_2(client_autenticado, pessoa_id=pessoa_id, q=busca, telefone="123")

    assert resp.status_code == 422
    assert re.search(rf'name="q"\s+value="{busca}"', resp.text)
    assert f'name="pessoa_id" id="pessoa-existente-id" value="{pessoa_id}"' in resp.text


def test_tela_aceitar_convite_ligado_avisa_sem_mostrar_dados_da_pessoa(client_autenticado, db_conn_com_dados):
    _convidar_pessoa_2(client_autenticado)
    token = db_conn_com_dados.execute("SELECT token FROM convites_usuario").fetchone()["token"]
    resp = client_autenticado.get(f"/identity/aceitar-convite/{token}")
    assert "Seu acesso será ligado ao cadastro que a clínica já tem." in resp.text
    for dado in ("Paciente Teste", "11111111111", "pac@teste.com"):
        assert dado not in resp.text


# ── texto da busca x pessoa escolhida (item 3.7) ─────────────────────────────

_MSG_BUSCA_DIVERGENTE = "O texto do campo não confere com o cadastro escolhido. Escolha a pessoa de novo."


def _total_convites(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM convites_usuario").fetchone()[0]


@pytest.mark.parametrize("busca", ["Administrador Teste", ""])
def test_post_convite_com_busca_que_nao_confere_nao_grava(client_autenticado, db_conn_com_dados, busca):
    resp = _convidar_pessoa_2(client_autenticado, q=busca, telefone="(11) 98888-7777")

    assert resp.status_code == 422
    assert _total_convites(db_conn_com_dados) == 0
    assert _MSG_BUSCA_DIVERGENTE in resp.text
    assert 'name="pessoa_id" id="pessoa-existente-id" value=""' in resp.text
    assert re.search(rf'name="q"\s+value="{busca}"', resp.text)
    assert 'value="ligado@teste.com"' in resp.text
    assert 'value="colaborador" selected' in resp.text
    assert "98888-7777" in resp.text


def test_post_convite_sem_pessoa_id_ignora_texto_da_busca(client_autenticado, db_conn_com_dados):
    resp = _convidar_pessoa_2(client_autenticado, pessoa_id="", q="Qualquer Texto")

    assert resp.status_code == 303
    assert db_conn_com_dados.execute("SELECT pessoa_id FROM convites_usuario").fetchone()["pessoa_id"] is None


# ── item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado ──


def test_profissional_terceiro_com_erro_devolve_o_percentual_limpo(client_autenticado, db_conn_com_dados):
    prof_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-volta@teste.com")
    db_conn_com_dados.execute(
        "INSERT INTO profissional (usuario_id, ocupacao, especialidade, identidade, percentual_comissao)"
        " VALUES (?, 'A', 'B', 'C', 25)",
        (prof_id,),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/identity/usuarios/{prof_id}/profissional",
        data={"ocupacao": "X", "especialidade": "Y", "identidade": "", "percentual_comissao": ""},
    )

    assert resp.status_code == 422
    assert re.search(r'name="percentual_comissao"[^>]*\svalue=""', resp.text)


def test_aceitar_convite_com_erro_devolve_o_enviado(client, db_conn_com_dados):
    from app.services import identity_usuarios as svc_usuarios

    token = svc_usuarios.convidar("conv@x.com", "profissional", 1, db_conn_com_dados)

    resp = client.post(
        f"/identity/aceitar-convite/{token}",
        data={
            "cpf": "123",
            "nome_completo": "Nome Digitado",
            "telefone": "11999999999",
            "senha": "senha1234",
            "senha_confirm": "senha1234",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    for digitado in ('value="Nome Digitado"', 'value="123"', 'value="11999999999"'):
        assert digitado in resp.text
    assert "senha1234" not in resp.text


_CSV_PROFISSIONAIS = (
    "usuario_id_legado;nome_completo;email;cpf\n10;Ana Souza;ana.imp@teste.com;\n11;Admin;prof@teste.com;\n"
)


def test_importar_profissionais_administrador_ve_a_tela(client_autenticado):
    resp = client_autenticado.get("/identity/usuarios/importar")

    assert resp.status_code == 200
    assert "Importar Profissionais" in resp.text
    assert "<code>usuario_id_legado</code>" in resp.text
    assert "Enviar código de verificação" in resp.text


def test_importar_profissionais_colaborador_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    arquivo = {"arquivo": ("lista.csv", _CSV_PROFISSIONAIS.encode(), "text/csv")}

    assert client_autenticado.get("/identity/usuarios/importar").status_code == 403
    assert client_autenticado.post("/identity/usuarios/importar/analisar", files=arquivo).status_code == 403
    assert client_autenticado.post("/identity/usuarios/importar/confirmar", files=arquivo).status_code == 403


def test_lista_de_usuarios_mostra_importar_so_ao_administrador(client_autenticado, db_conn_com_dados):
    assert 'href="/identity/usuarios/importar"' in client_autenticado.get("/identity/usuarios/").text

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert 'href="/identity/usuarios/importar"' not in client_autenticado.get("/identity/usuarios/").text


def test_importar_profissionais_analisar_mostra_previa(client_autenticado, db_conn_com_dados):
    arquivo = {"arquivo": ("lista.csv", _CSV_PROFISSIONAIS.encode(), "text/csv")}

    resp = client_autenticado.post("/identity/usuarios/importar/analisar", files=arquivo)

    assert resp.status_code == 200
    assert "Já cadastrados (sem mudança)" in resp.text
    assert "Confirmar importação" in resp.text
    assert (
        db_conn_com_dados.execute("SELECT COUNT(*) FROM usuarios WHERE email = 'ana.imp@teste.com'").fetchone()[0] == 0
    )


def test_importar_profissionais_confirmar_cria_o_usuario(client_autenticado, db_conn_com_dados):
    arquivo = {"arquivo": ("lista.csv", _CSV_PROFISSIONAIS.encode(), "text/csv")}

    resp = client_autenticado.post("/identity/usuarios/importar/confirmar", files=arquivo)

    assert resp.status_code == 200
    assert "Importação concluída" in resp.text
    assert "Já cadastrados (sem mudança)" in resp.text
    criado = db_conn_com_dados.execute("SELECT papel, ativo FROM usuarios WHERE email = 'ana.imp@teste.com'").fetchone()
    assert tuple(criado) == ("profissional", 1)


def test_importar_profissionais_confirmar_recusa_extensao(client_autenticado, db_conn_com_dados):
    arquivo = {"arquivo": ("lista.txt", _CSV_PROFISSIONAIS.encode(), "text/plain")}

    resp = client_autenticado.post("/identity/usuarios/importar/confirmar", files=arquivo)

    assert resp.status_code == 200
    assert "Extensão inválida" in resp.text
    assert (
        db_conn_com_dados.execute("SELECT COUNT(*) FROM usuarios WHERE email = 'ana.imp@teste.com'").fetchone()[0] == 0
    )
