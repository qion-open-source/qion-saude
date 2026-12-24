import pytest


def _criar_agendamento(db):
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, '2026-12-15T09:00', '2026-12-15T09:30', 'em_atendimento')
        """
    )
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_listar_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/prontuarios/modelos/")
    assert resp.status_code == 403


# ── leitura de modelos liberada para profissional (autocomplete do editor) ─────


def _criar_modelo_pront(db, titulo="Modelo Compatibilidade", ativo=1, descricao="Desc modelo"):
    cur = db.execute(
        "INSERT INTO prontuario_modelos (titulo, descricao, conteudo, ativo) "
        "VALUES (?, ?, '<p>Conteudo do modelo.</p>', ?)",
        (titulo, descricao, ativo),
    )
    db.commit()
    return cur.lastrowid


def test_buscar_modelos_profissional_200_com_resultado(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    _criar_modelo_pront(db_conn_com_dados, titulo="Modelo Compatibilidade")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-busca@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get("/prontuarios/modelos/buscar", params={"q": "Compat"})
    assert resp.status_code == 200
    corpo = resp.json()
    assert len(corpo) == 1
    assert corpo[0]["titulo"] == "Modelo Compatibilidade"


def test_buscar_modelos_profissional_200_sem_resultado(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-busca2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get("/prontuarios/modelos/buscar", params={"q": "inexistente"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_conteudo_modelo_profissional_ativo_200(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_pront(db_conn_com_dados, titulo="Modelo Ativo", ativo=1)
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-conteudo@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/conteudo")
    assert resp.status_code == 200
    assert resp.json() == {"html": "<p>Conteudo do modelo.</p>"}


def test_conteudo_modelo_profissional_inativo_404(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_pront(db_conn_com_dados, titulo="Modelo Inativo", ativo=0)
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-conteudo2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/conteudo")
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Modelo de ficha não encontrado ou inativo."}


def test_buscar_e_conteudo_administrador_colaborador_sem_regressao(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_pront(db_conn_com_dados, titulo="Modelo Regressao")

    # client_autenticado já está logado como usuario_id=1, papel administrador
    resp = client_autenticado.get("/prontuarios/modelos/buscar", params={"q": "Regressao"})
    assert resp.status_code == 200
    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/conteudo")
    assert resp.status_code == 200

    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-regressao@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get("/prontuarios/modelos/buscar", params={"q": "Regressao"})
    assert resp.status_code == 200
    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/conteudo")
    assert resp.status_code == 200


# ── guarda de gestão de modelos preservada para profissional (sem regressão) ───


def test_buscar_lista_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao1@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/prontuarios/modelos/buscar-lista", params={"q": "x"})
    assert resp.status_code == 403


def test_novo_modelo_get_post_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/prontuarios/modelos/novo").status_code == 403
    assert client_autenticado.post("/prontuarios/modelos/novo", data={}).status_code == 403


def test_editar_toggle_modelo_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_pront(db_conn_com_dados, titulo="Modelo Gestao")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao3@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get(f"/prontuarios/modelos/{mid}/editar").status_code == 403
    assert client_autenticado.post(f"/prontuarios/modelos/{mid}/editar", data={}).status_code == 403
    assert client_autenticado.post(f"/prontuarios/modelos/{mid}/desativar").status_code == 403


def test_importar_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao4@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/prontuarios/modelos/importar").status_code == 403
    assert client_autenticado.post("/prontuarios/modelos/importar/analisar", data={}).status_code == 403
    assert client_autenticado.post("/prontuarios/modelos/importar/confirmar", data={}).status_code == 403


# ── checagem de dono (Lote 3) ───────────────────────────────────────────────


def _criar_prontuario_de(db, usuario_id: int) -> tuple[int, int]:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, 1, '2026-12-19T09:00', '2026-12-19T09:30', 'concluido')
        """,
        (usuario_id,),
    )
    ag_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    cur = db.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, ?, '<p>Nota clínica</p>', '2026-12-19')",
        (ag_id, usuario_id),
    )
    db.commit()
    return cur.lastrowid, ag_id


