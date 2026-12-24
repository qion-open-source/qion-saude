import io


def _upload(nome: str, conteudo: bytes):
    return {"arquivo": (nome, io.BytesIO(conteudo), "text/csv")}


def test_prontuarios_modelos_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/prontuarios/modelos/importar")
    assert resp.status_code == 200
    assert "Importar Modelos de Prontu" in resp.text


def test_prontuarios_modelos_importar_fluxo_completo(client_autenticado):
    conteudo = ("titulo;descricao;conteudo\nModelo X;Descrição X;<p>Texto</p>").encode()
    resp = client_autenticado.post("/prontuarios/modelos/importar/analisar", files=_upload("m.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/prontuarios/modelos/importar/confirmar", files=_upload("m.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_documentos_modelos_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/documentos/modelos/importar")
    assert resp.status_code == 200
    assert "Importar Modelos de Documento" in resp.text


def test_documentos_modelos_importar_fluxo_completo(client_autenticado):
    conteudo = ("titulo;descricao;tipos_compativeis;conteudo\nAtestado X;Descrição;atestado;<p>Texto</p>").encode()
    resp = client_autenticado.post("/documentos/modelos/importar/analisar", files=_upload("d.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/documentos/modelos/importar/confirmar", files=_upload("d.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_calendario_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/calendario/importar")
    assert resp.status_code == 200
    assert "Importar Calend" in resp.text


def test_calendario_importar_fluxo_completo(client_autenticado):
    conteudo = b"titulo;data_programada;tipo;padrao\nNatal;;FIXO;12-25"
    resp = client_autenticado.post("/calendario/importar/analisar", files=_upload("c.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/calendario/importar/confirmar", files=_upload("c.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_financeiro_categorias_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/importar")
    assert resp.status_code == 200
    assert "Importar Categorias Financeiras" in resp.text


def test_financeiro_categorias_importar_fluxo_completo(client_autenticado):
    conteudo = b"nome;tipo\nMarketing;despesa"
    resp = client_autenticado.post("/financeiro/categorias/importar/analisar", files=_upload("cat.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/financeiro/categorias/importar/confirmar", files=_upload("cat.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_financeiro_categorias_importar_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_import@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/financeiro/categorias/importar").status_code == 403


def test_pops_categorias_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/pops/categorias/importar")
    assert resp.status_code == 200
    assert "Importar Categorias de POP" in resp.text


def test_pops_categorias_importar_fluxo_completo(client_autenticado):
    conteudo = ("nome;descricao\nEsterilização;Rotinas de esterilização").encode()
    resp = client_autenticado.post("/pops/categorias/importar/analisar", files=_upload("pc.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/pops/categorias/importar/confirmar", files=_upload("pc.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_pops_modelos_importar_pagina(client_autenticado):
    resp = client_autenticado.get("/pops/importar")
    assert resp.status_code == 200
    assert "Importar Modelos de POP" in resp.text


def test_pops_modelos_importar_fluxo_completo(client_autenticado):
    conteudo = (
        "categoria;codigo_pop;titulo;orgao_regulador;versao;fonte_cabecalho;conteudo\n"
        "Biossegurança;POP-BIO-900;Uso de EPI;;;;<p>Conteúdo</p>"
    ).encode()
    resp = client_autenticado.post("/pops/importar/analisar", files=_upload("pm.csv", conteudo))
    assert resp.status_code == 200
    assert "Confirmar importa" in resp.text

    resp2 = client_autenticado.post("/pops/importar/confirmar", files=_upload("pm.csv", conteudo))
    assert resp2.status_code == 200
    assert "concluída" in resp2.text


def test_pops_importar_nao_colide_com_rota_dinamica_modelo_id(client_autenticado):
    # Regressão do padrão de bug 422 de /pops/buscar vs /{modelo_id}: a rota estática
    # /pops/importar precisa responder 200 (GET de página), não 422 de path param int.
    assert client_autenticado.get("/pops/importar").status_code == 200


def test_pops_modelos_importar_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_import_pop@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/pops/importar").status_code == 403
    assert client_autenticado.get("/pops/categorias/importar").status_code == 403
