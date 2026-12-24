import threading
import time
from datetime import datetime
from unittest.mock import patch

import pytest


def _criar_doc(client, pessoa_id="2"):
    r = client.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": pessoa_id, "conteudo": "<p>Conteúdo.</p>"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    return r.headers["location"].split("/")[2]


# ── guarda de papel (modelos — oculto para profissional) ───────────────────────


def test_listar_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/documentos/modelos/")
    assert resp.status_code == 403


# ── leitura de modelos liberada para profissional (autocomplete do editor) ─────


def _criar_modelo_doc(db, titulo="Modelo Compatibilidade", ativo=1, criado_por=1, descricao="Desc modelo"):
    cur = db.execute(
        "INSERT INTO documento_modelos (criado_por, titulo, descricao, tipos_compativeis, conteudo, ativo) "
        "VALUES (?, ?, ?, 'laudo', '<p>Conteudo do modelo.</p>', ?)",
        (criado_por, titulo, descricao, ativo),
    )
    db.commit()
    return cur.lastrowid


def test_buscar_modelos_profissional_200_com_resultado(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Compatibilidade")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-busca@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get("/documentos/modelos/buscar", params={"q": "Compat"})
    assert resp.status_code == 200
    corpo = resp.json()
    assert len(corpo) == 1
    assert corpo[0]["titulo"] == "Modelo Compatibilidade"


def test_buscar_modelos_profissional_200_sem_resultado(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-busca2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get("/documentos/modelos/buscar", params={"q": "inexistente"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_conteudo_interpolado_profissional_modelo_ativo_200(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Ativo", ativo=1)
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-interp@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get(f"/documentos/modelos/{mid}/conteudo-interpolado")
    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["titulo"] == "Modelo Ativo"
    assert "html" in corpo and "tipos_compativeis" in corpo and "fonte_cabecalho" in corpo


def test_conteudo_interpolado_profissional_modelo_inativo_404(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Inativo", ativo=0)
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-interp2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get(f"/documentos/modelos/{mid}/conteudo-interpolado")
    assert resp.status_code == 404
    assert "erro" in resp.json()


def test_buscar_e_interpolado_administrador_colaborador_sem_regressao(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Regressao")

    # client_autenticado já está logado como usuario_id=1, papel administrador
    resp = client_autenticado.get("/documentos/modelos/buscar", params={"q": "Regressao"})
    assert resp.status_code == 200
    resp = client_autenticado.get(f"/documentos/modelos/{mid}/conteudo-interpolado")
    assert resp.status_code == 200

    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-regressao@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get("/documentos/modelos/buscar", params={"q": "Regressao"})
    assert resp.status_code == 200
    resp = client_autenticado.get(f"/documentos/modelos/{mid}/conteudo-interpolado")
    assert resp.status_code == 200


# ── guarda de gestão de modelos preservada para profissional (sem regressão) ───


def test_buscar_lista_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao1@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/documentos/modelos/buscar-lista", params={"q": "x"})
    assert resp.status_code == 403


def test_novo_modelo_get_post_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/documentos/modelos/novo").status_code == 403
    assert client_autenticado.post("/documentos/modelos/novo", data={}).status_code == 403


def test_editar_toggle_modelo_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    mid = _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Gestao")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao3@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get(f"/documentos/modelos/{mid}/editar").status_code == 403
    assert client_autenticado.post(f"/documentos/modelos/{mid}/editar", data={}).status_code == 403
    assert client_autenticado.post(f"/documentos/modelos/{mid}/desativar").status_code == 403


def test_importar_modelos_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-gestao4@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/documentos/modelos/importar").status_code == 403
    assert client_autenticado.post("/documentos/modelos/importar/analisar", data={}).status_code == 403
    assert client_autenticado.post("/documentos/modelos/importar/confirmar", data={}).status_code == 403


# ── checagem de dono (Lote 3) ───────────────────────────────────────────────


def _criar_documento_de(db, usuario_id: int, status: str = "rascunho") -> int:
    cur = db.execute(
        "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
        "VALUES (?, 2, 'Doc', 'paciente', '<p>x</p>', ?)",
        (usuario_id, status),
    )
    db.commit()
    return cur.lastrowid


def test_visualizar_documento_profissional_nao_ve_de_outro(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 403


def test_visualizar_documento_administrador_ve_de_qualquer_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono2@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    # client_autenticado já está logado como usuario_id=1, papel administrador
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200


# ── leitura pelo Perfil Clínico: profissional com agendamento no paciente (item 1.26) ──


def _agendamento_de(db, usuario_id: int, paciente_id: int = 1) -> None:
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim) "
        "VALUES (?, ?, '2026-12-10T09:00', '2026-12-10T09:30')",
        (usuario_id, paciente_id),
    )
    db.commit()


def _leitor_conectado(client, db, com_agendamento: bool = True) -> int:
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db, "profissional", "dono-pc@teste.com")
    leitor_id = criar_usuario_com_papel(db, "profissional", "leitor-pc@teste.com")
    if com_agendamento:
        _agendamento_de(db, leitor_id)
    client.cookies.set("qion_session", criar_cookie_sessao(leitor_id))
    return dono_id


def test_visualizar_documento_profissional_com_agendamento_no_paciente_ve_sem_acoes(
    client_autenticado, db_conn_com_dados
):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, "finalizado")
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert f"/documentos/{doc_id}/imprimir" in resp.text
    assert 'data-modal-open="modal-reabrir"' not in resp.text
    assert 'data-modal-open="modal-cancelar"' not in resp.text
    assert "Nenhum modelo aprovado vinculado" not in resp.text


def test_visualizar_documento_profissional_com_agendamento_no_paciente_nao_ve_whatsapp(
    client_autenticado, db_conn_com_dados
):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, "assinado")
    with patch("app.routers.documentos.repo_msg.buscar_template_por_finalidade", return_value={"nome": "tpl"}):
        resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "Enviar via WhatsApp" not in resp.text


def test_imprimir_profissional_com_agendamento_no_paciente_recebe_pdf(client_autenticado, db_conn_com_dados, fake_pdf):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, "assinado")
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")


def test_imprimir_profissional_sem_agendamento_no_paciente_segue_403(client_autenticado, db_conn_com_dados, fake_pdf):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados, com_agendamento=False)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, "assinado")
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 403


def test_download_icp_profissional_com_agendamento_no_paciente_recebe_pdf(
    client_autenticado, db_conn_com_dados, tmp_path
):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, "assinado")
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/download-icp", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.content == b"%PDF-1.4 icp"


def test_editar_documento_profissional_com_agendamento_no_paciente_segue_403(client_autenticado, db_conn_com_dados):
    dono_id = _leitor_conectado(client_autenticado, db_conn_com_dados)
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 403


def test_editar_documento_administrador_edita_de_outro_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono3@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    # Planilha de permissões (12/11/2026): administrador edita e salva; só o responsável finaliza.
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert 'id="profissional-responsavel-display"' in resp.text
    assert f'href="/documentos/{doc_id}/finalizar' not in resp.text

    resp_post = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Editado pelo admin", "pessoa_id": "2", "conteudo": "<p>Novo</p>"},
        follow_redirects=False,
    )
    assert resp_post.status_code == 303
    sql = "SELECT titulo, usuario_id, status FROM documentos WHERE id = ?"
    doc = db_conn_com_dados.execute(sql, (doc_id,)).fetchone()
    assert doc["titulo"] == "Editado pelo admin"
    assert doc["usuario_id"] == dono_id
    assert doc["status"] == "rascunho"