def test_visualizar_prontuario_profissional_nao_ve_de_outro(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro@teste.com")
    pr_id, _ = _criar_prontuario_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/prontuarios/{pr_id}")
    assert resp.status_code == 403


def test_visualizar_prontuario_administrador_ve_de_qualquer_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono2@teste.com")
    pr_id, _ = _criar_prontuario_de(db_conn_com_dados, dono_id)

    resp = client_autenticado.get(f"/prontuarios/{pr_id}")
    assert resp.status_code == 200


def test_editar_prontuario_administrador_nao_edita_de_outro_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono3@teste.com")
    pr_id, _ = _criar_prontuario_de(db_conn_com_dados, dono_id)

    resp = client_autenticado.get(f"/prontuarios/{pr_id}/editar")
    assert resp.status_code == 403


# ── gateway/novo — não colapsar 404 com 403 (Lote 3, correção do bug de produção) ──


def _criar_agendamento_de(db, usuario_id: int, status: str = "em_atendimento") -> int:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, 1, '2026-12-20T09:00', '2026-12-20T09:30', ?)
        """,
        (usuario_id, status),
    )
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def test_novo_ficha_administrador_agendamento_de_outro_retorna_403_nao_404(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro4@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")
    assert resp.status_code == 403
    assert "profissional responsável" in resp.text


def test_novo_ficha_agendamento_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/prontuarios/novo/999999")
    assert resp.status_code == 404


def test_gateway_administrador_sem_ficha_nao_redireciona(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro5@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}", follow_redirects=False)
    assert resp.status_code == 200
    assert "Nenhuma ficha registrada" in resp.text


def test_gateway_dono_sem_ficha_redireciona_para_novo(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro6@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/prontuarios/novo/{ag_id}"


def test_botao_novo_oculto_para_nao_dono(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro7@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)
    db_conn_com_dados.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, ?, '<p>Nota</p>', '2026-12-20')",
        (ag_id, outro_id),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    assert f"/prontuarios/novo/{ag_id}" not in resp.text


def test_botao_novo_visivel_para_dono(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro8@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)
    db_conn_com_dados.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, ?, '<p>Nota</p>', '2026-12-20')",
        (ag_id, outro_id),
    )
    db_conn_com_dados.commit()

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    assert f"/prontuarios/novo/{ag_id}" in resp.text


def test_criar_prontuario(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": "Paciente se queixou de dores."},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_criar_multiplos_prontuarios_permitido(client_autenticado, db_conn_com_dados):
    """Múltiplos prontuários por agendamento são permitidos desde a migration 027."""
    ag_id = _criar_agendamento(db_conn_com_dados)
    client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "1ª versão"}, follow_redirects=False)
    resp = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "2ª versão"}, follow_redirects=False)
    assert resp.status_code == 303


def test_criar_prontuario_com_acao_assinar_salva_e_assina(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": "Ficha nova assinada.", "acao": "assinar"},
        follow_redirects=False,
    )

    pr = db_conn_com_dados.execute("SELECT id, assinado FROM prontuarios WHERE agendamento_id = ?", (ag_id,)).fetchone()
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/prontuarios/{pr['id']}"
    assert pr["assinado"] == 1


def test_editor_ficha_nova_tem_salvar_e_assinar_no_cabecalho(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")

    assert resp.status_code == 200
    assert 'id="btn-salvar-header"' in resp.text
    assert 'id="btn-assinar-header"' in resp.text
    assert "Salvar e assinar" in resp.text
    assert 'id="modal-finalizar-pendente"' in resp.text


def test_modal_texto_pendente_empilha_botoes_com_principal_no_topo(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")

    assert resp.status_code == 200
    inicio = resp.text.index('id="modal-finalizar-pendente"')
    acoes = resp.text.index('class="modal-actions', inicio)
    modal = resp.text[inicio : resp.text.index("</div>", acoes)]
    assert 'class="modal-actions flex-col"' in modal
    assert "btn-secondary" not in modal
    assert "onclick" not in modal
    assert ">Cancelar</button>" in modal
    principal = modal.index('id="btn-finalizar-salvar-assinar"')
    assert principal < modal.index('id="btn-finalizar-salvar"') < modal.index(">Cancelar</button>")


def test_assinar_prontuario(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Conteúdo"}, follow_redirects=False)
    assert r.status_code == 303
    pr_id = r.headers["location"].split("/")[-2]
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/assinar", follow_redirects=False)
    assert resp.status_code == 303


def test_assinar_prontuario_ja_assinado(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Conteúdo"}, follow_redirects=False)
    assert r.status_code == 303
    pr_id = r.headers["location"].split("/")[-2]
    client_autenticado.post(f"/prontuarios/{pr_id}/assinar", follow_redirects=False)
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/assinar")
    assert resp.status_code == 409


def test_editar_com_acao_assinar(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Texto"}, follow_redirects=False)
    assert r.status_code == 303
    pr_id = r.headers["location"].split("/")[-2]
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": "Texto atualizado", "acao": "assinar"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"].rstrip("/") == f"/prontuarios/{pr_id}"


def test_editar_com_acao_assinar_ja_assinado(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Texto"}, follow_redirects=False)
    assert r.status_code == 303
    pr_id = r.headers["location"].split("/")[-2]
    client_autenticado.post(f"/prontuarios/{pr_id}/assinar", follow_redirects=False)
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": "Tentativa", "acao": "assinar"},
        follow_redirects=False,
    )
    assert resp.status_code == 409


def test_editar_sem_acao_sem_regressao(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Texto"}, follow_redirects=False)
    assert r.status_code == 303
    pr_id = r.headers["location"].split("/")[-2]
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": "Texto salvo"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert f"/prontuarios/{pr_id}/editar" in resp.headers["location"]


# ── Validação de conteúdo obrigatório ─────────────────────────────────────────


def test_criar_conteudo_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "erro" in resp.json()


def test_criar_conteudo_quill_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "erro" in resp.json()


def test_criar_conteudo_html_valido_retorna_303(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": "<p>Texto real.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def _criar_prontuario_via_router(client, ag_id: int) -> str:
    r = client.post(
        f"/prontuarios/novo/{ag_id}",
        data={"conteudo": "<p>Conteúdo inicial.</p>"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    return r.headers["location"].split("/")[-2]


def test_editar_conteudo_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    pr_id = _criar_prontuario_via_router(client_autenticado, ag_id)
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "erro" in resp.json()


def test_editar_conteudo_quill_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    pr_id = _criar_prontuario_via_router(client_autenticado, ag_id)
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "erro" in resp.json()


def test_editar_conteudo_html_valido_retorna_303(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    pr_id = _criar_prontuario_via_router(client_autenticado, ag_id)
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar",
        data={"conteudo": "<p>Texto atualizado.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert f"/prontuarios/{pr_id}/editar" in resp.headers["location"]


# ── Modelos de prontuários: validação de campos obrigatórios ──────────────────


def _criar_modelo_via_router(client, db_conn):
    r = client.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese", "descricao": "Modelo padrão", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    return db_conn.execute("SELECT id FROM prontuario_modelos ORDER BY id DESC LIMIT 1").fetchone()["id"]


def test_novo_modelo_descricao_vazia_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese", "descricao": "", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "descrição" in resp.text.lower()


def test_novo_modelo_conteudo_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese", "descricao": "Desc", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_novo_modelo_conteudo_quill_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese", "descricao": "Desc", "conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_novo_modelo_valido_retorna_303(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese", "descricao": "Desc", "conteudo": "<p>Texto real.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_editar_modelo_descricao_vazia_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data={"titulo": "Anamnese", "descricao": "", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "descrição" in resp.text.lower()


def test_editar_modelo_conteudo_vazio_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data={"titulo": "Anamnese", "descricao": "Desc", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_editar_modelo_valido_retorna_303(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data={"titulo": "Anamnese atualizada", "descricao": "Desc atualizada", "conteudo": "<p>Novo texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_lista_modelos_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _criar_modelo_pront(db_conn_com_dados, titulo="PS Modelo")
    resp = client_autenticado.get("/prontuarios/modelos/buscar-lista", params={"q": "PS Modelo"})
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_lista_modelos_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _criar_modelo_pront(db_conn_com_dados, titulo="PS Modelo2")
    resp = client_autenticado.get("/prontuarios/modelos/buscar-lista", params={"q": "PS Modelo2", "page_size": 20})
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_lista_modelos_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _criar_modelo_pront(db_conn_com_dados, titulo="PS Modelo3")
    resp = client_autenticado.get("/prontuarios/modelos/buscar-lista", params={"q": "PS Modelo3", "page_size": 999})
    assert '<option value="5" selected>5</option>' in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_modelo_preserva_page_size_no_retorno(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data={
            "titulo": "Anamnese editada",
            "descricao": "Desc editada",
            "conteudo": "<p>Novo texto.</p>",
            "ret_page": "1",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "page_size=20" in resp2.headers["location"]


# ── limpeza de HTML antes de entregar ao editor (N-01) ────────────────────────

_HTML_ANTIGO_PERIGOSO = '<p>Texto</p><img src="x" onerror="marcaXSS(1)">'


def test_editar_prontuario_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    cur = db_conn_com_dados.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, 1, ?, '2026-12-15')",
        (ag_id, _HTML_ANTIGO_PERIGOSO),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/prontuarios/{cur.lastrowid}/editar")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


def test_editar_modelo_prontuario_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_pront(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE prontuario_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, mid))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/editar")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


def test_conteudo_modelo_prontuario_json_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_pront(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE prontuario_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, mid))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/conteudo")
    assert resp.status_code == 200
    html = resp.json()["html"]
    assert "onerror" not in html
    assert "<p>Texto</p>" in html


# ── botões da Ficha de Evolução só para o responsável (item 1.36, achado 15) ──


def _criar_ficha(db, dono_id: int, status_ag: str, assinado: bool) -> tuple[int, int]:
    db.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (?, 1, '2026-12-21T09:00', '2026-12-21T09:30', ?)
        """,
        (dono_id, status_ag),
    )
    ag_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    cur = db.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento, "
        "assinado, assinado_em, assinado_por, hash_assinatura) "
        "VALUES (?, 1, ?, '<p>Nota</p>', '2026-12-21', ?, ?, ?, ?)",
        (
            ag_id,
            dono_id,
            1 if assinado else 0,
            "2026-12-21T09:20:00+00:00" if assinado else None,
            dono_id if assinado else None,
            "a" * 64 if assinado else None,
        ),
    )
    db.commit()
    return cur.lastrowid, ag_id


