import json
import re
from datetime import datetime

import pytest

from app.repositories import mensageria as repo
from app.services import mensageria as svc


def _seed_mensagem(db, status="pendente", wamid=None) -> int:
    mid = repo.enfileirar(
        {"corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
        1,
        db,
    )
    db.commit()
    if status != "pendente":
        db.execute("UPDATE mensagem_fila SET status=? WHERE id=?", (status, mid))
        db.commit()
    if wamid:
        db.execute("UPDATE mensagem_fila SET wamid=? WHERE id=?", (wamid, mid))
        db.commit()
    return mid


def test_get_fila_profissional_403(client_autenticado, db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/mensageria/fila")
    assert resp.status_code == 403


def test_get_fila_retorna_html(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_fila_buscar_retorna_partial(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/buscar")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_get_fila_nova_retorna_form(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_fila_nova_continua_carregando_script_de_pagina_proprio(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova")
    assert resp.status_code == 200
    assert "/static/js/pages/mensageria-fila-form.js" in resp.text


def test_get_fila_nova_pessoa_id_vazio_200_sem_prefill(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova?pessoa_id=")
    assert resp.status_code == 200


def _seed_template_mensagem_livre(db):
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} - {{3}} - {{4}}"}]', 'mensagem_livre')
        """
    )
    # D4 — mensagem_livre exige opt-in ativo (hard-block síncrono); pessoa_id=2
    # é "Paciente Teste" da fixture db_conn_com_dados, usada por estes testes.
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511999999999', 1, 'manual')"
    )
    db.commit()


def test_post_nova_cria_e_redireciona(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/mensageria/fila"


# ── Lote 6: seleção de profissional responsável ───────────────────────────────


def _criar_profissional(db, email: str) -> int:
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db, "profissional", email)
    db.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (?, 'Teste')", (uid,))
    db.commit()
    return uid


def test_form_nova_mensagem_administrador_mostra_busca_com_default_proprio(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova")
    assert resp.status_code == 200
    assert 'id="profissional-busca"' in resp.text
    assert 'value="Profissional Teste"' in resp.text
    assert 'name="usuario_id_responsavel" id="usuario_id_responsavel"' in resp.text
    assert 'value="1">' in resp.text


def test_administrador_cria_mensagem_para_outro_profissional(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    outro_id = _criar_profissional(db_conn_com_dados, "msgoutro@teste.com")
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={
            "numero_destino": "+5511999999999",
            "corpo": "Oi",
            "usuario_id_responsavel": str(outro_id),
            "pessoa_id": "2",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == outro_id


def test_administrador_sem_profissional_cadastrado_mensagem_obrigado_a_escolher(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("DELETE FROM profissional WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "tipo": "texto", "corpo": "Oi"},
    )
    assert resp.status_code == 422
    assert "Selecione o profissional" in resp.text


def test_post_nova_numero_invalido_422(client_autenticado):
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "invalido", "tipo": "texto", "corpo": "Oi"},
        follow_redirects=False,
    )
    assert resp.status_code == 422


def test_cancelar_pendente_redireciona(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados, status="pendente")
    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/cancelar",
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_cancelar_enviado_retorna_409(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados, status="enviado")
    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/cancelar",
        follow_redirects=False,
    )
    assert resp.status_code == 409


def test_editar_nao_pendente_403(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados, status="enviado")
    resp = client_autenticado.get(
        f"/mensageria/fila/{mid}/editar",
        follow_redirects=False,
    )
    assert resp.status_code == 403


def _valor_campo_responsavel(html: str) -> str:
    return re.search(r'name="usuario_id_responsavel" id="usuario_id_responsavel"\s+value="([^"]*)"', html).group(1)


def _valor_busca_responsavel(html: str) -> str:
    return re.search(r'id="profissional-busca"[^>]*?\svalue="([^"]*)"', html).group(1)


def _post_com_numero_invalido(client, url: str, responsavel_id: int):
    return client.post(
        url,
        data={"numero_destino": "invalido", "corpo": "Oi", "usuario_id_responsavel": str(responsavel_id)},
        follow_redirects=False,
    )


def test_fila_nova_erro_mantem_id_do_profissional_escolhido(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional(db_conn_com_dados, "msgerro@teste.com")
    resp = _post_com_numero_invalido(client_autenticado, "/mensageria/fila/nova", outro_id)
    assert resp.status_code == 422
    assert _valor_campo_responsavel(resp.text) == str(outro_id)
    assert _valor_busca_responsavel(resp.text) == "Usuario profissional"


def test_fila_nova_reenvio_depois_do_erro_grava_no_profissional_escolhido(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    outro_id = _criar_profissional(db_conn_com_dados, "msgreenvio@teste.com")
    erro = _post_com_numero_invalido(client_autenticado, "/mensageria/fila/nova", outro_id)
    assert erro.status_code == 422
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={
            "numero_destino": "+5511999999999",
            "corpo": "Oi",
            "usuario_id_responsavel": _valor_campo_responsavel(erro.text),
            "pessoa_id": "2",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT usuario_id FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    assert row["usuario_id"] == outro_id


def test_fila_nova_erro_com_profissional_invalido_volta_sem_id_e_sem_nome(client_autenticado):
    resp = _post_com_numero_invalido(client_autenticado, "/mensageria/fila/nova", 999999)
    assert resp.status_code == 422
    assert "inválido ou inativo" in resp.text
    assert _valor_campo_responsavel(resp.text) == ""
    assert _valor_busca_responsavel(resp.text) == ""


def test_chat_nova_mensagem_erro_mantem_id_do_profissional_escolhido(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional(db_conn_com_dados, "msgchat@teste.com")
    resp = _post_com_numero_invalido(client_autenticado, "/mensageria/chat/nova-mensagem", outro_id)
    assert resp.headers["HX-Retarget"] == "#modal-nova-mensagem-corpo"
    assert _valor_campo_responsavel(resp.text) == str(outro_id)
    assert _valor_busca_responsavel(resp.text) == "Usuario profissional"


def test_chat_nova_mensagem_erro_com_profissional_invalido_volta_sem_id_e_sem_nome(client_autenticado):
    resp = _post_com_numero_invalido(client_autenticado, "/mensageria/chat/nova-mensagem", 999999)
    assert resp.headers["HX-Retarget"] == "#modal-nova-mensagem-corpo"
    assert _valor_campo_responsavel(resp.text) == ""
    assert _valor_busca_responsavel(resp.text) == ""


# ── busca por profissional responsável (q_profissional) ────────────────────────


def test_buscar_fila_filtra_por_q_profissional(client_autenticado, db_conn_com_dados):
    outro_id = _criar_profissional(db_conn_com_dados, "msgprof@teste.com")
    db_conn_com_dados.execute("UPDATE profissional SET identidade = 'CRM-888' WHERE usuario_id = ?", (outro_id,))
    db_conn_com_dados.commit()
    _seed_mensagem(db_conn_com_dados)
    mid_outro = _seed_mensagem(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE mensagem_fila SET usuario_id = ? WHERE id = ?", (outro_id, mid_outro))
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/fila/buscar", params={"q_profissional": "CRM-888"})
    assert resp.status_code == 200
    assert resp.text.count('id="msg-row-') == 1


def test_lista_fila_mostra_linha_secundaria_profissional(client_autenticado, db_conn_com_dados):
    _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.get("/mensageria/fila")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text


def test_form_editar_mostra_profissional_nao_editavel(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados, status="pendente")
    resp = client_autenticado.get(f"/mensageria/fila/{mid}/editar")
    assert resp.status_code == 200
    assert "Profissional Teste" in resp.text
    assert 'name="usuario_id_responsavel"' not in resp.text


def test_detalhe_fila_mostra_par_profissional(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.get(f"/mensageria/fila/{mid}/ver")
    assert resp.status_code == 200
    assert "Profissional" in resp.text
    assert "Profissional Teste" in resp.text


def test_optin_lista_nome_com_aspas_nao_quebra_atributo_html(client_autenticado, db_conn_com_dados):
    """Regressão do achado FE-01 (auditoria estática 360, 2026-07-22): nome de pessoa com
    aspas duplas quebrava o atributo onclick="" (via |tojson em contexto de atributo) e
    permitia XSS armazenado. Agora o nome vai via data-* attrs, escapado normalmente pelo
    autoescape HTML do Jinja2."""
    db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('MARIA \"JOSE\" SILVA', '22222222222')")
    pessoa_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    db_conn_com_dados.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, '+5511988887777', 1, 'manual')",
        (pessoa_id,),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get("/mensageria/optin/")
    assert resp.status_code == 200
    # O nome deve aparecer escapado (aspas como entidade HTML), não quebrando o atributo.
    assert 'data-revogar-nome="MARIA &#34;JOSE&#34; SILVA"' in resp.text
    # Nenhum onclick com o nome interpolado deve existir mais nesta tela (FE-01).
    assert 'onclick="confirmarRevogar(' not in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_fila_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    resp = client_autenticado.get("/mensageria/fila/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_fila_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    resp = client_autenticado.get("/mensageria/fila/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_fila_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2"},
    )
    resp = client_autenticado.get("/mensageria/fila/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_optin_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511988887777', 1, 'manual')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/optin/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_optin_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511988887777', 1, 'manual')"
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/mensageria/optin/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_fila_index_filtros_e_polling_incluem_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila")
    assert 'id="lista-fila"' in resp.text
    assert "[name='page_size']" in resp.text


def test_fila_index_labels_de_data_tem_for_e_sem_style_inline(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila")
    assert 'for="data-inicio"' in resp.text
    assert 'for="data-fim"' in resp.text
    assert 'style="cursor:pointer' not in resp.text
    assert 'style="opacity:' not in resp.text


def test_optin_index_filtros_e_polling_incluem_page_size_no_hx_include(client_autenticado):
    resp = client_autenticado.get("/mensageria/optin/")
    assert 'id="lista-optin"' in resp.text
    assert "[name='page_size']" in resp.text


def test_optin_index_chips_sem_style_inline(client_autenticado):
    resp = client_autenticado.get("/mensageria/optin/")
    assert 'style="cursor:pointer' not in resp.text
    assert 'style="opacity:' not in resp.text


# ── ret_page_size em /mensageria/fila/ (lista → detalhe → editar) ─────────────


def _seed_mensagem_com_filtros(db) -> int:
    from tests.conftest import criar_usuario_com_papel

    uid = criar_usuario_com_papel(db, "profissional", "ana.prof.ret@teste.com")
    db.execute(
        "UPDATE pessoas SET nome_completo = 'Ana Profissional' "
        "WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)",
        (uid,),
    )
    db.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (?, 'Teste')", (uid,))
    db.commit()
    mid = repo.enfileirar(
        {
            "corpo": "Mensagem para Joao",
            "tipo": "texto",
            "numero_destino": "+5511999999999",
            "agendado_para": "2026-08-15T10:00:00",
        },
        uid,
        db,
    )
    db.commit()
    return mid


_RET_QS_FILA = (
    "page=1&page_size=5&q=Joao&q_profissional=Ana&status=pendente&status=falhou"
    "&status_tocado=1&data_inicio=2026-08-01&data_fim=2026-08-31"
)


def test_fila_linha_ver_e_editar_propagam_ret_context(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem_com_filtros(db_conn_com_dados)
    resp = client_autenticado.get(f"/mensageria/fila/buscar?{_RET_QS_FILA}")
    assert resp.status_code == 200
    assert f"/mensageria/fila/{mid}/ver?" in resp.text
    assert f"/mensageria/fila/{mid}/editar?" in resp.text
    assert resp.text.count("ret_status=pendente") == 2
    assert resp.text.count("ret_status=falhou") == 2
    for campo in (
        "ret_page=1",
        "ret_page_size=5",
        "ret_q=Joao",
        "ret_q_profissional=Ana",
        "ret_status_tocado=1",
        "ret_data_inicio=2026-08-01",
        "ret_data_fim=2026-08-31",
    ):
        assert campo in resp.text


def test_fila_index_botao_nova_mensagem_propaga_ret_context(client_autenticado, db_conn_com_dados):
    _seed_mensagem_com_filtros(db_conn_com_dados)
    resp = client_autenticado.get(f"/mensageria/fila?{_RET_QS_FILA}")
    assert resp.status_code == 200
    assert "/mensageria/fila/nova?" in resp.text
    assert resp.text.count("ret_status=pendente") >= 1
    assert resp.text.count("ret_status=falhou") >= 1
    for campo in (
        "ret_page=1",
        "ret_page_size=5",
        "ret_q=Joao",
        "ret_q_profissional=Ana",
        "ret_status_tocado=1",
        "ret_data_inicio=2026-08-01",
        "ret_data_fim=2026-08-31",
    ):
        assert campo in resp.text


def test_fila_get_nova_hidden_fields_e_cancel_url(client_autenticado):
    resp = client_autenticado.get(
        "/mensageria/fila/nova?ret_page=2&ret_q=Joao&ret_q_profissional=Ana"
        "&ret_status=pendente&ret_status=falhou&ret_status_tocado=1"
        "&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    assert resp.text.count('<input type="hidden" name="ret_status" value="pendente">') == 1
    assert resp.text.count('<input type="hidden" name="ret_status" value="falhou">') == 1
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_q" value="Joao"' in resp.text
    assert 'name="ret_q_profissional" value="Ana"' in resp.text
    assert 'name="ret_status_tocado" value="1"' in resp.text
    assert 'name="ret_data_inicio" value="2026-08-01"' in resp.text
    assert 'name="ret_data_fim" value="2026-08-31"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text
    esperado_voltar = (
        'href="/mensageria/fila?page=2&amp;page_size=10&amp;q=Joao&amp;q_profissional=Ana'
        "&amp;status=pendente&amp;status=falhou&amp;status_tocado=1"
        '&amp;data_inicio=2026-08-01&amp;data_fim=2026-08-31"'
    )
    assert esperado_voltar in resp.text


def test_fila_post_nova_com_ret_context_redireciona_para_lista_com_ret(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={
            "numero_destino": "+5511999999999",
            "corpo": "Oi",
            "pessoa_id": "2",
            "ret_page": "2",
            "ret_q": "Joao",
            "ret_q_profissional": "Ana",
            "ret_status": ["pendente", "falhou"],
            "ret_status_tocado": "1",
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith("/mensageria/fila?")
    for campo in (
        "page=2",
        "page_size=10",
        "q=Joao",
        "q_profissional=Ana",
        "status=pendente",
        "status=falhou",
        "status_tocado=1",
        "data_inicio=2026-08-01",
        "data_fim=2026-08-31",
    ):
        assert campo in location


def test_fila_detalhe_voltar_e_editar_propagam_ret_context(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/mensageria/fila/{mid}/ver?ret_page=2&ret_q=Joao&ret_q_profissional=Ana"
        "&ret_status=pendente&ret_status=falhou&ret_status_tocado=1"
        "&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    esperado_voltar = (
        'href="/mensageria/fila?page=2&amp;page_size=10&amp;q=Joao&amp;q_profissional=Ana'
        "&amp;status=pendente&amp;status=falhou&amp;status_tocado=1"
        "&amp;data_inicio=2026-08-01&amp;data_fim=2026-08-31"
        f'&amp;_anchor=msg-row-{mid}"'
    )
    assert esperado_voltar in resp.text
    esperado_editar = f'href="/mensageria/fila/{mid}/editar?ret_page=2&amp;ret_page_size=10&amp;ret_q=Joao'
    assert esperado_editar in resp.text
    assert resp.text.count("ret_status=pendente") >= 1
    assert resp.text.count("ret_status=falhou") >= 1


def test_fila_detalhe_script_cancelar_usa_voltar_url_sem_corromper_query(client_autenticado, db_conn_com_dados):
    from urllib.parse import quote as _quote

    mid = _seed_mensagem(db_conn_com_dados)
    ret_q_codificado = _quote("O'Brien & Cia")
    resp = client_autenticado.get(
        f"/mensageria/fila/{mid}/ver?ret_page=2&ret_q={ret_q_codificado}&ret_status=pendente&ret_page_size=10"
    )
    assert resp.status_code == 200
    bruto = re.search(r'id="dados-mensageria-fila-detalhe">(.*?)</script>', resp.text).group(1)
    voltar_url = json.loads(bruto)["voltar_url"]
    assert "&amp;" not in bruto
    assert "&amp;" not in voltar_url
    assert "%27" in voltar_url
    href_voltar_inicio = resp.text.index('class="btn btn-ghost">← Voltar')
    trecho_href = resp.text[max(0, href_voltar_inicio - 200) : href_voltar_inicio]
    assert "&amp;" in trecho_href


def test_fila_get_editar_hidden_fields_e_cancel_url_volta_para_detalhe(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/mensageria/fila/{mid}/editar?ret_page=2&ret_q=Joao&ret_q_profissional=Ana"
        "&ret_status=pendente&ret_status=falhou&ret_status_tocado=1"
        "&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    assert resp.text.count('<input type="hidden" name="ret_status" value="pendente">') == 1
    assert resp.text.count('<input type="hidden" name="ret_status" value="falhou">') == 1
    esperado_cancel = f'href="/mensageria/fila/{mid}/ver?ret_page=2&amp;ret_page_size=10&amp;ret_q=Joao'
    assert esperado_cancel in resp.text


def test_fila_post_editar_sucesso_redireciona_para_lista_com_filtros(
    client_autenticado, db_conn_com_dados, monkeypatch
):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 8, 1))
    mid = _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar",
        data={
            "agendado_para": "2026-09-01T10:00:00",
            "ret_page": "2",
            "ret_q": "Joao",
            "ret_q_profissional": "Ana",
            "ret_status": ["pendente", "falhou"],
            "ret_status_tocado": "1",
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith("/mensageria/fila?")
    assert f"_anchor=msg-row-{mid}" in location
    for campo in (
        "page=2",
        "page_size=10",
        "q=Joao",
        "q_profissional=Ana",
        "status=pendente",
        "status=falhou",
        "status_tocado=1",
        "data_inicio=2026-08-01",
        "data_fim=2026-08-31",
    ):
        assert campo in location


def test_fila_post_editar_erro_preserva_ret_context(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar",
        data={
            "agendado_para": "2020-01-01T25:00",
            "ret_page": "2",
            "ret_q": "Joao",
            "ret_q_profissional": "Ana",
            "ret_status": ["pendente", "falhou"],
            "ret_status_tocado": "1",
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
    )
    assert resp.status_code == 422
    assert resp.text.count('<input type="hidden" name="ret_status" value="pendente">') == 1
    assert resp.text.count('<input type="hidden" name="ret_status" value="falhou">') == 1
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_q" value="Joao"' in resp.text
    assert 'name="ret_q_profissional" value="Ana"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text


def test_fila_sem_ret_context_comportamento_identico_a_hoje(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)
    resp_nova = client_autenticado.get("/mensageria/fila/nova")
    assert resp_nova.status_code == 200
    assert resp_nova.text.count('href="/mensageria/fila"') >= 2

    resp_detalhe = client_autenticado.get(f"/mensageria/fila/{mid}/ver")
    assert resp_detalhe.status_code == 200
    assert f'href="/mensageria/fila?_anchor=msg-row-{mid}"' in resp_detalhe.text
    assert f'href="/mensageria/fila/{mid}/editar"' in resp_detalhe.text


def test_mensagem_livre_clinica_do_administrador_e_texto_em_uma_linha(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)
    outro_id = _criar_profissional(db_conn_com_dados, "msglivre-clinica@teste.com")
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={
            "numero_destino": "+5511999999999",
            "corpo": "Linha 1\nLinha 2",
            "usuario_id_responsavel": str(outro_id),
            "pessoa_id": "2",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT template_params FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    body = next(c for c in json.loads(row["template_params"])["componentes"] if c["type"] == "body")
    textos = [p["text"] for p in body["parameters"]]
    assert textos[1] == "Linha 1 Linha 2"
    assert textos[3] == "Profissional Teste"


def test_form_mensagem_campo_de_profissional_nao_se_chama_q(client_autenticado):
    resp = client_autenticado.get("/mensageria/fila/nova")
    assert resp.status_code == 200
    assert 'name="q_profissional"' in resp.text
    assert resp.text.count('name="q"') == 1


def test_optin_conceder_com_pessoa_mesclada_e_recusado(client_autenticado, db_conn_com_dados):
    fica = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db_conn_com_dados.commit()

    resp = client_autenticado.post("/mensageria/optin/conceder", data={"pessoa_id": "2", "numero": "+5511999999999"})

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.json()["erro"]
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM wapp_optin WHERE pessoa_id = 2").fetchone()[0] == 0


# ── item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado ──


def _texto_do_corpo(html: str) -> str:
    return re.search(r'<textarea id="corpo"[^>]*>(.*?)</textarea>', html, re.S).group(1).strip()


def test_chat_nova_mensagem_com_erro_devolve_o_texto_da_mensagem(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/mensageria/chat/nova-mensagem",
        data={"numero_destino": "+5511999999999", "corpo": "Mensagem digitada", "pessoa_id": "2"},
    )

    assert resp.headers["HX-Retarget"] == "#modal-nova-mensagem-corpo"
    assert _texto_do_corpo(resp.text) == "Mensagem digitada"


@pytest.mark.parametrize("enviada", ["2030-02-30T10:00", "20301231T1000"])
def test_fila_editar_com_erro_devolve_a_data_enviada(client_autenticado, db_conn_com_dados, enviada):
    mid = _seed_mensagem(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE mensagem_fila SET agendado_para='2099-01-01T00:00:00' WHERE id=?", (mid,))
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar", data={"agendado_para": enviada}, follow_redirects=False
    )

    assert resp.status_code == 422
    assert f'data-initial-value="{enviada}"' in resp.text


def test_fila_nova_com_erro_devolve_o_corpo_e_a_data(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)

    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={
            "numero_destino": "invalido",
            "corpo": "Texto digitado",
            "pessoa_id": "2",
            "agendado_para": "2099-01-01T10:00",
        },
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert _texto_do_corpo(resp.text) == "Texto digitado"
    assert 'data-initial-value="2099-01-01T10:00"' in resp.text


# Item 24.124: a data do envio não tem mínimo na tela; hora já passada sai na hora da submissão.
def test_fila_nova_com_erro_nao_limita_a_data(client_autenticado, db_conn_com_dados):
    _seed_template_mensagem_livre(db_conn_com_dados)

    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "invalido", "corpo": "Texto", "pessoa_id": "2"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert re.search(r'id="agendado_para"[^>]*\bmin=', resp.text) is None


def test_fila_editar_com_hora_passada_sai_na_hora_da_submissao(client_autenticado, db_conn_com_dados, monkeypatch):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    mid = _seed_mensagem(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar", data={"agendado_para": "2026-12-04T10:00"}, follow_redirects=False
    )

    assert resp.status_code == 303
    row = db_conn_com_dados.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (mid,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:30:15"


def test_fila_nova_resposta_com_erro_mostra_o_numero_de_destino(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511988887777", "corpo": "", "finalidade": "mensagem_resposta"},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    dados = re.search(r'id="dados-mensageria-fila-prefill">(.*?)</script>', resp.text).group(1)
    assert json.loads(dados)["numero"] == "+5511988887777"


def test_fila_editar_com_erro_mantem_a_previa_da_mensagem(client_autenticado, db_conn_com_dados):
    mid = _seed_mensagem(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/mensageria/fila/{mid}/editar", data={"agendado_para": "2030-02-30T10:00"}, follow_redirects=False
    )

    assert resp.status_code == 422
    assert '<p class="text-muted text-sm whitespace-pre mb-4">Olá</p>' in resp.text


def test_fila_editar_mensagem_inexistente_responde_404(client_autenticado):
    resp = client_autenticado.post(
        "/mensageria/fila/999999/editar", data={"agendado_para": "2099-01-01T10:00"}, follow_redirects=False
    )

    assert resp.status_code == 404