def test_editar_documento_colaborador_edita_de_outro_profissional(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono3b@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab3b@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/finalizar' not in resp.text

    resp_post = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Editado pelo colaborador", "pessoa_id": "2", "conteudo": "<p>Novo</p>"},
        follow_redirects=False,
    )
    assert resp_post.status_code == 303
    doc = db_conn_com_dados.execute("SELECT titulo, usuario_id FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert doc["titulo"] == "Editado pelo colaborador"
    assert doc["usuario_id"] == dono_id


def test_editar_documento_profissional_nao_edita_de_outro(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono3c@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro3c@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 403


def test_editar_documento_responsavel_ve_finalizar_no_editor(client_autenticado, db_conn_com_dados):
    doc_id = _criar_documento_de(db_conn_com_dados, 1)

    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/finalizar' in resp.text


def test_listar_documentos_profissional_ve_so_os_proprios(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono4@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro4@teste.com")
    _criar_documento_de(db_conn_com_dados, dono_id)
    _criar_documento_de(db_conn_com_dados, outro_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    resp = client_autenticado.get("/documentos/buscar")
    assert resp.status_code == 200
    assert resp.text.count("doc-row-") == 1

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(1))
    resp_admin = client_autenticado.get("/documentos/buscar")
    assert resp_admin.status_code == 200
    assert resp_admin.text.count("doc-row-") == 2


# ── RBAC de botões/links por posse (§4.7 Precedente 2) ─────────────────────────


def test_get_finalizar_outro_profissional_administrador_200(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono5@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    # client_autenticado já está logado como usuario_id=1, papel administrador
    resp = client_autenticado.get(f"/documentos/{doc_id}/finalizar")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/editar' in resp.text
    assert f'hx-post="/documentos/{doc_id}/finalizar"' not in resp.text
    assert 'data-modal-open="modal-remover"' in resp.text


def test_get_finalizar_outro_profissional_colaborador_200(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono6@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab6@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}/finalizar")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/editar' in resp.text
    assert f'hx-post="/documentos/{doc_id}/finalizar"' not in resp.text
    assert 'data-modal-open="modal-remover"' not in resp.text


def test_get_finalizar_outro_profissional_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono7@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro7@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}/finalizar")
    assert resp.status_code == 403


def test_cancelar_outro_profissional_administrador_sucesso(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono8@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    resp = client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    assert resp.status_code == 200


def test_cancelar_outro_profissional_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono9@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab9@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    assert resp.status_code == 403


def test_remover_outro_profissional_administrador_sucesso(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono10@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="rascunho")

    resp = client_autenticado.post(f"/documentos/{doc_id}/remover", follow_redirects=False)
    assert resp.status_code == 200


def test_remover_outro_profissional_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono11@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab11@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="rascunho")

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.post(f"/documentos/{doc_id}/remover", follow_redirects=False)
    assert resp.status_code == 403


def test_lista_rascunho_outro_profissional_colaborador_ve_editar_sem_finalizar(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono12@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab12@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get("/documentos/buscar")
    assert resp.status_code == 200
    assert f"/documentos/{doc_id}/editar" in resp.text
    assert f"/documentos/{doc_id}/finalizar" not in resp.text
    assert f"/documentos/{doc_id}?ret_page=" in resp.text


def test_lista_rascunho_outro_profissional_administrador_ve_editar_sem_finalizar(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono13@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    # client_autenticado já está logado como usuario_id=1, papel administrador
    resp = client_autenticado.get("/documentos/buscar")
    assert resp.status_code == 200
    assert f"/documentos/{doc_id}/editar" in resp.text
    assert f"/documentos/{doc_id}/finalizar" not in resp.text
    assert f"/documentos/{doc_id}?ret_page=" in resp.text


def test_visualizar_finalizado_outro_profissional_administrador_ve_reabrir_e_cancelar(
    client_autenticado, db_conn_com_dados
):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono14@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert 'data-modal-open="modal-reabrir"' in resp.text
    assert 'id="modal-reabrir"' in resp.text
    assert 'data-modal-open="modal-assinar-icp"' not in resp.text
    assert f'hx-post="/documentos/{doc_id}/finalizar"' not in resp.text
    assert 'data-modal-open="modal-cancelar"' in resp.text


def test_visualizar_finalizado_outro_profissional_colaborador_sem_reabrir_nem_cancelar(
    client_autenticado, db_conn_com_dados
):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono15@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab15@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert 'data-modal-open="modal-reabrir"' not in resp.text
    assert 'data-modal-open="modal-cancelar"' not in resp.text


def test_visualizar_rascunho_outro_profissional_colaborador_ve_editar(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono16@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab16@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/editar' in resp.text
    assert f'hx-post="/documentos/{doc_id}/finalizar"' not in resp.text
    assert 'data-modal-open="modal-remover"' not in resp.text


def test_reabrir_outro_profissional_administrador_sucesso(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono17@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    resp = client_autenticado.post(f"/documentos/{doc_id}/reabrir", follow_redirects=False)
    assert resp.status_code == 200
    doc = db_conn_com_dados.execute("SELECT status, usuario_id FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert doc["status"] == "rascunho"
    assert doc["usuario_id"] == dono_id


def test_reabrir_outro_profissional_colaborador_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono18@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab18@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    resp = client_autenticado.post(f"/documentos/{doc_id}/reabrir", follow_redirects=False)
    assert resp.status_code == 403


def test_enviar_whatsapp_repassa_papel_ao_servico(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono19@teste.com")
    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab19@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador_id))
    with patch("app.services.mensageria.criar_envio_documento", return_value=1) as envio:
        resp = client_autenticado.post(
            f"/documentos/{doc_id}/enviar-whatsapp",
            data={"arquivo_id": "1", "finalidade": "envio_documento"},
            follow_redirects=False,
        )
    assert resp.status_code == 200
    assert envio.call_args.kwargs.get("papel") == "colaborador"


# Item 24.124: a resposta diz se a mensagem sai na hora ou fica programada (o aviso da tela depende disso).
@pytest.mark.parametrize(
    ("enviada", "programada"),
    [("", False), ("2026-12-04T10:00", False), ("2026-12-04T10:30", False), ("2026-12-04T10:31", True)],
)
def test_enviar_whatsapp_diz_se_a_mensagem_ficou_programada(
    client_autenticado, db_conn_com_dados, monkeypatch, enviada, programada
):
    from app.dependencies import criar_cookie_sessao
    from app.services import mensageria as svc_mensageria
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono24124@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id, status="finalizado")
    monkeypatch.setattr(svc_mensageria, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(dono_id))
    with patch("app.services.mensageria.criar_envio_documento", return_value=1) as envio:
        resp = client_autenticado.post(
            f"/documentos/{doc_id}/enviar-whatsapp",
            data={"arquivo_id": "1", "finalidade": "envio_documento", "agendado_para": enviada},
            follow_redirects=False,
        )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "programada": programada}
    assert envio.call_args.args[3] == ("2026-12-04T10:31" if programada else None)


# ── Lote 6: seleção de profissional responsável ───────────────────────────────


def _criar_profissional(db, email: str) -> int:
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db, "profissional", email)
    db.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (?, 'Teste')", (uid,))
    db.commit()
    return uid


def test_form_novo_documento_administrador_mostra_busca_com_default_proprio(client_autenticado):
    resp = client_autenticado.get("/documentos/novo")
    assert resp.status_code == 200
    assert 'id="profissional-busca"' in resp.text
    assert 'value="Profissional Teste"' in resp.text
    assert 'name="usuario_id_responsavel" id="usuario_id_responsavel"' in resp.text
    assert 'value="1">' in resp.text


def test_administrador_cria_documento_para_outro_profissional(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional(db_conn_com_dados, "docoutro@teste.com")
    resp = client_autenticado.post(
        "/documentos/novo",
        data={
            "titulo": "Declaração",
            "pessoa_id": "2",
            "conteudo": "<p>x</p>",
            "usuario_id_responsavel": str(outro_id),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM documentos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == outro_id


def test_administrador_sem_profissional_cadastrado_documento_obrigado_a_escolher(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("DELETE FROM profissional WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>x</p>"},
    )
    assert resp.status_code == 422
    assert "text/html" in resp.headers["content-type"]
    assert "Selecione o profissional" in resp.text


def test_profissional_documento_nao_ve_select_e_cria_para_si(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao

    prof_id = _criar_profissional(db_conn_com_dados, "docsolo@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(prof_id))
    resp_form = client_autenticado.get("/documentos/novo")
    assert resp_form.status_code == 200
    assert 'name="usuario_id_responsavel"' not in resp_form.text

    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>x</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM documentos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == prof_id


# ── criar ────────────────────────────────────────────────────────────────────


def test_criar_documento(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Conteúdo.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def _ativar_pj(db_conn_com_dados, usuario_id=1):
    cur = db_conn_com_dados.execute(
        """INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia)
           VALUES (?, '00000000000100', 'Clinica Teste')""",
        (usuario_id,),
    )
    pj_id = cur.lastrowid
    db_conn_com_dados.execute("UPDATE usuarios SET pj_ativa_id = ? WHERE id = ?", (pj_id, usuario_id))
    db_conn_com_dados.commit()


def test_post_novo_router_repassa_fonte(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Conteúdo.</p>", "fonte_cabecalho": "pf"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    doc_id = int(resp.headers["location"].split("/")[2])
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "pf"


def test_post_novo_sem_pj_ativa_normaliza_para_auto(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Conteúdo.</p>", "fonte_cabecalho": "pj"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    doc_id = int(resp.headers["location"].split("/")[2])
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "auto"


# ── GET finalizar ─────────────────────────────────────────────────────────────


def test_get_finalizar_rascunho_retorna_200(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/finalizar")
    assert resp.status_code == 200


def test_get_finalizar_finalizado_redireciona(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/{doc_id}"


# ── POST finalizar ────────────────────────────────────────────────────────────


def test_finalizar_documento_redireciona_para_visualizar(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/documentos/{doc_id}?ok=1&ret_page=1&ret_page_size=0"


def test_finalizar_documento_ja_finalizado_retorna_409(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    assert resp.status_code == 409


# ── POST reabrir ──────────────────────────────────────────────────────────────


def test_reabrir_documento_assinado_redireciona(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(f"/documentos/{doc_id}/reabrir", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/documentos/?ok=1&page=1&page_size=5&_anchor=doc-row-{doc_id}"


def test_reabrir_documento_rascunho_retorna_409(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(f"/documentos/{doc_id}/reabrir", follow_redirects=False)
    assert resp.status_code == 409


# ── POST remover ──────────────────────────────────────────────────────────────


def test_remover_documento_rascunho_redireciona(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(f"/documentos/{doc_id}/remover", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/documentos/?ok=1&page=1&page_size=5&_anchor=doc-row-{doc_id}"


def test_remover_documento_assinado_retorna_409(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(f"/documentos/{doc_id}/remover", follow_redirects=False)
    assert resp.status_code == 409


# ── POST cancelar ─────────────────────────────────────────────────────────────


def test_cancelar_rascunho_rejeitado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    assert resp.status_code == 409


def test_cancelar_documento_assinado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/documentos/?ok=1&page=1&page_size=5&_anchor=doc-row-{doc_id}"


# ── GET imprimir ──────────────────────────────────────────────────────────────


@pytest.fixture()
def fake_pdf(tmp_path):
    """Cria PDF fictício e substitui svc_pdf.gerar_pdf no router."""
    f = tmp_path / "fake.pdf"
    f.write_bytes(b"%PDF-1.4 test")
    with patch("app.routers.documentos.svc_pdf.gerar_pdf", return_value=f):
        yield f


def test_imprimir_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/9999/imprimir", follow_redirects=False)
    assert resp.status_code == 404


def test_imprimir_rascunho_retorna_403(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 403


def test_imprimir_assinado_retorna_pdf(client_autenticado, db_conn_com_dados, fake_pdf):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.headers.get("cache-control") == "private, no-store"


def test_imprimir_nao_bloqueia_navegacao_concorrente(client_autenticado, db_conn_com_dados, tmp_path):
    """Fase 2 (D2a): gerar_pdf despachado via run_in_threadpool não deve travar o event
    loop — uma rota simples deve responder enquanto o PDF ainda está 'em geração'."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)

    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 test")
    entrou = threading.Event()
    liberar = threading.Event()

    def _gerar_pdf_lento(*args, **kwargs):
        entrou.set()
        liberar.wait(timeout=5)
        return pdf_path

    resultado = {}

    def _imprimir():
        with patch("app.routers.documentos.svc_pdf.gerar_pdf", side_effect=_gerar_pdf_lento):
            resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
            resultado["status"] = resp.status_code

    thread_pdf = threading.Thread(target=_imprimir)
    thread_pdf.start()
    assert entrou.wait(timeout=5), "gerar_pdf mockado não foi chamado a tempo"

    inicio = time.perf_counter()
    resp_navegacao = client_autenticado.get("/identity/configuracoes", follow_redirects=False)
    duracao = time.perf_counter() - inicio
    assert resp_navegacao.status_code == 200
    # gerar_pdf mockado só libera via liberar.set() (abaixo) — se a navegação demorasse
    # menos que o timeout do liberar.wait (5s) é porque o event loop NÃO estava bloqueado
    assert duracao < 2.0, f"navegação levou {duracao:.2f}s — event loop parece bloqueado pelo PDF"

    liberar.set()
    thread_pdf.join(timeout=5)
    assert resultado["status"] == 200


def test_imprimir_assinado_conteudo_pdf(client_autenticado, db_conn_com_dados, fake_pdf):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.content == b"%PDF-1.4 test"


def test_imprimir_cancelado_retorna_403(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 403


def test_imprimir_loga_duration_ms(client_autenticado, db_conn_com_dados, fake_pdf, caplog):
    # Item 2 de docs/runbook_validacao_operacional_performance.md exige duration_ms na linha de log.
    import logging

    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with caplog.at_level(logging.INFO, logger="app.routers.documentos"):
        resp = client_autenticado.get(f"/documentos/{doc_id}/imprimir", follow_redirects=False)
    assert resp.status_code == 200
    mensagens = [r.getMessage() for r in caplog.records]
    assert any("Impressão gerada" in m and "duration_ms=" in m for m in mensagens)


# ── GET verificar ─────────────────────────────────────────────────────────────


def test_verificar_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/9999/verificar?hash=abc")
    assert resp.status_code == 404


def test_verificar_sem_hash_retorna_200(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar")
    assert resp.status_code == 200
    assert "Nenhum código de integridade" in resp.text
    assert "← Voltar" in resp.text


def test_verificar_hash_correto_indica_autenticidade(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    row = db_conn_com_dados.execute("SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)).fetchone()
    hash_real = row[0]
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash={hash_real}")
    assert resp.status_code == 200
    assert "autêntico" in resp.text


def test_verificar_owner_hash_correto_mas_apenas_finalizado_nao_afirma_autenticidade(
    client_autenticado, db_conn_com_dados
):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash={hash_real}")
    assert resp.status_code == 200
    assert "Documento autêntico." not in resp.text
    assert "Nenhum código de integridade" in resp.text


def test_verificar_hash_errado_indica_invalido(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash=invalido")
    assert resp.status_code == 200
    assert "não confere" in resp.text


def test_verificar_rascunho_retorna_200_sem_autenticidade(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash=qualquer")
    assert resp.status_code == 200
    # hash_assinatura é NULL em rascunho → autenticidade fica None → exibe aviso
    assert "Nenhum código de integridade" in resp.text


def test_verificar_terceiro_sem_hash_retorna_404(client_autenticado, db_conn_com_dados):
    """D1: sessão de quem não é dono/gestor, sem hash e sem hash correto → 404 (não 403)."""
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "terceiro-verificar@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash=invalido", follow_redirects=False)
    assert resp.status_code == 404


# ── GET verificar / baixar-icp — acesso anônimo via hash (D1) ────────────────


def test_verificar_anonimo_sem_hash_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar", follow_redirects=False)
    assert resp.status_code == 404


def test_verificar_anonimo_hash_errado_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash=invalido", follow_redirects=False)
    assert resp.status_code == 404


def test_verificar_anonimo_hash_correto_retorna_200_sem_sidebar(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash={hash_real}")
    assert resp.status_code == 200
    assert "Documento autêntico." in resp.text
    assert 'id="sidebar"' not in resp.text
    assert "← Voltar" not in resp.text


def test_verificar_anonimo_hash_correto_mas_apenas_finalizado_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash={hash_real}", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_anonimo_com_hash_correto_retorna_200(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    client_autenticado.cookies.clear()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp?hash={hash_real}", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.headers.get("content-disposition", "").startswith("attachment")
    assert resp.headers.get("cache-control") == "private, no-store"


def test_baixar_icp_anonimo_sem_hash_retorna_404(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    client_autenticado.cookies.clear()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_anonimo_hash_errado_retorna_404(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    client_autenticado.cookies.clear()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp?hash=invalido", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_anonimo_hash_correto_mas_apenas_finalizado_retorna_404(
    client_autenticado, db_conn_com_dados, tmp_path
):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    client_autenticado.cookies.clear()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp?hash={hash_real}", follow_redirects=False)
    assert resp.status_code == 404


# ── GET validar-qr — contrato VALIDAR/ITI (D1-D4) ─────────────────────────────


def _hash_e_codigo(db_conn, doc_id):
    row = db_conn.execute(
        "SELECT hash_assinatura, codigo_verificacao_qr FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()
    return row["hash_assinatura"], row["codigo_verificacao_qr"]


def test_validar_qr_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get(
        "/documentos/9999/validar-qr/abc?_format=application%2Fvalidador-iti%2Bjson&_secretCode=x",
        follow_redirects=False,
    )
    assert resp.status_code == 404


def test_validar_qr_hash_invalido_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/invalido?_format=application%2Fvalidador-iti%2Bjson&_secretCode=x",
        follow_redirects=False,
    )
    assert resp.status_code == 404


def test_validar_qr_cancelado_retorna_404_com_format(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}"
        f"?_format=application%2Fvalidador-iti%2Bjson&_secretCode={codigo_real}",
        follow_redirects=False,
    )
    assert resp.status_code == 404


def test_validar_qr_cancelado_retorna_404_sem_format(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, _ = _hash_e_codigo(db_conn_com_dados, doc_id)
    client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/validar-qr/{hash_real}", follow_redirects=False)
    assert resp.status_code == 404


def test_validar_qr_sem_format_retorna_pdf(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, _ = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    client_autenticado.cookies.clear()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/validar-qr/{hash_real}", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.headers.get("cache-control") == "private, no-store"


def test_validar_qr_formato_iti_sem_secret_code_retorna_401(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, _ = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}?_format=application%2Fvalidador-iti%2Bjson",
        follow_redirects=False,
    )
    assert resp.status_code == 401


def test_validar_qr_formato_iti_secret_code_errado_retorna_401(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, _ = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}?_format=application%2Fvalidador-iti%2Bjson&_secretCode=ERRADO99",
        follow_redirects=False,
    )
    assert resp.status_code == 401


def test_validar_qr_formato_iti_secret_code_correto_retorna_json(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}"
        f"?_format=application%2Fvalidador-iti%2Bjson&_secretCode={codigo_real}",
        follow_redirects=False,
    )
    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["version"] == "1.0.0"
    url = corpo["prescription"]["signatureFiles"][0]["url"]
    assert f"/documentos/{doc_id}/baixar-icp?hash=" in url


def test_validar_qr_cors_origem_validar_iti_recebe_header(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}"
        f"?_format=application%2Fvalidador-iti%2Bjson&_secretCode={codigo_real}",
        headers={"Origin": "https://validar.iti.gov.br"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "https://validar.iti.gov.br"


def test_validar_qr_cors_origem_desconhecida_nao_recebe_header(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}"
        f"?_format=application%2Fvalidador-iti%2Bjson&_secretCode={codigo_real}",
        headers={"Origin": "https://site-nao-relacionado.com"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "access-control-allow-origin" not in resp.headers


def test_validar_qr_formato_iti_com_mais_literal_nao_escapado_retorna_json(client_autenticado, db_conn_com_dados):
    """Reproduz a requisição real do VALIDAR (HAR 2026-08-07): '+' cru na query
    string vira espaço na decodificação — a comparação de _format deve tolerar isso."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}?_secretCode={codigo_real}&_format=application/validador-iti+json",
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "application/json" in resp.headers.get("content-type", "")
    corpo = resp.json()
    assert corpo["version"] == "1.0.0"
    url = corpo["prescription"]["signatureFiles"][0]["url"]
    assert f"/documentos/{doc_id}/baixar-icp?hash=" in url


def test_validar_qr_anonimo_hash_correto_mas_apenas_finalizado_retorna_404_sem_format(
    client_autenticado, db_conn_com_dados
):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, _ = _hash_e_codigo(db_conn_com_dados, doc_id)
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(f"/documentos/{doc_id}/validar-qr/{hash_real}", follow_redirects=False)
    assert resp.status_code == 404


def test_validar_qr_anonimo_hash_correto_mas_apenas_finalizado_retorna_404_com_format(
    client_autenticado, db_conn_com_dados
):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real, codigo_real = _hash_e_codigo(db_conn_com_dados, doc_id)
    client_autenticado.cookies.clear()
    resp = client_autenticado.get(
        f"/documentos/{doc_id}/validar-qr/{hash_real}"
        f"?_format=application%2Fvalidador-iti%2Bjson&_secretCode={codigo_real}",
        follow_redirects=False,
    )
    assert resp.status_code == 404


# ── POST assinar-icp ──────────────────────────────────────────────────────────


def test_assinar_icp_documento_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/documentos/9999/assinar-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_assinar_icp_rascunho_retorna_403(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 403


def test_assinar_icp_sucesso_redireciona(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "doc.pdf"
    fake_path.write_bytes(b"%PDF-1.4")
    with patch("app.routers.documentos.svc_icp.assinar_icp", return_value=fake_path):
        resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/{doc_id}?ok=icp"


def test_assinar_icp_sucesso_com_ret_source_repassa_no_redirect(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "doc.pdf"
    fake_path.write_bytes(b"%PDF-1.4")
    with patch("app.routers.documentos.svc_icp.assinar_icp", return_value=fake_path):
        resp = client_autenticado.post(
            f"/documentos/{doc_id}/assinar-icp",
            data={"ret_page": "1", "ret_pessoa_id": "38", "ret_source": "atendimento", "ret_id": "94"},
            follow_redirects=False,
        )
    assert resp.status_code == 303
    assert (
        resp.headers["location"]
        == f"/documentos/{doc_id}?ok=icp&ret_page=1&ret_page_size=0&ret_pessoa_id=38&ret_source=atendimento&ret_id=94"
    )


def test_assinar_icp_ciclo_completo_voltar_aponta_para_atendimento(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "doc.pdf"
    fake_path.write_bytes(b"%PDF-1.4")
    with patch("app.routers.documentos.svc_icp.assinar_icp", return_value=fake_path):
        resp = client_autenticado.post(
            f"/documentos/{doc_id}/assinar-icp",
            data={"ret_page": "1", "ret_pessoa_id": "38", "ret_source": "atendimento", "ret_id": "94"},
            follow_redirects=False,
        )
    redirect_url = resp.headers["location"]

    resp_voltar = client_autenticado.get(redirect_url)
    assert resp_voltar.status_code == 200
    assert 'href="/documentos/pessoa/38?ret_source=atendimento&ret_id=94"' in resp_voltar.text


def test_assinar_icp_erro_servico_volta_ao_documento_com_aviso(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with patch(
        "app.routers.documentos.svc_icp.assinar_icp",
        side_effect=ValueError("Nenhum certificado A1 ativo"),
    ):
        resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/{doc_id}?icp=erro"
    pagina = client_autenticado.get(resp.headers["location"])
    assert "Não foi possível assinar com ICP-Brasil" in pagina.text


def test_assinar_icp_falha_inesperada_volta_ao_documento_com_aviso(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with patch("app.routers.documentos.svc_icp.assinar_icp", side_effect=RuntimeError("falha")):
        resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/{doc_id}?icp=falha"
    pagina = client_autenticado.get(resp.headers["location"])
    assert "Erro ao assinar o documento" in pagina.text


def test_assinar_icp_falha_inesperada_loga_so_o_tipo_do_erro(client_autenticado, db_conn_com_dados, caplog):
    # Item 19.157: o erro do pyHanko pode trazer dados do certificado; nada de texto nem de traceback no log.
    import logging

    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with caplog.at_level(logging.ERROR, logger="app.routers.documentos"):
        with patch("app.routers.documentos.svc_icp.assinar_icp", side_effect=RuntimeError("segredo-do-erro")):
            resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.headers["location"] == f"/documentos/{doc_id}?icp=falha"
    registros = [r for r in caplog.records if "Falha na assinatura ICP" in r.getMessage()]
    assert [r.getMessage() for r in registros] == [f"Falha na assinatura ICP doc_id={doc_id}: RuntimeError"]
    assert all(r.exc_info is None for r in registros)


def test_assinar_icp_documento_ja_assinado_volta_com_sucesso(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (doc_id,))
    db_conn_com_dados.commit()
    fake_path = tmp_path / "doc.pdf"
    fake_path.write_bytes(b"%PDF-1.4")
    with (
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path),
        patch("app.routers.documentos.svc_icp.assinar_icp", return_value=fake_path),
    ):
        resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/{doc_id}?ok=icp"
    pagina = client_autenticado.get(resp.headers["location"])
    assert "Documento assinado com ICP-Brasil." in pagina.text


def test_assinar_icp_assinado_sem_pdf_icp_segue_recusado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (doc_id,))
    db_conn_com_dados.commit()
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None):
        resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 403


def test_assinar_icp_loga_duration_ms(client_autenticado, db_conn_com_dados, tmp_path, caplog):
    # Antes do fix, sucesso de assinar_icp não gerava log nenhum — só a linha de falha existia.
    import logging

    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "doc.pdf"
    fake_path.write_bytes(b"%PDF-1.4")
    with caplog.at_level(logging.INFO, logger="app.routers.documentos"):
        with patch("app.routers.documentos.svc_icp.assinar_icp", return_value=fake_path):
            resp = client_autenticado.post(f"/documentos/{doc_id}/assinar-icp", follow_redirects=False)
    assert resp.status_code == 303
    mensagens = [r.getMessage() for r in caplog.records]
    assert any("duration_ms=" in m for m in mensagens)


# ── GET download-icp ──────────────────────────────────────────────────────────


def test_download_icp_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/9999/download-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_download_icp_sem_assinatura_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None):
        resp = client_autenticado.get(f"/documentos/{doc_id}/download-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_download_icp_retorna_pdf(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/download-icp", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.content == b"%PDF-1.4 icp"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_download_icp_content_disposition_e_inline(client_autenticado, db_conn_com_dados, tmp_path):
    """D1: o PDF ICP-Brasil abre em nova aba (inline), não força download."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/download-icp", follow_redirects=False)
    assert resp.headers.get("content-disposition", "").startswith("inline")


# ── GET baixar-icp ────────────────────────────────────────────────────────────


def test_baixar_icp_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/9999/baixar-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_outro_dono_sem_hash_retorna_404(client_autenticado, db_conn_com_dados):
    """D1: sem sessão de dono/gestor E sem hash correto → 404 uniforme (antes: 403).
    A mudança é intencional — 403 vazaria a existência do documento a quem não tem credencial."""
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    doc_id = _criar_documento_de(db_conn_com_dados, 1, status="finalizado")
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-baixar-icp@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_cancelado_retorna_409(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    client_autenticado.post(f"/documentos/{doc_id}/cancelar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp", follow_redirects=False)
    assert resp.status_code == 409


def test_baixar_icp_sem_assinatura_retorna_404(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp", follow_redirects=False)
    assert resp.status_code == 404


def test_baixar_icp_retorna_pdf_com_content_disposition_attachment(client_autenticado, db_conn_com_dados, tmp_path):
    """Espelha test_download_icp_content_disposition_e_inline: baixar-icp força
    download (attachment), ao contrário de download-icp (inline)."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF-1.4 icp")
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path):
        resp = client_autenticado.get(f"/documentos/{doc_id}/baixar-icp", follow_redirects=False)
    assert resp.status_code == 200
    assert "application/pdf" in resp.headers.get("content-type", "")
    assert resp.content == b"%PDF-1.4 icp"
    assert resp.headers.get("content-disposition", "").startswith("attachment")


# ── GET visualizar com contexto ICP ──────────────────────────────────────────


def test_visualizar_assinado_com_certificado_exibe_botao_icp(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with (
        patch("app.routers.documentos.repo_cert.tem_certificado_ativo", return_value=True),
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None),
    ):
        resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "Assinar com ICP-Brasil" in resp.text


def test_visualizar_assinado_com_assinatura_icp_exibe_download(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF")
    with (
        patch("app.routers.documentos.repo_cert.tem_certificado_ativo", return_value=False),
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path),
    ):
        resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "Ver PDF assinado (ICP-Brasil)" in resp.text


# Item 25.7: com o certificado vencido o botão de assinar some e a página manda importar um novo.
@pytest.mark.parametrize(("dias", "vencido"), [(-1, True), (365, False)], ids=["vencido", "valido"])
def test_visualizar_finalizado_com_certificado_vencido_esconde_assinar_e_avisa(
    client_autenticado, db_conn_com_dados, dias, vencido
):
    from datetime import timedelta

    from app.utils import agora

    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    dono = db_conn_com_dados.execute("SELECT usuario_id FROM documentos WHERE id = ?", (int(doc_id),)).fetchone()[0]
    db_conn_com_dados.execute(
        "INSERT INTO certificados_icp (usuario_id, tipo, titular, thumbprint, validade_ate) "
        "VALUES (?, 'a1', 'Prof', 'ab12', ?)",
        (dono, (agora().date() + timedelta(days=dias)).isoformat()),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/documentos/{doc_id}")

    assert resp.status_code == 200
    assert ('id="modal-assinar-icp"' in resp.text) is not vencido
    assert ("certificado digital ICP-Brasil está vencido" in resp.text) is vencido


def test_visualizar_botao_verificar_abre_em_nova_aba(client_autenticado, db_conn_com_dados):
    """D3: a página de destino agora tem layout próprio, sem sidebar para retornar."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/verificar?hash=' in resp.text
    inicio = resp.text.index(f'href="/documentos/{doc_id}/verificar?hash=')
    trecho = resp.text[inicio : inicio + 200]
    assert 'target="_blank"' in trecho
    assert 'rel="noopener"' in trecho


# ── link "Verificar" com hash (fix link interno sem hash) ───────────────────


def test_visualizar_assinado_link_verificar_inclui_hash(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/verificar?hash={hash_real}"' in resp.text


def test_visualizar_assinado_link_verificar_leva_a_autenticidade_confirmada(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    db_conn_com_dados.execute("UPDATE documentos SET status = 'assinado' WHERE id = ?", (int(doc_id),))
    db_conn_com_dados.commit()
    href = f"/documentos/{doc_id}/verificar?hash={hash_real}"
    resp = client_autenticado.get(href)
    assert resp.status_code == 200
    assert "Documento autêntico." in resp.text


def test_visualizar_assinado_sem_hash_link_verificar_sem_query_string(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    db_conn_com_dados.execute(
        "UPDATE documentos SET status = 'assinado', hash_assinatura = NULL WHERE id = ?", (int(doc_id),)
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/verificar"' in resp.text
    assert f'href="/documentos/{doc_id}/verificar?hash=' not in resp.text


# ── GET verificar — com ICP info ─────────────────────────────────────────────


def test_verificar_exibe_info_icp_quando_disponivel(client_autenticado, db_conn_com_dados, tmp_path):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF")
    icp_info = {
        "titular": "DR TESTE:CPF:12345678900",
        "assinado_em": "2026-06-21T14:30:00",
        "campo": "Signature",
    }
    with (
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path),
        patch("app.routers.documentos.svc_icp.ler_info_assinatura_icp", return_value=icp_info),
    ):
        resp = client_autenticado.get(f"/documentos/{doc_id}/verificar")
    assert resp.status_code == 200
    assert "DR TESTE:CPF:12345678900" in resp.text
    assert "Assinatura Digital ICP-Brasil" in resp.text
    assert f"/documentos/{doc_id}/baixar-icp" in resp.text
    assert "download" in resp.text


def test_verificar_botao_baixar_icp_propaga_hash(client_autenticado, db_conn_com_dados, tmp_path):
    """D4: sem propagar o hash, o botão falharia (404) para o visitante anônimo."""
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    hash_real = db_conn_com_dados.execute(
        "SELECT hash_assinatura FROM documentos WHERE id = ?", (int(doc_id),)
    ).fetchone()[0]
    fake_path = tmp_path / "icp.pdf"
    fake_path.write_bytes(b"%PDF")
    icp_info = {"titular": "DR TESTE", "assinado_em": None, "campo": "Signature"}
    with (
        patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=fake_path),
        patch("app.routers.documentos.svc_icp.ler_info_assinatura_icp", return_value=icp_info),
    ):
        resp = client_autenticado.get(f"/documentos/{doc_id}/verificar?hash={hash_real}")
    assert resp.status_code == 200
    assert f'href="/documentos/{doc_id}/baixar-icp?hash={hash_real}"' in resp.text


def test_verificar_sem_assinatura_icp_nao_exibe_secao_icp(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    with patch("app.routers.documentos.svc_icp.obter_caminho_icp", return_value=None):
        resp = client_autenticado.get(f"/documentos/{doc_id}/verificar")
    assert resp.status_code == 200
    assert "Assinatura Digital ICP-Brasil" not in resp.text
    assert "baixar-icp" not in resp.text


# ── gateway contextual por pessoa ──────────────────────────────────────────────


def test_gateway_pessoa_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/pessoa/9999")
    assert resp.status_code == 404


def test_gateway_pessoa_sem_documentos_redireciona_para_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/pessoa/2", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/documentos/novo?pessoa_id=2&ret_pessoa_id=2"


def test_gateway_pessoa_com_documentos_retorna_200_sem_coluna_pessoa(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2")
    assert resp.status_code == 200
    assert "<th>Pessoa</th>" not in resp.text
    assert "Declaração" in resp.text


def test_gateway_pessoa_buscar_nao_filtra_por_nome(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2/buscar?q=NomeQueNaoBateComTitulo")
    assert resp.status_code == 200
    assert "Declaração" not in resp.text
    resp2 = client_autenticado.get("/documentos/pessoa/2/buscar?q=Declaração")
    assert "Declaração" in resp2.text


# ── ret_pessoa_id: retorno contextual em finalizar/reabrir/remover/cancelar ────


def test_finalizar_com_ret_pessoa_id_permanece_na_pagina_do_documento(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/finalizar",
        data={"ret_page": "1", "ret_pessoa_id": "38"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == f"/documentos/{doc_id}?ok=1&ret_page=1&ret_page_size=0&ret_pessoa_id=38"


def test_reabrir_com_ret_pessoa_id_redireciona_para_lista_pessoa(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/reabrir",
        data={"ret_pessoa_id": "2"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1"


def test_remover_com_ret_pessoa_id_redireciona_para_lista_pessoa(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/remover",
        data={"ret_pessoa_id": "2"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1"


def test_cancelar_com_ret_pessoa_id_redireciona_para_lista_pessoa(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/cancelar",
        data={"ret_pessoa_id": "2"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1"


# ── ret_pessoa_id / pessoa_id: campo pessoa oculto no fluxo contextual ─────────


def test_get_novo_com_pessoa_id_oculta_campo_de_busca_e_exibe_nome(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/novo?pessoa_id=2&ret_pessoa_id=2")
    assert resp.status_code == 200
    assert 'id="pessoa-busca"' not in resp.text
    assert "Paciente Teste" in resp.text
    assert 'name="pessoa_id" id="pessoa-doc-id" value="2"' in resp.text


def test_get_novo_com_pessoa_id_inexistente_retorna_404(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/novo?pessoa_id=9999")
    assert resp.status_code == 404


def test_get_novo_sem_pessoa_id_mantem_campo_de_busca(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/novo")
    assert resp.status_code == 200
    assert 'id="pessoa-busca"' in resp.text


def test_post_novo_com_ret_pessoa_id_repassa_no_redirect(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Conteúdo.</p>", "ret_pessoa_id": "2"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    doc_id = resp.headers["location"].split("/")[2]
    assert resp.headers["location"] == f"/documentos/{doc_id}/editar?ret_pessoa_id=2"


def test_get_editar_com_ret_pessoa_id_oculta_campo_de_busca(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar?ret_pessoa_id=2")
    assert resp.status_code == 200
    assert 'id="pessoa-busca"' not in resp.text
    assert "Paciente Teste" in resp.text


def test_get_editar_sem_ret_pessoa_id_mantem_campo_de_busca(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert 'id="pessoa-busca"' in resp.text


def test_visualizar_com_ret_pessoa_id_botao_voltar_aponta_para_lista_pessoa(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}?ret_pessoa_id=2")
    assert resp.status_code == 200
    assert 'href="/documentos/pessoa/2"' in resp.text


# ── gateway: fallback do botão ← Voltar quando ret_source/ret_id ausentes ──────


def test_gateway_pessoa_sem_ret_source_resolve_para_paciente(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2")
    assert resp.status_code == 200
    assert 'href="/pacientes/1"' in resp.text


def test_gateway_pessoa_sem_paciente_vinculado_resolve_para_pessoa(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Sem Paciente', '33333333333', 's@s.com')"
    )
    db_conn_com_dados.commit()
    pessoa_id = db_conn_com_dados.execute("SELECT id FROM pessoas WHERE nome_completo = 'Sem Paciente'").fetchone()[
        "id"
    ]
    _criar_doc(client_autenticado, pessoa_id=str(pessoa_id))
    resp = client_autenticado.get(f"/documentos/pessoa/{pessoa_id}")
    assert resp.status_code == 200
    assert f'href="/pessoas/{pessoa_id}"' in resp.text


def test_gateway_pessoa_com_ret_source_paciente_usa_ret_id(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2?ret_source=paciente&ret_id=1")
    assert resp.status_code == 200
    assert 'href="/pacientes/1"' in resp.text


def test_gateway_pessoa_com_ret_source_atendimento_usa_ret_id(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2?ret_source=atendimento&ret_id=5")
    assert resp.status_code == 200
    assert 'href="/atendimento/5"' in resp.text


# ── ret_source/ret_id: sobrevivem a um segundo hop de navegação ────────────────


def test_gateway_pessoa_buscar_repassa_ret_source_nos_links_de_acao(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2/buscar?ret_source=atendimento&ret_id=5")
    assert resp.status_code == 200
    assert (
        f"/documentos/{doc_id}/editar?ret_page=1&ret_page_size=5&ret_pessoa_id=2&ret_source=atendimento&ret_id=5"
        in resp.text
    )


def test_get_novo_com_ret_source_expoe_hidden_input(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/novo?pessoa_id=2&ret_pessoa_id=2&ret_source=atendimento&ret_id=5")
    assert resp.status_code == 200
    assert 'name="ret_source" value="atendimento"' in resp.text
    assert 'name="ret_id" value="5"' in resp.text


def test_post_novo_com_ret_source_repassa_no_redirect(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={
            "titulo": "Declaração",
            "pessoa_id": "2",
            "conteudo": "<p>Conteúdo.</p>",
            "ret_pessoa_id": "2",
            "ret_source": "atendimento",
            "ret_id": "5",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    doc_id = resp.headers["location"].split("/")[2]
    assert resp.headers["location"] == f"/documentos/{doc_id}/editar?ret_pessoa_id=2&ret_source=atendimento&ret_id=5"


def test_ciclo_completo_editar_preserva_ret_source_ate_voltar(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado, pessoa_id="2")

    resp_gateway = client_autenticado.get("/documentos/pessoa/2?ret_source=atendimento&ret_id=5")
    assert resp_gateway.status_code == 200
    link_editar = (
        f"/documentos/{doc_id}/editar?ret_page=1&ret_page_size=5&ret_pessoa_id=2&ret_source=atendimento&ret_id=5"
    )
    assert link_editar in resp_gateway.text

    resp_editar = client_autenticado.get(link_editar)
    assert resp_editar.status_code == 200
    assert 'href="/documentos/pessoa/2?ret_source=atendimento&ret_id=5"' in resp_editar.text
    assert 'name="ret_source" value="atendimento"' in resp_editar.text
    assert 'name="ret_id" value="5"' in resp_editar.text

    resp_voltar = client_autenticado.get("/documentos/pessoa/2?ret_source=atendimento&ret_id=5")
    assert resp_voltar.status_code == 200
    assert 'href="/atendimento/5"' in resp_voltar.text


def test_visualizar_com_ret_source_botao_voltar_aponta_para_atendimento(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}?ret_pessoa_id=2&ret_source=atendimento&ret_id=5")
    assert resp.status_code == 200
    assert 'href="/documentos/pessoa/2?ret_source=atendimento&ret_id=5"' in resp.text
    assert 'name="ret_source" value="atendimento"' in resp.text
    assert 'name="ret_id" value="5"' in resp.text


def test_finalizar_com_ret_source_preserva_no_redirect_e_resolve_voltar_atendimento(
    client_autenticado, db_conn_com_dados
):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/finalizar",
        data={"ret_page": "1", "ret_pessoa_id": "2", "ret_source": "atendimento", "ret_id": "5"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    redirect_url = resp.headers["HX-Redirect"]
    assert (
        redirect_url
        == f"/documentos/{doc_id}?ok=1&ret_page=1&ret_page_size=0&ret_pessoa_id=2&ret_source=atendimento&ret_id=5"
    )

    resp_voltar = client_autenticado.get(redirect_url)
    assert resp_voltar.status_code == 200
    assert 'href="/documentos/pessoa/2?ret_source=atendimento&ret_id=5"' in resp_voltar.text


def test_finalizar_com_ret_source_paciente_preserva_no_redirect_e_resolve_voltar_paciente(
    client_autenticado, db_conn_com_dados
):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/finalizar",
        data={"ret_page": "1", "ret_pessoa_id": "2", "ret_source": "paciente", "ret_id": "1"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    redirect_url = resp.headers["HX-Redirect"]
    assert (
        redirect_url
        == f"/documentos/{doc_id}?ok=1&ret_page=1&ret_page_size=0&ret_pessoa_id=2&ret_source=paciente&ret_id=1"
    )

    resp_voltar = client_autenticado.get(redirect_url)
    assert resp_voltar.status_code == 200
    assert 'href="/documentos/pessoa/2?ret_source=paciente&ret_id=1"' in resp_voltar.text


def test_reabrir_com_ret_source_preserva_no_redirect(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/reabrir",
        data={"ret_pessoa_id": "2", "ret_source": "atendimento", "ret_id": "5"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1&ret_source=atendimento&ret_id=5"


def test_remover_com_ret_source_preserva_no_redirect(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/remover",
        data={"ret_pessoa_id": "2", "ret_source": "atendimento", "ret_id": "5"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1&ret_source=atendimento&ret_id=5"


def test_cancelar_com_ret_source_preserva_no_redirect(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/cancelar",
        data={"ret_pessoa_id": "2", "ret_source": "atendimento", "ret_id": "5"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.headers["HX-Redirect"] == "/documentos/pessoa/2?ok=1&ret_source=atendimento&ret_id=5"


# ── labels de status legíveis ─────────────────────────────────────────────────


def test_buscar_exibe_label_status_em_portugues(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado)
    resp = client_autenticado.get("/documentos/buscar")
    assert resp.status_code == 200
    assert "Rascunho" in resp.text
    assert ">rascunho<" not in resp.text


def test_visualizar_exibe_label_status_em_portugues(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "Rascunho" in resp.text
    assert ">rascunho<" not in resp.text


def test_visualizar_finalizado_exibe_label_finalizado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    client_autenticado.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "Finalizado" in resp.text
    assert ">finalizado<" not in resp.text


# ── Área B: validação de conteúdo em documentos ───────────────────────────────


def test_novo_documento_conteudo_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_novo_documento_conteudo_quill_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_editar_documento_conteudo_vazio_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_editar_documento_conteudo_quill_vazio_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_editar_documento_conteudo_valido_retorna_303(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Texto real.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_post_editar_persiste_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Texto real.</p>", "fonte_cabecalho": "pj"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "pj"


def test_post_editar_sem_pj_ativa_normaliza_para_auto(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Texto real.</p>", "fonte_cabecalho": "pj"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "auto"


# ── Área C: validação de campos em modelos de documentos ─────────────────────


def _criar_modelo_doc_via_router(client, db_conn):
    r = client.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    return db_conn.execute("SELECT id FROM documento_modelos ORDER BY id DESC LIMIT 1").fetchone()["id"]


def test_novo_modelo_doc_descricao_vazia_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "", "tipos_compativeis": "laudo", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "descrição" in resp.text.lower()


def test_novo_modelo_doc_tipos_vazios_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "tipos" in resp.text.lower()


def test_novo_modelo_doc_conteudo_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_novo_modelo_doc_conteudo_quill_vazio_retorna_422(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": "<p><br></p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_novo_modelo_doc_valido_retorna_303(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": "<p>Texto real.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_editar_modelo_doc_descricao_vazia_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={"titulo": "Modelo", "descricao": "", "tipos_compativeis": "laudo", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "descrição" in resp.text.lower()


def test_editar_modelo_doc_tipos_vazios_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "", "conteudo": "<p>Texto.</p>"},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "tipos" in resp.text.lower()


def test_editar_modelo_doc_conteudo_vazio_retorna_422_com_template(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 422
    assert "conteúdo" in resp.text.lower()


def test_editar_modelo_doc_valido_retorna_303(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={
            "titulo": "Modelo atualizado",
            "descricao": "Nova desc",
            "tipos_compativeis": "laudo",
            "conteudo": "<p>Novo texto.</p>",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303


# ── RBAC: só administrador altera fonte_cabecalho (D4/D5/D6, Lote 3) ───────────


def _trocar_papel(client, db_conn, papel, email):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn, papel, email)
    client.cookies.set("qion_session", criar_cookie_sessao(uid))
    return uid


def test_post_novo_modelo_colaborador_nao_altera_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)  # PJ do administrador (usuario 1)
    _trocar_papel(client_autenticado, db_conn_com_dados, "colaborador", "colab-fc1@teste.com")
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={
            "titulo": "Modelo",
            "descricao": "Desc",
            "tipos_compativeis": "laudo",
            "conteudo": "<p>x</p>",
            "fonte_cabecalho": "pj",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documento_modelos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["fonte_cabecalho"] == "auto"


def test_post_editar_modelo_colaborador_preserva_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE documento_modelos SET fonte_cabecalho='pj' WHERE id=?", (mid,))
    db_conn_com_dados.commit()
    _trocar_papel(client_autenticado, db_conn_com_dados, "colaborador", "colab-fc2@teste.com")
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={
            "titulo": "Modelo editado",
            "descricao": "Desc",
            "tipos_compativeis": "laudo",
            "conteudo": "<p>y</p>",
            "fonte_cabecalho": "pf",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documento_modelos WHERE id=?", (mid,)).fetchone()
    assert row["fonte_cabecalho"] == "pj"


def test_post_editar_modelo_administrador_altera_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE documento_modelos SET fonte_cabecalho='pj' WHERE id=?", (mid,))
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={
            "titulo": "Modelo editado",
            "descricao": "Desc",
            "tipos_compativeis": "laudo",
            "conteudo": "<p>y</p>",
            "fonte_cabecalho": "pf",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documento_modelos WHERE id=?", (mid,)).fetchone()
    assert row["fonte_cabecalho"] == "pf"


def test_post_novo_documento_profissional_nao_altera_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)  # PJ do administrador (usuario 1) — D6: tem_pj passa a refletir isso
    _trocar_papel(client_autenticado, db_conn_com_dados, "profissional", "prof-fc1@teste.com")
    resp = client_autenticado.post(
        "/documentos/novo",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>x</p>", "fonte_cabecalho": "pj"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos ORDER BY id DESC LIMIT 1").fetchone()
    assert row["fonte_cabecalho"] == "auto"


def test_post_editar_documento_profissional_preserva_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    _trocar_papel(client_autenticado, db_conn_com_dados, "profissional", "prof-fc2@teste.com")
    doc_id = _criar_doc(client_autenticado)
    db_conn_com_dados.execute("UPDATE documentos SET fonte_cabecalho='pj' WHERE id=?", (doc_id,))
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Texto real.</p>", "fonte_cabecalho": "pf"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "pj"


def test_post_editar_documento_administrador_altera_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    doc_id = _criar_doc(client_autenticado)
    db_conn_com_dados.execute("UPDATE documentos SET fonte_cabecalho='pj' WHERE id=?", (doc_id,))
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Declaração", "pessoa_id": "2", "conteudo": "<p>Texto real.</p>", "fonte_cabecalho": "pf"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT fonte_cabecalho FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    assert row[0] == "pf"


def test_get_novo_modelo_colaborador_oculta_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    _trocar_papel(client_autenticado, db_conn_com_dados, "colaborador", "colab-fc3@teste.com")
    resp = client_autenticado.get("/documentos/modelos/novo")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' not in resp.text


def test_get_novo_modelo_administrador_mostra_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    resp = client_autenticado.get("/documentos/modelos/novo")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' in resp.text


def test_get_editar_modelo_colaborador_oculta_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    _trocar_papel(client_autenticado, db_conn_com_dados, "colaborador", "colab-fc4@teste.com")
    resp = client_autenticado.get(f"/documentos/modelos/{mid}/editar")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' not in resp.text


def test_get_editar_modelo_administrador_mostra_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.get(f"/documentos/modelos/{mid}/editar")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' in resp.text


def test_get_editar_documento_profissional_oculta_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)  # PJ do administrador (usuario 1), não do profissional
    _trocar_papel(client_autenticado, db_conn_com_dados, "profissional", "prof-fc3@teste.com")
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' not in resp.text


def test_get_editar_documento_administrador_mostra_bloco_fonte_cabecalho(client_autenticado, db_conn_com_dados):
    _ativar_pj(db_conn_com_dados)
    doc_id = _criar_doc(client_autenticado)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' in resp.text


def test_get_novo_modelo_colaborador_com_pj_propria_ainda_oculta_bloco(client_autenticado, db_conn_com_dados):
    """D5/D6: mesmo que o colaborador tenha PJ própria vinculada (não a do administrador),
    o bloco fica oculto — visibilidade agora depende do papel, não apenas de tem_pj."""
    uid = _trocar_papel(client_autenticado, db_conn_com_dados, "colaborador", "colab-fc5@teste.com")
    cur = db_conn_com_dados.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '00000000000200', 'PJ Colab')",
        (uid,),
    )
    pj_id = cur.lastrowid
    db_conn_com_dados.execute("UPDATE usuarios SET pj_ativa_id = ? WHERE id = ?", (pj_id, uid))
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/documentos/modelos/novo")
    assert resp.status_code == 200
    assert 'name="fonte_cabecalho"' not in resp.text


# ── busca por profissional responsável (q_profissional) ────────────────────────


def test_buscar_documentos_filtra_por_q_profissional(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "docprof@teste.com")
    db_conn_com_dados.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (?, 'CRM-777')", (outro_id,))
    db_conn_com_dados.commit()
    _criar_documento_de(db_conn_com_dados, 1)
    _criar_documento_de(db_conn_com_dados, outro_id)
    resp = client_autenticado.get("/documentos/buscar", params={"q_profissional": "CRM-777"})
    assert resp.status_code == 200
    assert resp.text.count('id="doc-row-') == 1


def test_lista_documentos_mostra_linha_secundaria_profissional(client_autenticado, db_conn_com_dados):
    _criar_documento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get("/documentos/")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_documentos_index_labels_de_data_tem_for_e_sem_style_inline(client_autenticado):
    resp = client_autenticado.get("/documentos/")
    assert 'for="doc-data-inicio"' in resp.text
    assert 'for="doc-data-fim"' in resp.text
    assert 'style="cursor:pointer' not in resp.text
    assert 'style="opacity:' not in resp.text


def test_documentos_lista_pessoa_labels_de_data_tem_for_e_sem_style_inline(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado, pessoa_id="2")
    resp = client_autenticado.get("/documentos/pessoa/2")
    assert resp.status_code == 200
    assert 'for="doc-pessoa-data-inicio"' in resp.text
    assert 'for="doc-pessoa-data-fim"' in resp.text
    assert 'style="cursor:pointer' not in resp.text
    assert 'style="opacity:' not in resp.text


def test_editor_edicao_mostra_profissional_desabilitado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_documento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert 'id="profissional-responsavel-display"' in resp.text
    assert 'for="profissional-responsavel-display"' in resp.text
    assert "disabled" in resp.text
    assert 'name="usuario_id_responsavel"' not in resp.text
    assert "Profissional Teste" in resp.text


def test_visualizar_documento_mostra_profissional_como_primeiro_item(client_autenticado, db_conn_com_dados):
    doc_id = _criar_documento_de(db_conn_com_dados, 1)
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    idx_prof = resp.text.index("Profissional:")
    idx_pessoa = resp.text.index("Pessoa:")
    assert idx_prof < idx_pessoa


# ── Modal "Enviar via WhatsApp" por finalidade (Lote 5) ────────────────────────


def _criar_template_wapp(db, finalidade, componentes='[{"type": "HEADER"}, {"type": "BODY"}]'):
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', ?, ?)
        """,
        (finalidade, finalidade, componentes, finalidade),
    )
    db.commit()


def _finalizar(client, doc_id):
    client.post(f"/documentos/{doc_id}/finalizar", follow_redirects=False)


class TestModalEnviarWhatsappPorFinalidade:
    def test_sem_finalidade_configurada_mostra_alerta_e_botao_desabilitado(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Nenhuma finalidade de envio de documento configurada" in resp.text
        assert 'id="btn-confirmar-envio-wapp"' in resp.text
        assert 'id="wapp-finalidade"' not in resp.text

    def test_apenas_envio_documento_configurado_mostra_1_opcao(self, client_autenticado, db_conn_com_dados):
        _criar_template_wapp(db_conn_com_dados, "envio_documento")
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Envio de Documento sem Aceite" in resp.text
        assert "Envio de Documento com Aceite" not in resp.text

    def test_ambas_finalidades_configuradas_mostra_2_opcoes(self, client_autenticado, db_conn_com_dados):
        _criar_template_wapp(db_conn_com_dados, "envio_documento")
        _criar_template_wapp(db_conn_com_dados, "envio_documento_aceite")
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Envio de Documento sem Aceite" in resp.text
        assert "Envio de Documento com Aceite" in resp.text

    def test_sem_finalidade_configurada_oculta_botao_enviar_via_whatsapp(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert 'data-modal-open="modal-enviar-whatsapp"' not in resp.text
        assert "Nenhum modelo aprovado vinculado" in resp.text

    def test_com_finalidade_configurada_exibe_botao_enviar_via_whatsapp(self, client_autenticado, db_conn_com_dados):
        _criar_template_wapp(db_conn_com_dados, "envio_documento")
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert 'data-modal-open="modal-enviar-whatsapp"' in resp.text
        assert "Nenhum modelo aprovado vinculado" not in resp.text

    def test_post_enviar_whatsapp_com_finalidade_valida(self, client_autenticado, db_conn_com_dados):
        db_conn_com_dados.execute("UPDATE pessoas SET telefone = '+5511988887777' WHERE id = 2")
        db_conn_com_dados.commit()
        _criar_template_wapp(db_conn_com_dados, "envio_documento")
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        arq_id = db_conn_com_dados.execute(
            "SELECT id FROM documentos_arquivos WHERE documento_id = ?", (doc_id,)
        ).fetchone()["id"]

        resp = client_autenticado.post(
            f"/documentos/{doc_id}/enviar-whatsapp",
            data={"arquivo_id": arq_id, "finalidade": "envio_documento", "agendado_para": ""},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

        row = db_conn_com_dados.execute(
            "SELECT finalidade, template_nome FROM mensagem_fila WHERE doc_arquivo_id = ?", (arq_id,)
        ).fetchone()
        assert row["finalidade"] == "envio_documento"
        assert row["template_nome"] == "envio_documento"

    def test_post_enviar_whatsapp_com_finalidade_invalida_retorna_422(self, client_autenticado, db_conn_com_dados):
        _criar_template_wapp(db_conn_com_dados, "envio_documento")
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        arq_id = db_conn_com_dados.execute(
            "SELECT id FROM documentos_arquivos WHERE documento_id = ?", (doc_id,)
        ).fetchone()["id"]

        resp = client_autenticado.post(
            f"/documentos/{doc_id}/enviar-whatsapp",
            data={"arquivo_id": arq_id, "finalidade": "mensagem_livre", "agendado_para": ""},
        )
        assert resp.status_code == 422


class TestBadgeAceiteDocumento:
    def test_sem_aceite_nao_mostra_badge(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Aceite registrado via WhatsApp" not in resp.text

    def test_com_aceite_mostra_badge(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        db_conn_com_dados.execute(
            "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade) VALUES (1, '', 'envio_documento_aceite')"
        )
        mid = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
        db_conn_com_dados.execute(
            "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
            "VALUES (?, ?, 'wamid-badge', '5511999999999')",
            (doc_id, mid),
        )
        db_conn_com_dados.commit()
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Aceite registrado via WhatsApp" in resp.text

    def test_aceite_aparece_antes_do_conteudo(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        mid = _enfileirar_envio_aceite(db_conn_com_dados, doc_id, "enviado", enviado_em="2026-11-24 12:00:00")
        db_conn_com_dados.execute(
            "INSERT INTO documento_aceites (documento_id, mensagem_fila_id, wamid, numero) "
            "VALUES (?, ?, 'wamid-ordem', '5511999999999')",
            (doc_id, mid),
        )
        db_conn_com_dados.commit()
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Aguardando aceite" not in resp.text
        assert resp.text.index("Aceite registrado via WhatsApp") < resp.text.index("bordered-box rich-content")

    def test_enviado_entregue_sem_aceite_mostra_aguardando(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(
            db_conn_com_dados,
            doc_id,
            "enviado",
            enviado_em="2026-11-24 12:00:00",
            entregue_em="2026-11-24 12:01:00",
        )
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Aguardando aceite" in resp.text
        assert "Enviado em 24/11/2026 09:00, entregue em 24/11/2026 09:01." in resp.text
        assert "A pessoa ainda não tocou em “Concordar”." in resp.text

    def test_enviado_lido_mostra_so_a_leitura(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(
            db_conn_com_dados,
            doc_id,
            "enviado",
            enviado_em="2026-11-24 12:00:00",
            entregue_em="2026-11-24 12:01:00",
            lido_em="2026-11-24 12:05:00",
        )
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Enviado em 24/11/2026 09:00, lido em 24/11/2026 09:05." in resp.text
        assert "entregue em" not in resp.text

    def test_pendente_mostra_envio_programado(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(db_conn_com_dados, doc_id, "pendente")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Envio programado" in resp.text
        assert "programado para 25/11/2026 09:30." in resp.text

    def test_falhou_mostra_envio_nao_concluido(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(db_conn_com_dados, doc_id, "falhou")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Envio não concluído" in resp.text
        assert "Use “Enviar via WhatsApp” para enviar de novo." in resp.text

    def test_so_envio_cancelado_nao_mostra_cartao(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(db_conn_com_dados, doc_id, "cancelado")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Aceite pelo WhatsApp" not in resp.text


class TestCartaoEnvioDocumento:
    def test_enviado_sem_confirmacao_mostra_enviado(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(db_conn_com_dados, doc_id, "enviado", enviado_em="2026-11-24 12:00:00")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Envio pelo WhatsApp" in resp.text
        assert 'status-enviado">Enviado</span>' in resp.text
        assert "Enviado em 24/11/2026 09:00." in resp.text
        assert "Aceite pelo WhatsApp" not in resp.text

    def test_enviado_entregue_mostra_entregue(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(
            db_conn_com_dados,
            doc_id,
            "enviado",
            enviado_em="2026-11-24 12:00:00",
            entregue_em="2026-11-24 12:01:00",
        )
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert 'status-entregue">Entregue</span>' in resp.text
        assert "Enviado em 24/11/2026 09:00, entregue em 24/11/2026 09:01." in resp.text

    def test_enviado_lido_mostra_lido(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(
            db_conn_com_dados,
            doc_id,
            "enviado",
            enviado_em="2026-11-24 12:00:00",
            entregue_em="2026-11-24 12:01:00",
            lido_em="2026-11-24 12:05:00",
        )
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert 'status-lido">Lido</span>' in resp.text
        assert "Enviado em 24/11/2026 09:00, lido em 24/11/2026 09:05." in resp.text
        assert "entregue em" not in resp.text

    def test_pendente_mostra_envio_programado(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(db_conn_com_dados, doc_id, "pendente")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "O envio do documento está na fila, programado para 25/11/2026 09:30." in resp.text

    def test_falhou_mostra_envio_nao_concluido(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(db_conn_com_dados, doc_id, "falhou")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Envio pelo WhatsApp" in resp.text
        assert "Envio não concluído" in resp.text
        assert "O documento não chegou à pessoa." in resp.text

    def test_so_envio_cancelado_nao_mostra_cartao(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_documento(db_conn_com_dados, doc_id, "cancelado")
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert resp.status_code == 200
        assert "Envio pelo WhatsApp" not in resp.text

    def test_com_os_dois_envios_mostra_os_dois_cartoes_antes_do_conteudo(self, client_autenticado, db_conn_com_dados):
        doc_id = _criar_doc(client_autenticado)
        _finalizar(client_autenticado, doc_id)
        _enfileirar_envio_aceite(db_conn_com_dados, doc_id, "enviado", enviado_em="2026-11-24 12:00:00")
        _enfileirar_envio_documento(
            db_conn_com_dados,
            doc_id,
            "enviado",
            enviado_em="2026-11-24 13:00:00",
            lido_em="2026-11-24 13:05:00",
        )
        resp = client_autenticado.get(f"/documentos/{doc_id}")
        assert "Aguardando aceite" in resp.text
        assert "Enviado em 24/11/2026 10:00, lido em 24/11/2026 10:05." in resp.text
        pos_aceite = resp.text.index('id="cartao-aceite-whatsapp"')
        pos_envio = resp.text.index('id="cartao-envio-whatsapp"')
        assert pos_aceite < pos_envio < resp.text.index("bordered-box rich-content")


def _enfileirar_envio_aceite(db, doc_id, status, enviado_em=None, entregue_em=None, lido_em=None):
    return _enfileirar_envio_fila(db, doc_id, "envio_documento_aceite", status, enviado_em, entregue_em, lido_em)


def _enfileirar_envio_documento(db, doc_id, status, enviado_em=None, entregue_em=None, lido_em=None):
    return _enfileirar_envio_fila(db, doc_id, "envio_documento", status, enviado_em, entregue_em, lido_em)


def _enfileirar_envio_fila(db, doc_id, finalidade, status, enviado_em, entregue_em, lido_em):
    arq_id = db.execute("SELECT id FROM documentos_arquivos WHERE documento_id = ?", (doc_id,)).fetchone()["id"]
    db.execute(
        "INSERT INTO mensagem_fila (usuario_id, corpo, finalidade, status, doc_arquivo_id, agendado_para, "
        "enviado_em, entregue_em, lido_em) "
        "VALUES (1, '', ?, ?, ?, '2026-11-25T09:30:00', ?, ?, ?)",
        (finalidade, status, arq_id, enviado_em, entregue_em, lido_em),
    )
    mensagem_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.commit()
    return mensagem_id


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_documentos_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado)
    resp = client_autenticado.get("/documentos/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_documentos_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado)
    resp = client_autenticado.get("/documentos/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_documentos_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _criar_doc(client_autenticado)
    resp = client_autenticado.get("/documentos/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_lista_modelos_documento_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _criar_modelo_doc(db_conn_com_dados, titulo="PS Modelo Doc")
    resp = client_autenticado.get("/documentos/modelos/buscar-lista", params={"q": "PS Modelo Doc"})
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_lista_modelos_documento_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _criar_modelo_doc(db_conn_com_dados, titulo="PS Modelo Doc2")
    resp = client_autenticado.get("/documentos/modelos/buscar-lista", params={"q": "PS Modelo Doc2", "page_size": 20})
    assert '<option value="20" selected>20</option>' in resp.text


def test_gateway_pessoa_buscar_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    doc = db_conn_com_dados.execute("SELECT pessoa_id FROM documentos WHERE id = ?", (doc_id,)).fetchone()
    resp = client_autenticado.get(f"/documentos/pessoa/{doc['pessoa_id']}/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


# ── ret_page_size (Lote 2) ──────────────────────────────────────────────────────


def test_editar_documento_preserva_page_size_no_retorno(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)

    resp = client_autenticado.get(f"/documentos/{doc_id}/editar?ret_page=1&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text

    resp2 = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={
            "titulo": "Doc Editado",
            "conteudo": "<p>Editado.</p>",
            "pessoa_id": "2",
            "ret_page": "1",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 303
    assert "ret_page_size=20" in resp2.headers["location"]


# ── ret_page_size — fluxo de edição de Modelos de Documento ─────────────────────


def test_get_editar_modelo_com_ret_context_preenche_hidden_field_e_cancel_url(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.get(f"/documentos/modelos/{mid}/editar?ret_page=2&ret_q=laudo&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page_size" value="20"' in resp.text
    assert "page=2" in resp.text
    assert "page_size=20" in resp.text
    assert "q=laudo" in resp.text


def test_post_editar_modelo_sucesso_redireciona_preservando_ret_page_size(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={
            "titulo": "Modelo atualizado",
            "descricao": "Nova desc",
            "tipos_compativeis": "laudo",
            "conteudo": "<p>Texto atualizado.</p>",
            "ret_page": "2",
            "ret_q": "laudo",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "page_size=20" in resp.headers["location"]


def test_editar_link_na_listagem_de_modelos_inclui_ret_page_size(client_autenticado, db_conn_com_dados):
    _criar_modelo_doc(db_conn_com_dados, titulo="Modelo Link Ret PS")
    resp = client_autenticado.get(
        "/documentos/modelos/buscar-lista", params={"q": "Modelo Link Ret PS", "page_size": 20}
    )
    assert resp.status_code == 200
    assert "ret_page_size=20" in resp.text


# ── limpeza de HTML antes de entregar ao editor (N-01) ────────────────────────

_HTML_ANTIGO_PERIGOSO = '<p>Texto</p><img src="x" onerror="marcaXSS(1)">'


def test_editar_documento_rascunho_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    db_conn_com_dados.execute("UPDATE documentos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, doc_id))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/documentos/{doc_id}/editar")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


def test_editar_modelo_documento_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE documento_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, mid))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/documentos/modelos/{mid}/editar")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


def test_conteudo_interpolado_json_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE documento_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, mid))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/documentos/modelos/{mid}/conteudo-interpolado")
    assert resp.status_code == 200
    html = resp.json()["html"]
    assert "onerror" not in html
    assert "<p>Texto</p>" in html


# ── documento importado: somente leitura (item 24.4, IMP-10) ────────────────


def _criar_doc_importado(client, db):
    doc_id = _criar_doc(client)
    db.execute("UPDATE documentos SET importado = 1 WHERE id = ?", (doc_id,))
    db.commit()
    return doc_id


def test_visualizar_documento_importado_sem_acoes_de_edicao(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.get(f"/documentos/{doc_id}")
    assert resp.status_code == 200
    assert "status-importado" in resp.text
    assert "somente leitura" in resp.text
    assert f"/documentos/{doc_id}/editar" not in resp.text
    assert f'hx-post="/documentos/{doc_id}/finalizar"' not in resp.text
    assert 'id="modal-remover"' not in resp.text


def test_get_editar_e_finalizar_de_importado_redirecionam(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    for rota in ("editar", "finalizar"):
        resp = client_autenticado.get(f"/documentos/{doc_id}/{rota}", follow_redirects=False)
        assert resp.status_code == 303
        assert resp.headers["location"] == f"/documentos/{doc_id}"


def test_post_finalizar_e_remover_de_importado_retornam_409(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    for rota in ("finalizar", "remover"):
        resp = client_autenticado.post(f"/documentos/{doc_id}/{rota}", follow_redirects=False)
        assert resp.status_code == 409


def test_lista_mostra_importado_sem_editar_nem_finalizar(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.get("/documentos/")
    assert resp.status_code == 200
    assert "status-importado" in resp.text
    assert f"/documentos/{doc_id}/editar" not in resp.text
    assert f"/documentos/{doc_id}/finalizar" not in resp.text


def test_lista_documentos_filtro_importado_e_data_original(client_autenticado, db_conn_com_dados):
    nativo = _criar_doc(client_autenticado)
    importado = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    db_conn_com_dados.execute(
        "UPDATE documentos SET data_hora_emissao = '2024-03-05 10:00:00' WHERE id = ?", (importado,)
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/documentos/buscar", params={"status": "importado"})

    assert resp.status_code == 200
    assert f'id="doc-row-{importado}"' in resp.text
    assert f'id="doc-row-{nativo}"' not in resp.text
    assert "05/03/2024" in resp.text
    pagina = client_autenticado.get("/documentos/")
    assert 'name="status" value="importado"' in pagina.text


def test_visualizar_documento_importado_mostra_data_de_emissao_original(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc_importado(client_autenticado, db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE documentos SET data_hora_emissao = '2024-03-05 10:00:00' WHERE id = ?", (doc_id,))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/documentos/{doc_id}")

    assert resp.status_code == 200
    assert "Emitido em: <strong" in resp.text
    assert "05/03/2024" in resp.text


def test_editor_documento_titulo_vem_do_tipo_do_modelo():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "app/static/js/pages/documentos-editor.js").read_text(encoding="utf-8")

    assert "document.getElementById('titulo').value = data.tipos_compativeis;" in js
    assert "getElementById('titulo').value = data.titulo" not in js


def test_form_modelo_doc_campo_tipo_no_singular_com_dica(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/modelos/novo")

    assert resp.status_code == 200
    assert 'for="tipos_compativeis">Tipo</label>' in resp.text
    assert 'placeholder="ex.: Atestado"' in resp.text
    assert "Este texto vira o título do documento e do PDF." in resp.text


def test_lista_modelos_doc_coluna_tipo_no_singular(client_autenticado, db_conn_com_dados):
    _criar_modelo_doc(db_conn_com_dados)

    resp = client_autenticado.get("/documentos/modelos/")

    assert resp.status_code == 200
    assert "<th>Tipo</th>" in resp.text
    assert "Buscar por título ou tipo…" in resp.text
    assert "<th>Tipos</th>" not in resp.text


# ── Salvar / Salvar e sair nos modelos (item 1.91) ───────────────────────────

_RET_DOC = {"ret_page": "2", "ret_q": "laudo", "ret_page_size": "20"}


def _dados_modelo_doc(**extra):
    dados = {"titulo": "Modelo", "descricao": "Desc", "tipos_compativeis": "laudo", "conteudo": "<p>Texto real.</p>"}
    dados.update(extra)
    return dados


def _ultimo_modelo_id_doc(db_conn):
    return db_conn.execute("SELECT MAX(id) AS id FROM documento_modelos").fetchone()["id"]


def test_form_modelo_botoes_salvar_e_salvar_e_sair_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)

    for url in ("/documentos/modelos/novo", f"/documentos/modelos/{mid}/editar"):
        html = client_autenticado.get(url).text
        assert 'name="acao" value="salvar_sair"' in html
        assert ">Salvar e sair<" in html
        assert 'name="acao" value="salvar"' in html
        assert html.index('value="salvar_sair"') < html.index('value="salvar"')


def test_get_novo_modelo_com_ret_preenche_hidden_e_voltar_doc(client_autenticado, db_conn_com_dados):
    import re

    resp = client_autenticado.get("/documentos/modelos/novo?ret_page=3&ret_q=laudo&ret_page_size=20")

    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert re.search(r'href="/documentos/modelos/\?page=3&amp;page_size=20&amp;q=laudo"', resp.text)


def test_lista_modelos_link_novo_leva_ret_doc(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/modelos/?page=1&page_size=20")

    assert resp.status_code == 200
    assert "novo?ret_page=1&" in resp.text
    assert "ret_page_size=20" in resp.text


def test_post_novo_modelo_salvar_vai_para_edicao_do_criado_doc(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo", data=_dados_modelo_doc(acao="salvar", **_RET_DOC), follow_redirects=False
    )

    mid = _ultimo_modelo_id_doc(db_conn_com_dados)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/documentos/modelos/{mid}/editar?ok=1&ret_page=2&ret_page_size=20&ret_q=laudo"


def test_post_novo_modelo_salvar_e_sair_volta_a_lista_com_ret_e_ancora_doc(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo", data=_dados_modelo_doc(acao="salvar_sair", **_RET_DOC), follow_redirects=False
    )

    mid = _ultimo_modelo_id_doc(db_conn_com_dados)
    assert resp.status_code == 303
    destino = f"/documentos/modelos/?ok=1&page=2&page_size=20&q=laudo&_anchor=modelo-row-{mid}"
    assert resp.headers["location"] == destino


def test_post_editar_modelo_salvar_fica_na_tela_com_mensagem_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data=_dados_modelo_doc(acao="salvar", **_RET_DOC),
        follow_redirects=False,
    )

    destino = f"/documentos/modelos/{mid}/editar?ok=1&ret_page=2&ret_page_size=20&ret_q=laudo"
    assert resp.status_code == 303
    assert resp.headers["location"] == destino
    com_ok = client_autenticado.get(destino).text
    assert "Modelo salvo com sucesso." in com_ok
    assert f"_anchor=modelo-row-{mid}" in com_ok
    assert "Modelo salvo com sucesso." not in client_autenticado.get(f"/documentos/modelos/{mid}/editar").text


def test_post_editar_modelo_salvar_e_sair_mantem_destino_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data=_dados_modelo_doc(acao="salvar_sair", **_RET_DOC),
        follow_redirects=False,
    )

    assert resp.status_code == 303
    destino = f"/documentos/modelos/?ok=1&page=2&page_size=20&q=laudo&_anchor=modelo-row-{mid}"
    assert resp.headers["location"] == destino


def test_post_novo_modelo_erro_preserva_ret_e_botoes_doc(client_autenticado, db_conn_com_dados):
    dados = _dados_modelo_doc(conteudo="<p></p>", ret_page="3", ret_q="laudo", ret_page_size="20")

    resp = client_autenticado.post("/documentos/modelos/novo", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert 'value="salvar_sair"' in resp.text


def test_post_editar_modelo_erro_preserva_ret_e_botoes_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)
    dados = _dados_modelo_doc(descricao="", ret_page="3", ret_q="laudo", ret_page_size="20")

    resp = client_autenticado.post(f"/documentos/modelos/{mid}/editar", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="laudo"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert 'value="salvar_sair"' in resp.text


def test_get_editar_modelo_sem_ret_voltar_com_ancora_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.get(f"/documentos/modelos/{mid}/editar")

    assert f'href="/documentos/modelos/?_anchor=modelo-row-{mid}"' in resp.text


def test_post_novo_modelo_erro_reexibe_o_digitado_doc(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/modelos/novo",
        data={
            "titulo": "Atestado digitado",
            "descricao": "",
            "tipos_compativeis": "Atestado",
            "conteudo": "<p>Texto digitado</p>",
        },
    )

    assert resp.status_code == 422
    assert 'value="Atestado digitado"' in resp.text
    assert 'value="Atestado"' in resp.text
    assert "Texto digitado" in resp.text
    assert 'action="/documentos/modelos/novo"' in resp.text
    assert "Novo Modelo" in resp.text
    assert "Editar Modelo" not in resp.text


def test_post_editar_modelo_erro_reexibe_o_digitado_doc(client_autenticado, db_conn_com_dados):
    mid = _criar_modelo_doc_via_router(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/modelos/{mid}/editar",
        data={
            "titulo": "Título novo digitado",
            "descricao": "",
            "tipos_compativeis": "Laudo",
            "conteudo": "<p>Texto novo digitado</p>",
        },
    )

    assert resp.status_code == 422
    assert 'value="Título novo digitado"' in resp.text
    assert "Texto novo digitado" in resp.text
    assert f'action="/documentos/modelos/{mid}/editar"' in resp.text


def test_lista_parcial_modelos_doc_atualiza_link_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get(
        "/documentos/modelos/buscar-lista", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )

    assert resp.status_code == 200
    assert 'id="link-novo-modelo"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    assert 'href="/documentos/modelos/novo?ret_page=1&ret_q=abc&ret_page_size=20"' in resp.text


def test_index_modelos_doc_link_novo_uma_vez_sem_oob(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/documentos/modelos/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-novo-modelo"') == 1
    assert 'hx-swap-oob="true"' not in resp.text


def test_editar_documento_erro_reexibe_o_digitado(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)

    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Título digitado", "conteudo": "<p>Texto digitado</p>", "tipos_compativeis": "Atestado"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Vincular a uma pessoa é obrigatório" in resp.text
    assert 'value="Título digitado"' in resp.text
    assert "Texto digitado" in resp.text
    assert 'value="Atestado"' in resp.text
    assert 'value="Declaração"' not in resp.text
    assert f'action="/documentos/{doc_id}/editar"' in resp.text


def test_editar_documento_erro_mostra_a_pessoa_escolhida(client_autenticado, db_conn_com_dados):
    doc_id = _criar_doc(client_autenticado)
    cur = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Pessoa Escolhida')")
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Título digitado", "pessoa_id": str(cur.lastrowid), "conteudo": "<p><br></p>"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert 'value="Pessoa Escolhida"' in resp.text
    assert f'value="{cur.lastrowid}"' in resp.text
    assert 'value="Título digitado"' in resp.text


def test_form_documento_campo_de_profissional_nao_se_chama_q(client_autenticado):
    resp = client_autenticado.get("/documentos/novo")
    assert resp.status_code == 200
    assert 'name="q_profissional"' in resp.text
    assert resp.text.count('name="q"') == 1


# Item 1.103 do painel Achados de Uso: a recusa de acesso no salvar não reabre o editor.
def test_editar_documento_de_outro_profissional_recusa_sem_reabrir_o_editor(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-1103@teste.com")
    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-1103@teste.com")
    doc_id = _criar_documento_de(db_conn_com_dados, dono_id)

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(outro_id))
    resp = client_autenticado.post(
        f"/documentos/{doc_id}/editar",
        data={"titulo": "Título enviado", "pessoa_id": "2", "conteudo": "<p>Texto enviado.</p>"},
        headers={"sec-fetch-mode": "navigate", "accept": "text/html"},
        follow_redirects=False,
    )

    assert resp.status_code == 403
    assert "Acesso negado" in resp.text
    assert f'action="/documentos/{doc_id}/editar"' not in resp.text
    assert db_conn_com_dados.execute("SELECT titulo FROM documentos WHERE id = ?", (doc_id,)).fetchone()[0] == "Doc"


def test_editar_documento_inexistente_responde_404_sem_reabrir_o_editor(client_autenticado):
    resp = client_autenticado.post(
        "/documentos/999999/editar",
        data={"titulo": "Título enviado", "pessoa_id": "2", "conteudo": "<p>Texto enviado.</p>"},
        headers={"sec-fetch-mode": "navigate", "accept": "text/html"},
        follow_redirects=False,
    )

    assert resp.status_code == 404
    assert "Documento não encontrado" in resp.text
    assert 'action="/documentos/999999/editar"' not in resp.text