def _entrar_como(client, db, papel: str, email: str) -> int:
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    # o banco aceita um só administrador: é o usuário 1 do client_autenticado
    uid = 1 if papel == "administrador" else criar_usuario_com_papel(db, papel, email)
    client.cookies.set("qion_session", criar_cookie_sessao(uid))
    return uid


def _acoes_da_ficha(html: str, pr_id: int) -> dict[str, bool]:
    return {
        "ver": f'href="/prontuarios/{pr_id}"' in html,
        "editar": f'href="/prontuarios/{pr_id}/editar"' in html,
        "assinar": f'href="/prontuarios/{pr_id}/assinar"' in html,
        "remover": f"""data-acao="confirmarRemover" data-acao-args='[{pr_id}]'""" in html,
        "reabrir": f"""data-acao="confirmarReabrir" data-acao-args='[{pr_id}]'""" in html,
    }


@pytest.mark.parametrize("papel", ["administrador", "colaborador"])
@pytest.mark.parametrize("assinado", [False, True])
def test_lista_ficha_de_outro_profissional_so_mostra_ver(client_autenticado, db_conn_com_dados, papel, assinado):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", f"dono-n-{papel}-{assinado}@teste.com")
    pr_id, ag_id = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", assinado)
    _entrar_como(client_autenticado, db_conn_com_dados, papel, f"gestor-n-{papel}-{assinado}@teste.com")

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes == {"ver": True, "editar": False, "assinar": False, "remover": False, "reabrir": False}
    assert "Finalizar Atendimento" in resp.text


def test_lista_ficha_nao_assinada_do_responsavel_mostra_acoes(client_autenticado, db_conn_com_dados):
    dono_id = _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "resp-n1@teste.com")
    pr_id, ag_id = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", False)

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes == {"ver": False, "editar": True, "assinar": True, "remover": True, "reabrir": False}


def test_lista_ficha_assinada_do_responsavel_mostra_ver_e_reabrir(client_autenticado, db_conn_com_dados):
    dono_id = _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "resp-n2@teste.com")
    pr_id, ag_id = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", True)

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes == {"ver": True, "editar": False, "assinar": False, "remover": False, "reabrir": True}


@pytest.mark.parametrize("papel", ["administrador", "colaborador", "profissional"])
@pytest.mark.parametrize("status_ag", ["confirmado", "concluido"])
def test_lista_ficha_fora_do_atendimento_so_mostra_ver(client_autenticado, db_conn_com_dados, papel, status_ag):
    uid = _entrar_como(client_autenticado, db_conn_com_dados, papel, f"fora-n-{papel}-{status_ag}@teste.com")
    pr_id, ag_id = _criar_ficha(db_conn_com_dados, uid, status_ag, False)

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes == {"ver": True, "editar": False, "assinar": False, "remover": False, "reabrir": False}


def test_lista_js_remover_e_reabrir_nao_navegam_em_erro(client_autenticado, db_conn_com_dados):
    dono_id = _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "resp-n3@teste.com")
    _, ag_id = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", False)

    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}")
    assert resp.status_code == 200
    from pathlib import Path

    assert "/static/js/pages/prontuarios-lista-agendamento.js" in resp.text
    js = (
        Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "pages" / "prontuarios-lista-agendamento.js"
    ).read_text(encoding="utf-8")
    assert "QiON.UI.showToast(data.erro || 'Não foi possível remover a ficha', 'error');" in js
    assert "QiON.UI.showToast(data.erro || 'Não foi possível reabrir a ficha', 'error');" in js
    assert js.count("QiON.UI.showToast('Sem conexão com o servidor', 'error');") == 2


@pytest.mark.parametrize("papel", ["administrador", "colaborador"])
def test_visualizar_ficha_de_outro_profissional_sem_editar_nem_assinar(client_autenticado, db_conn_com_dados, papel):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", f"dono-v-{papel}@teste.com")
    pr_id, _ = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", False)
    _entrar_como(client_autenticado, db_conn_com_dados, papel, f"gestor-v-{papel}@teste.com")

    resp = client_autenticado.get(f"/prontuarios/{pr_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes["editar"] is False
    assert acoes["assinar"] is False
    assert "Finalizar Atendimento" in resp.text


def test_visualizar_ficha_nao_assinada_do_responsavel_mostra_editar_e_assinar(client_autenticado, db_conn_com_dados):
    dono_id = _entrar_como(client_autenticado, db_conn_com_dados, "profissional", "resp-v1@teste.com")
    pr_id, _ = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", False)

    resp = client_autenticado.get(f"/prontuarios/{pr_id}")
    assert resp.status_code == 200
    acoes = _acoes_da_ficha(resp.text, pr_id)
    assert acoes["editar"] is True
    assert acoes["assinar"] is True


@pytest.mark.parametrize("papel", ["administrador", "colaborador"])
@pytest.mark.parametrize("acao", ["remover", "reabrir"])
def test_post_ficha_de_outro_profissional_continua_recusado(client_autenticado, db_conn_com_dados, papel, acao):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", f"dono-p-{papel}-{acao}@teste.com")
    pr_id, _ = _criar_ficha(db_conn_com_dados, dono_id, "em_atendimento", acao == "reabrir")
    _entrar_como(client_autenticado, db_conn_com_dados, papel, f"gestor-p-{papel}-{acao}@teste.com")

    resp = client_autenticado.post(f"/prontuarios/{pr_id}/{acao}", follow_redirects=False)
    assert resp.status_code == 403
    pr = db_conn_com_dados.execute("SELECT assinado FROM prontuarios WHERE id = ?", (pr_id,)).fetchone()
    assert pr is not None
    assert pr["assinado"] == (1 if acao == "reabrir" else 0)


# ── nome do paciente no cabeçalho do editor da ficha (item 1.47) ───────────


def _cabecalho_titulo(html: str) -> str:
    marcador = '<div class="page-header page-header-quebra">'
    assert marcador in html
    inicio = html.index(marcador)
    return html[inicio : html.index('<div class="page-actions">', inicio)]


def test_editor_ficha_nova_mostra_paciente_no_cabecalho(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")

    assert resp.status_code == 200
    assert "<title>Nova Ficha de Evolução — Paciente Teste — " in resp.text
    titulo = _cabecalho_titulo(resp.text)
    assert "<h1>Nova Ficha de Evolução</h1>" in titulo
    assert '<p class="page-header-subtitulo">Paciente Teste</p>' in titulo


def test_editor_ficha_existente_mostra_paciente_no_cabecalho(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    pr_id = _criar_prontuario_via_router(client_autenticado, ag_id)

    resp = client_autenticado.get(f"/prontuarios/{pr_id}/editar")

    assert resp.status_code == 200
    assert "<title>Editar Ficha de Evolução — Paciente Teste — " in resp.text
    titulo = _cabecalho_titulo(resp.text)
    assert "<h1>Editar Ficha de Evolução</h1>" in titulo
    assert '<p class="page-header-subtitulo">Paciente Teste</p>' in titulo


def test_lista_visualizar_e_assinar_mostram_paciente_abaixo_do_titulo(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    pr_id = _criar_prontuario_via_router(client_autenticado, ag_id)
    telas = [
        (f"/prontuarios/agendamento/{ag_id}", "Ficha de Evolução"),
        (f"/prontuarios/{pr_id}", "Ficha de Evolução"),
        (f"/prontuarios/{pr_id}/assinar", "Assinar Ficha"),
    ]

    for url, titulo_esperado in telas:
        resp = client_autenticado.get(url)
        assert resp.status_code == 200, url
        titulo = _cabecalho_titulo(resp.text)
        assert f"<h1>{titulo_esperado}</h1>" in titulo, url
        assert '<p class="page-header-subtitulo">Paciente Teste</p>' in titulo, url


def test_editor_ficha_nova_sem_ficha_voltar_vai_para_agenda(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")

    assert resp.status_code == 200
    assert f'<a href="/atendimento/{ag_id}" class="btn btn-ghost">← Voltar</a>' in resp.text
    assert f'<a href="/prontuarios/agendamento/{ag_id}" class="btn btn-ghost">← Voltar</a>' not in resp.text


def test_editor_ficha_nova_com_ficha_voltar_vai_para_lista(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    _criar_prontuario_via_router(client_autenticado, ag_id)

    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")

    assert resp.status_code == 200
    assert f'<a href="/prontuarios/agendamento/{ag_id}" class="btn btn-ghost">← Voltar</a>' in resp.text


# ── Salvar / Salvar e sair nos modelos (item 1.91) ───────────────────────────

_RET_FICHA = {"ret_page": "2", "ret_q": "laudo", "ret_page_size": "20"}


def _dados_modelo_ficha(**extra):
    dados = {"titulo": "Anamnese", "descricao": "Desc", "conteudo": "<p>Texto real.</p>"}
    dados.update(extra)
    return dados


def _ultimo_modelo_id_ficha(db_conn):
    return db_conn.execute("SELECT MAX(id) AS id FROM prontuario_modelos").fetchone()["id"]


def test_form_modelo_botoes_salvar_e_salvar_e_sair_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    for url in ("/prontuarios/modelos/novo", f"/prontuarios/modelos/{mid}/editar"):
        html = client_autenticado.get(url).text
        assert 'name="acao" value="salvar_sair"' in html
        assert ">Salvar e sair<" in html
        assert 'name="acao" value="salvar"' in html
        assert html.index('value="salvar_sair"') < html.index('value="salvar"')


def test_get_novo_modelo_com_ret_preenche_hidden_e_voltar_ficha(client_autenticado, db_conn_com_dados):
    import re

    resp = client_autenticado.get("/prontuarios/modelos/novo?ret_page=3&ret_q=laudo&ret_page_size=20")

    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert re.search(r'href="/prontuarios/modelos/\?page=3&amp;page_size=20&amp;q=laudo"', resp.text)


def test_lista_modelos_link_novo_leva_ret_ficha(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/prontuarios/modelos/?page=1&page_size=20")

    assert resp.status_code == 200
    assert "novo?ret_page=1&" in resp.text
    assert "ret_page_size=20" in resp.text


def test_post_novo_modelo_salvar_vai_para_edicao_do_criado_ficha(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo", data=_dados_modelo_ficha(acao="salvar", **_RET_FICHA), follow_redirects=False
    )

    mid = _ultimo_modelo_id_ficha(db_conn_com_dados)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/prontuarios/modelos/{mid}/editar?ok=1&ret_page=2&ret_page_size=20&ret_q=laudo"


def test_post_novo_modelo_salvar_e_sair_volta_a_lista_com_ret_e_ancora_ficha(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo", data=_dados_modelo_ficha(acao="salvar_sair", **_RET_FICHA), follow_redirects=False
    )

    mid = _ultimo_modelo_id_ficha(db_conn_com_dados)
    assert resp.status_code == 303
    destino = f"/prontuarios/modelos/?ok=1&page=2&page_size=20&q=laudo&_anchor=modelo-row-{mid}"
    assert resp.headers["location"] == destino


def test_post_editar_modelo_salvar_fica_na_tela_com_mensagem_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data=_dados_modelo_ficha(acao="salvar", **_RET_FICHA),
        follow_redirects=False,
    )

    destino = f"/prontuarios/modelos/{mid}/editar?ok=1&ret_page=2&ret_page_size=20&ret_q=laudo"
    assert resp.status_code == 303
    assert resp.headers["location"] == destino
    com_ok = client_autenticado.get(destino).text
    assert "Modelo salvo com sucesso." in com_ok
    assert f"_anchor=modelo-row-{mid}" in com_ok
    assert "Modelo salvo com sucesso." not in client_autenticado.get(f"/prontuarios/modelos/{mid}/editar").text


def test_post_editar_modelo_salvar_e_sair_mantem_destino_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data=_dados_modelo_ficha(acao="salvar_sair", **_RET_FICHA),
        follow_redirects=False,
    )

    assert resp.status_code == 303
    destino = f"/prontuarios/modelos/?ok=1&page=2&page_size=20&q=laudo&_anchor=modelo-row-{mid}"
    assert resp.headers["location"] == destino


def test_post_novo_modelo_erro_preserva_ret_e_botoes_ficha(client_autenticado, db_conn_com_dados):
    dados = _dados_modelo_ficha(conteudo="<p></p>", ret_page="3", ret_q="laudo", ret_page_size="20")

    resp = client_autenticado.post("/prontuarios/modelos/novo", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert 'value="salvar_sair"' in resp.text


def test_post_editar_modelo_erro_preserva_ret_e_botoes_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)
    dados = _dados_modelo_ficha(descricao="", ret_page="3", ret_q="laudo", ret_page_size="20")

    resp = client_autenticado.post(f"/prontuarios/modelos/{mid}/editar", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert 'value="salvar_sair"' in resp.text


def test_get_editar_modelo_sem_ret_voltar_com_ancora_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.get(f"/prontuarios/modelos/{mid}/editar")

    assert f'href="/prontuarios/modelos/?_anchor=modelo-row-{mid}"' in resp.text


def test_post_novo_modelo_erro_reexibe_o_digitado_ficha(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/prontuarios/modelos/novo",
        data={"titulo": "Anamnese digitada", "descricao": "", "conteudo": "<p>Texto digitado</p>"},
    )

    assert resp.status_code == 422
    assert 'value="Anamnese digitada"' in resp.text
    assert "Texto digitado" in resp.text
    assert 'action="/prontuarios/modelos/novo"' in resp.text
    assert "Novo Modelo" in resp.text
    assert "Editar Modelo" not in resp.text


def test_post_editar_modelo_erro_reexibe_o_digitado_ficha(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/prontuarios/modelos/{mid}/editar",
        data={"titulo": "Título novo digitado", "descricao": "", "conteudo": "<p>Texto novo digitado</p>"},
    )

    assert resp.status_code == 422
    assert 'value="Título novo digitado"' in resp.text
    assert "Texto novo digitado" in resp.text
    assert f'action="/prontuarios/modelos/{mid}/editar"' in resp.text


def test_lista_parcial_modelos_ficha_atualiza_link_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get(
        "/prontuarios/modelos/buscar-lista", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )

    assert resp.status_code == 200
    assert 'id="link-novo-modelo"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    assert 'href="/prontuarios/modelos/novo?ret_page=1&ret_q=abc&ret_page_size=20"' in resp.text


def test_index_modelos_ficha_link_novo_uma_vez_sem_oob(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/prontuarios/modelos/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-novo-modelo"') == 1
    assert 'hx-swap-oob="true"' not in resp.text
