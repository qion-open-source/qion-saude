import re
from datetime import datetime, timedelta
from urllib.parse import unquote

import pytest

from app.dependencies import criar_cookie_sessao
from tests.conftest import criar_usuario_com_papel


def _criar_agendamento(db, operadora_id=None, usuario_id=1, status="concluido", inicio="2026-07-01T10:00:00"):
    fim = (datetime.fromisoformat(inicio) + timedelta(minutes=30)).isoformat()
    paciente_id = db.execute("SELECT id FROM pacientes LIMIT 1").fetchone()["id"]
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, "
        "tipo, operadora_id) VALUES (?, ?, ?, ?, ?, 'atendimento', ?)",
        (usuario_id, paciente_id, inicio, fim, status, operadora_id),
    )
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


# ── RBAC ──────────────────────────────────────────────────────────────────────


def test_profissional_403_no_painel(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/financeiro/").status_code == 403
    assert client_autenticado.get("/financeiro/operadoras/").status_code == 403
    assert client_autenticado.get("/financeiro/transacoes/").status_code == 403
    assert client_autenticado.get("/financeiro/lotes/novo").status_code == 403
    assert client_autenticado.get("/financeiro/comissoes").status_code == 403


def test_profissional_acessa_apenas_minhas_comissoes(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof2@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/financeiro/comissoes/minhas")
    assert resp.status_code == 200


def test_comissoes_minhas_isola_dados_entre_profissionais(client_autenticado, db_conn_com_dados):
    """T-04: 'Minhas Comissões' deve mostrar só as comissões do profissional autenticado —
    não basta o status 200 (garantido para qualquer autenticado), o conteúdo de um
    profissional não pode vazar para o outro."""
    uid_a = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_a@teste.com")
    uid_b = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_b@teste.com")
    categoria_id = db_conn_com_dados.execute(
        "SELECT id FROM categorias_financeiras WHERE nome = 'Comissões'"
    ).fetchone()[0]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, usuario_id, descricao, valor, "
        "data_vencimento, status) VALUES ('despesa', ?, ?, 'Comissao exclusiva do profissional A', "
        "111.11, '2026-08-01', 'pendente')",
        (categoria_id, uid_a),
    )
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, usuario_id, descricao, valor, "
        "data_vencimento, status) VALUES ('despesa', ?, ?, 'Comissao exclusiva do profissional B', "
        "222.22, '2026-08-01', 'pendente')",
        (categoria_id, uid_b),
    )
    db_conn_com_dados.commit()

    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid_a))
    resp = client_autenticado.get("/financeiro/comissoes/minhas")
    assert resp.status_code == 200
    assert "Comissao exclusiva do profissional A" in resp.text
    assert "Comissao exclusiva do profissional B" not in resp.text


def test_colaborador_403_no_estorno_mas_200_no_painel(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/financeiro/").status_code == 200
    resp = client_autenticado.post("/financeiro/transacoes/1/estorno")
    assert resp.status_code == 403


# ── CRUD operadoras/categorias ────────────────────────────────────────────────


def test_criar_operadora_via_http(client_autenticado):
    resp = client_autenticado.post(
        "/financeiro/operadoras/nova", data={"nome": "Bradesco Saúde"}, follow_redirects=False
    )
    assert resp.status_code == 303
    assert "operadora-row-" in resp.headers["location"]


def test_criar_operadora_duplicada_422(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Amil')")
    db_conn_com_dados.commit()
    resp = client_autenticado.post("/financeiro/operadoras/nova", data={"nome": "Amil"})
    assert resp.status_code == 422


def test_categoria_sistema_sem_botao_editar_na_listagem(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/")
    assert resp.status_code == 200
    assert "Sistema" in resp.text


def test_toggle_categoria_sistema_nao_altera_e_avisa_por_toast(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Atendimentos'").fetchone()[
        "id"
    ]
    resp = client_autenticado.post(f"/financeiro/categorias/{cat_id}/desativar")
    assert resp.status_code == 200
    assert unquote(resp.headers["X-Toast-Error"]) == "Categorias do sistema não podem ser desativadas."
    row = db_conn_com_dados.execute("SELECT ativo FROM categorias_financeiras WHERE id = ?", (cat_id,)).fetchone()
    assert row["ativo"] == 1


# ── ret_page_size em /financeiro/categorias/ ──────────────────────────────────


def test_get_nova_categoria_com_ret_context_preenche_hidden_fields_e_cancel_url(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/nova?ret_page=3&ret_q=consulta&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="consulta"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert "page=3&amp;page_size=20&amp;q=consulta" in resp.text


def test_get_nova_categoria_sem_ret_context_cai_no_cancel_url_padrao(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/nova")
    assert resp.status_code == 200
    assert 'href="/financeiro/categorias/"' in resp.text


def test_post_nova_categoria_sucesso_redireciona_preservando_ret_context(client_autenticado):
    resp = client_autenticado.post(
        "/financeiro/categorias/nova",
        data={
            "nome": "Nova Categoria X",
            "tipo": "despesa",
            "ret_page": "3",
            "ret_q": "consulta",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3&page_size=20&q=consulta" in location
    assert "categoria-row-" in location


def test_post_nova_categoria_erro_422_preserva_ret_context(client_autenticado):
    resp = client_autenticado.post(
        "/financeiro/categorias/nova",
        data={
            "nome": "Atendimentos",
            "tipo": "despesa",
            "ret_page": "3",
            "ret_q": "consulta",
            "ret_page_size": "20",
        },
    )
    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="consulta"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text


def test_get_editar_categoria_com_ret_context_preenche_hidden_fields_e_cancel_url(client_autenticado):
    resp_criar = client_autenticado.post(
        "/financeiro/categorias/nova", data={"nome": "Categoria Editavel", "tipo": "despesa"}, follow_redirects=False
    )
    cat_id = int(resp_criar.headers["location"].split("categoria-row-")[-1])
    resp = client_autenticado.get(f"/financeiro/categorias/{cat_id}/editar?ret_page=3&ret_q=consulta&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="consulta"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert f"page=3&amp;page_size=20&amp;q=consulta&amp;_anchor=categoria-row-{cat_id}" in resp.text


def test_post_editar_categoria_sucesso_redireciona_preservando_ret_context(client_autenticado):
    resp_criar = client_autenticado.post(
        "/financeiro/categorias/nova", data={"nome": "Categoria Editavel 2", "tipo": "despesa"}, follow_redirects=False
    )
    cat_id = int(resp_criar.headers["location"].split("categoria-row-")[-1])
    resp = client_autenticado.post(
        f"/financeiro/categorias/{cat_id}/editar",
        data={
            "nome": "Categoria Editavel 2 Renomeada",
            "tipo": "despesa",
            "ret_page": "3",
            "ret_q": "consulta",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3&page_size=20&q=consulta" in location
    assert f"_anchor=categoria-row-{cat_id}" in location


def test_editar_link_na_listagem_de_categorias_inclui_ret_page_size(client_autenticado):
    resp_criar = client_autenticado.post(
        "/financeiro/categorias/nova", data={"nome": "Categoria Listagem", "tipo": "despesa"}, follow_redirects=False
    )
    cat_id = int(resp_criar.headers["location"].split("categoria-row-")[-1])
    resp = client_autenticado.get("/financeiro/categorias/buscar?page=1&page_size=20")
    assert resp.status_code == 200
    assert f"/financeiro/categorias/{cat_id}/editar?ret_page=1&ret_q=&ret_page_size=20" in resp.text


def test_nova_categoria_link_no_index_inclui_ret_context(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/?page=1&page_size=20")
    assert resp.status_code == 200
    assert "/financeiro/categorias/nova?ret_page=1&ret_q=&ret_page_size=20" in resp.text


# ── ret_page_size em /financeiro/transacoes/ (lista → detalhe → editar) ───────


def _inserir_transacao_alug(db, status="pendente"):
    cat_id = db.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    data_pagamento = "2026-08-10" if status == "pago" else None
    db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status, "
        "data_pagamento) VALUES ('despesa', ?, 'Aluguel Agosto', 1500.00, '2026-08-10', ?, ?)",
        (cat_id, status, data_pagamento),
    )
    db.commit()
    t_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    return t_id, cat_id


_RET_QS = "page=1&page_size=5&q=Alug&tipo=despesa&status=pendente"


def test_transacoes_linha_ver_propaga_ret_context(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/financeiro/transacoes/buscar?{_RET_QS}&categoria_id={cat_id}&data_inicio=2026-08-01&data_fim=2026-08-31"
    )
    assert resp.status_code == 200
    esperado = (
        f"/financeiro/transacoes/{t_id}?ret_page=1&ret_q=Alug&ret_tipo=despesa&ret_status=pendente"
        f"&ret_categoria_id={cat_id}&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=5"
    )
    assert esperado in resp.text


def test_transacoes_index_botoes_criacao_propagam_ret_context(client_autenticado, db_conn_com_dados):
    _, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/financeiro/transacoes/?{_RET_QS}&categoria_id={cat_id}&data_inicio=2026-08-01&data_fim=2026-08-31"
    )
    assert resp.status_code == 200
    ret_suffix = (
        f"ret_page=1&ret_q=Alug&ret_tipo=despesa&ret_status=pendente&ret_categoria_id={cat_id}"
        "&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=5"
    )
    assert f"/financeiro/transacoes/nova?tipo=despesa&{ret_suffix}" in resp.text
    assert f"/financeiro/transacoes/nova?tipo=receita&{ret_suffix}" in resp.text
    assert "ret_tipo=despesa" in resp.text


def test_transacoes_get_nova_hidden_fields_e_cancel_url(client_autenticado, db_conn_com_dados):
    _, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.get(
        "/financeiro/transacoes/nova?tipo=despesa&ret_page=2&ret_q=Alug&ret_tipo=despesa"
        f"&ret_status=pendente&ret_categoria_id={cat_id}&ret_data_inicio=2026-08-01"
        "&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_q" value="Alug"' in resp.text
    assert 'name="ret_tipo" value="despesa"' in resp.text
    assert 'name="ret_status" value="pendente"' in resp.text
    assert f'name="ret_categoria_id" value="{cat_id}"' in resp.text
    assert 'name="ret_data_inicio" value="2026-08-01"' in resp.text
    assert 'name="ret_data_fim" value="2026-08-31"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text
    esperado_voltar = (
        f'href="/financeiro/transacoes/?page=2&amp;page_size=10&amp;q=Alug&amp;tipo=despesa&amp;status=pendente'
        f'&amp;categoria_id={cat_id}&amp;data_inicio=2026-08-01&amp;data_fim=2026-08-31"'
    )
    assert esperado_voltar in resp.text


def test_transacoes_post_nova_com_ret_context_redireciona_para_detalhe_com_ret(client_autenticado, db_conn_com_dados):
    _, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.post(
        "/financeiro/transacoes/nova",
        data={
            "tipo": "despesa",
            "categoria_id": str(cat_id),
            "descricao": "Nova Despesa Ret",
            "valor": "200.00",
            "data_vencimento": "2026-08-15",
            "ret_page": "2",
            "ret_q": "Alug",
            "ret_tipo": "despesa",
            "ret_status": "pendente",
            "ret_categoria_id": str(cat_id),
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith("/financeiro/transacoes/")
    assert "?ok=1&ret_page=2&ret_page_size=10&ret_q=Alug&ret_tipo=despesa&ret_status=pendente" in location
    assert f"ret_categoria_id={cat_id}" in location
    assert "ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31" in location


def test_transacoes_detalhe_voltar_e_editar_propagam_ret_context(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/financeiro/transacoes/{t_id}?ret_page=2&ret_q=Alug&ret_tipo=despesa&ret_status=pendente"
        f"&ret_categoria_id={cat_id}&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    esperado_voltar = (
        f'href="/financeiro/transacoes/?page=2&amp;page_size=10&amp;q=Alug&amp;tipo=despesa&amp;status=pendente'
        f"&amp;categoria_id={cat_id}&amp;data_inicio=2026-08-01&amp;data_fim=2026-08-31"
        f'&amp;_anchor=transacao-row-{t_id}"'
    )
    assert esperado_voltar in resp.text
    esperado_editar = (
        f'href="/financeiro/transacoes/{t_id}/editar?ret_page=2&amp;ret_page_size=10&amp;ret_q=Alug'
        f"&amp;ret_tipo=despesa&amp;ret_status=pendente&amp;ret_categoria_id={cat_id}"
        '&amp;ret_data_inicio=2026-08-01&amp;ret_data_fim=2026-08-31"'
    )
    assert esperado_editar in resp.text


def test_transacoes_get_editar_hidden_fields_e_cancel_url_volta_para_detalhe(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.get(
        f"/financeiro/transacoes/{t_id}/editar?ret_page=2&ret_q=Alug&ret_tipo=despesa&ret_status=pendente"
        f"&ret_categoria_id={cat_id}&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10"
    )
    assert resp.status_code == 200
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_q" value="Alug"' in resp.text
    esperado_cancel = (
        f'href="/financeiro/transacoes/{t_id}?ret_page=2&amp;ret_page_size=10&amp;ret_q=Alug'
        f"&amp;ret_tipo=despesa&amp;ret_status=pendente&amp;ret_categoria_id={cat_id}"
        '&amp;ret_data_inicio=2026-08-01&amp;ret_data_fim=2026-08-31"'
    )
    assert esperado_cancel in resp.text


def test_transacoes_post_editar_sucesso_redireciona_para_lista_com_filtros(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar",
        data={
            "categoria_id": str(cat_id),
            "descricao": "Aluguel Agosto Editado",
            "valor": "1600.00",
            "data_vencimento": "2026-08-10",
            "ret_page": "2",
            "ret_q": "Alug",
            "ret_tipo": "despesa",
            "ret_status": "pendente",
            "ret_categoria_id": str(cat_id),
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    esperado = (
        f"/financeiro/transacoes/?ok=1&page=2&page_size=10&q=Alug&tipo=despesa&status=pendente"
        f"&categoria_id={cat_id}&data_inicio=2026-08-01&data_fim=2026-08-31&_anchor=transacao-row-{t_id}"
    )
    assert resp.headers["location"] == esperado


def test_transacoes_post_editar_erro_preserva_ret_context(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar",
        data={
            "categoria_id": str(cat_id),
            "descricao": "",
            "valor": "1600.00",
            "data_vencimento": "2026-08-10",
            "ret_page": "2",
            "ret_q": "Alug",
            "ret_tipo": "despesa",
            "ret_status": "pendente",
            "ret_categoria_id": str(cat_id),
            "ret_data_inicio": "2026-08-01",
            "ret_data_fim": "2026-08-31",
            "ret_page_size": "10",
        },
    )
    assert resp.status_code == 422
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_q" value="Alug"' in resp.text
    assert 'name="ret_tipo" value="despesa"' in resp.text
    assert 'name="ret_status" value="pendente"' in resp.text
    assert f'name="ret_categoria_id" value="{cat_id}"' in resp.text
    assert 'name="ret_data_inicio" value="2026-08-01"' in resp.text
    assert 'name="ret_data_fim" value="2026-08-31"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text


def _valor_do_input(html: str, id_campo: str) -> str:
    tag = re.search(rf'<input[^>]*\bid="{id_campo}"[^>]*>', html).group(0)
    achado = re.search(r'\bvalue="([^"]*)"', tag)
    return achado.group(1) if achado else ""


def _dados_transacao(categoria_id, **extra) -> dict:
    return {
        "categoria_id": str(categoria_id),
        "descricao": "Aluguel Agosto",
        "valor": "1600.00",
        "data_vencimento": "2026-08-10",
        **extra,
    }


def test_transacoes_post_editar_categoria_limpa_volta_vazia(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/editar", data=_dados_transacao(""))

    assert resp.status_code == 422
    assert "Selecione uma categoria." in resp.text
    assert _valor_do_input(resp.text, "categoria_id") == ""


def test_transacoes_post_nova_categoria_inexistente_volta_sem_id(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/financeiro/transacoes/nova", data=_dados_transacao("999999", tipo="despesa"))

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "categoria_id") == ""
    assert _valor_do_input(resp.text, "categoria_id-busca") == ""


def test_transacoes_post_editar_erro_mantem_categoria_com_nome(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/editar", data=_dados_transacao(cat_id, descricao=""))

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "categoria_id") == str(cat_id)
    assert _valor_do_input(resp.text, "categoria_id-busca") == "Aluguel"


@pytest.mark.parametrize("campo", ["descricao", "valor", "data_vencimento"])
def test_transacoes_post_editar_campo_limpo_volta_vazio(client_autenticado, db_conn_com_dados, campo):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/editar", data=_dados_transacao("", **{campo: ""}))

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, campo) == ""


def test_transacoes_post_editar_forma_limpa_volta_vazia(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE transacoes_financeiras SET forma_pagamento = 'pix' WHERE id = ?", (t_id,))
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar", data=_dados_transacao("", forma_pagamento="")
    )

    assert resp.status_code == 422
    assert 'value="pix" selected' not in resp.text


def test_operadoras_post_editar_nome_limpo_volta_vazio(client_autenticado, db_conn_com_dados):
    cur = db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Amil Teste')")
    db_conn_com_dados.commit()

    resp = client_autenticado.post(f"/financeiro/operadoras/{cur.lastrowid}/editar", data={"nome": ""})

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "nome") == ""


def test_transacoes_get_editar_nao_editavel_preserva_ret_context(client_autenticado, db_conn_com_dados):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados, status="pago")
    resp = client_autenticado.get(
        f"/financeiro/transacoes/{t_id}/editar?ret_page=2&ret_q=Alug&ret_tipo=despesa&ret_status=pendente"
        f"&ret_categoria_id={cat_id}&ret_data_inicio=2026-08-01&ret_data_fim=2026-08-31&ret_page_size=10",
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith(f"/financeiro/transacoes/{t_id}?erro=nao_editavel")
    assert "ret_page=2&ret_page_size=10&ret_q=Alug&ret_tipo=despesa&ret_status=pendente" in location
    assert f"ret_categoria_id={cat_id}" in location


def test_transacoes_sem_ret_context_comportamento_identico_a_hoje(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)
    resp_nova = client_autenticado.get("/financeiro/transacoes/nova")
    assert resp_nova.status_code == 200
    assert 'href="/financeiro/transacoes/"' in resp_nova.text

    resp_detalhe = client_autenticado.get(f"/financeiro/transacoes/{t_id}")
    assert resp_detalhe.status_code == 200
    assert f'href="/financeiro/transacoes/?_anchor=transacao-row-{t_id}"' in resp_detalhe.text
    assert f'href="/financeiro/transacoes/{t_id}/editar"' in resp_detalhe.text


# ── lançamento manual + baixa + auditoria ─────────────────────────────────────


def test_lancamento_manual_baixa_e_auditoria(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    resp = client_autenticado.post(
        "/financeiro/transacoes/nova",
        data={
            "tipo": "despesa",
            "categoria_id": str(cat_id),
            "descricao": "Aluguel Julho",
            "valor": "1500.00",
            "data_vencimento": "2026-08-05",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    t_id = int(resp.headers["location"].rsplit("/", 1)[-1].split("?")[0])

    log_create = db_conn_com_dados.execute(
        "SELECT * FROM log_auditoria WHERE entidade='transacao_financeira' AND entidade_id=? AND acao='CREATE'",
        (t_id,),
    ).fetchone()
    assert log_create is not None

    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/baixa",
        data={"data_pagamento": "2026-08-05", "forma_pagamento": "pix"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    log_update = db_conn_com_dados.execute(
        "SELECT * FROM log_auditoria WHERE entidade='transacao_financeira' AND entidade_id=? AND acao='UPDATE'",
        (t_id,),
    ).fetchone()
    assert log_update is not None
    row = db_conn_com_dados.execute("SELECT status FROM transacoes_financeiras WHERE id=?", (t_id,)).fetchone()
    assert row["status"] == "pago"


def test_get_editar_exibe_valor_com_duas_casas_decimais(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Aluguel com uma casa', 150.1, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.get(f"/financeiro/transacoes/{t_id}/editar")
    assert resp.status_code == 200
    assert 'value="150.10" required' in resp.text
    assert 'value="150.1" required' not in resp.text


def test_get_editar_exibe_valor_inteiro_com_duas_casas_decimais(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Aluguel redondo', 150, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.get(f"/financeiro/transacoes/{t_id}/editar")
    assert resp.status_code == 200
    assert 'value="150.00" required' in resp.text


def test_post_editar_erro_reenvia_valor_formatado_sem_lancar_excecao(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Original', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar",
        data={
            "categoria_id": str(cat_id),
            "descricao": "",
            "valor": "200.5",
            "data_vencimento": "2026-08-10",
        },
    )
    assert resp.status_code == 422
    assert 'value="200.50" required' in resp.text


def test_post_editar_erro_com_valor_nao_numerico_nao_lanca_excecao(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Original', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar",
        data={
            "categoria_id": str(cat_id),
            "descricao": "",
            "valor": "abc",
            "data_vencimento": "2026-08-10",
        },
    )
    assert resp.status_code == 422


def test_editar_apenas_pendente_redireciona_quando_pago(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, "
        "status, data_pagamento) VALUES ('despesa', ?, 'Já pago', 100, '2026-08-01', 'pago', '2026-08-01')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.get(f"/financeiro/transacoes/{t_id}/editar", follow_redirects=False)
    assert resp.status_code == 303
    assert "nao_editavel" in resp.headers["location"]


# ── lote de convênio via HTTP ──────────────────────────────────────────────────


def test_lote_de_convenio_via_http_gera_comissao(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("UPDATE profissional SET percentual_comissao = 30 WHERE usuario_id = 1")
    db_conn_com_dados.commit()
    op_resp = client_autenticado.post(
        "/financeiro/operadoras/nova", data={"nome": "Unimed HTTP"}, follow_redirects=False
    )
    op_id = int(op_resp.headers["location"].split("operadora-row-")[1])
    ag_id = _criar_agendamento(db_conn_com_dados, operadora_id=op_id)
    db_conn_com_dados.execute("INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('S1', 'Serv', 100)")
    servico_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    db_conn_com_dados.execute(
        "INSERT INTO agendamento_servicos (agendamento_id, servico_id, quantidade, valor_unitario) "
        "VALUES (?, ?, 1, 100)",
        (ag_id, servico_id),
    )
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/financeiro/lotes/novo?operadora_id={op_id}")
    assert resp.status_code == 200
    assert f'value="{ag_id}"' in resp.text

    resp = client_autenticado.post(
        "/financeiro/lotes/novo",
        data={
            "operadora_id": str(op_id),
            "agendamento_id": str(ag_id),
            "valor_total": "100.0",
            "data_vencimento": "2026-08-20",
            "descricao": "Lote teste",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    t_id = int(resp.headers["location"].rsplit("/", 1)[-1].split("?")[0])

    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/baixa",
        data={"data_pagamento": "2026-08-20", "forma_pagamento": "pix"},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    comissao = db_conn_com_dados.execute(
        "SELECT * FROM transacoes_financeiras WHERE transacao_origem_id = ?", (t_id,)
    ).fetchone()
    assert comissao is not None
    assert comissao["valor"] == 30.0


# ── recebimento particular — redireciona com ?ok=1 (feedback visual) ──────────


def test_recebimento_particular_redireciona_com_ok(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    db_conn_com_dados.commit()
    pessoa_id = db_conn_com_dados.execute(
        "SELECT pessoa_id FROM pacientes WHERE id = (SELECT paciente_id FROM agendamentos WHERE id = ?)",
        (ag_id,),
    ).fetchone()["pessoa_id"]
    resp = client_autenticado.post(
        "/financeiro/transacoes/recebimento-particular",
        data={
            "agendamento_id": str(ag_id),
            "valor": "150.00",
            "data_vencimento": "2026-08-01",
            "forma_pagamento": "pix",
            "parcelas": "1",
            "pessoa_id": str(pessoa_id),
        },
    )
    assert resp.status_code == 200
    assert resp.headers["hx-redirect"] == f"/atendimento/{ag_id}?ok=1"


# ── autocomplete de operadora (lote.html) ──────────────────────────────────


def test_buscar_operadoras_filtro_sem_q_nao_retorna_itens(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Unimed Filtro')")
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/financeiro/operadoras/buscar-filtro")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_operadoras_filtro_com_q_retorna_item(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Unimed Filtro')")
    db_conn_com_dados.commit()
    op_id = db_conn_com_dados.execute("SELECT id FROM operadoras WHERE nome = 'Unimed Filtro'").fetchone()["id"]
    resp = client_autenticado.get("/financeiro/operadoras/buscar-filtro?q=Unimed")
    assert resp.status_code == 200
    assert f'data-id="{op_id}"' in resp.text
    assert "Unimed Filtro" in resp.text


def test_lote_novo_com_operadora_id_preenche_busca_com_nome(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Unimed Lote')")
    db_conn_com_dados.commit()
    op_id = db_conn_com_dados.execute("SELECT id FROM operadoras WHERE nome = 'Unimed Lote'").fetchone()["id"]
    resp = client_autenticado.get(f"/financeiro/lotes/novo?operadora_id={op_id}")
    assert resp.status_code == 200
    assert 'id="operadora-busca"' in resp.text
    assert 'value="Unimed Lote"' in resp.text


def test_lote_novo_sem_operadora_id_nao_quebra(client_autenticado):
    resp = client_autenticado.get("/financeiro/lotes/novo")
    assert resp.status_code == 200
    assert 'id="operadora-busca"' in resp.text
    assert "data-tomselect" not in resp.text


# ── navegação: Categorias só via Painel; "Painel" nas telas de acesso direto ──


def test_baixa_forma_pagamento_sem_tomselect_e_com_convenio(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Aluguel pendente', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.get(f"/financeiro/transacoes/{t_id}")
    assert resp.status_code == 200
    bloco = resp.text.split('id="forma_pagamento_baixa"', 1)[1].split("</select>", 1)[0]
    assert "data-tomselect" not in bloco
    assert 'value="convenio"' in bloco


def test_form_transacao_forma_pagamento_sem_tomselect_e_com_convenio(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/nova?tipo=despesa")
    assert resp.status_code == 200
    bloco = resp.text.split('id="forma_pagamento"', 1)[1].split("</select>", 1)[0]
    assert "data-tomselect" not in bloco
    assert 'value="convenio"' in bloco


def test_criar_transacao_com_forma_pagamento_convenio(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    resp = client_autenticado.post(
        "/financeiro/transacoes/nova",
        data={
            "tipo": "despesa",
            "categoria_id": str(cat_id),
            "descricao": "Pagamento via convenio",
            "valor": "200.00",
            "data_vencimento": "2026-08-05",
            "forma_pagamento": "convenio",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    t_id = int(resp.headers["location"].rsplit("/", 1)[-1].split("?")[0])
    row = db_conn_com_dados.execute(
        "SELECT forma_pagamento FROM transacoes_financeiras WHERE id = ?", (t_id,)
    ).fetchone()
    assert row["forma_pagamento"] == "convenio"


# ── autocomplete de categoria (transacoes/form.html e transacoes/index.html) ──


def test_buscar_categorias_filtro_sem_q_nao_retorna_itens(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/buscar-filtro")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_categorias_filtro_com_tipo_so_retorna_do_tipo(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/buscar-filtro?q=Outras&tipo=despesa")
    assert resp.status_code == 200
    assert "Outras Despesas" in resp.text
    assert "Outras Receitas" not in resp.text


def test_buscar_categorias_filtro_sem_tipo_retorna_qualquer_tipo(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/buscar-filtro?q=Outras")
    assert resp.status_code == 200
    assert "Outras Despesas" in resp.text
    assert "Outras Receitas" in resp.text


def test_form_transacao_categoria_sem_tomselect(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/nova?tipo=despesa")
    assert resp.status_code == 200
    bloco = resp.text.split('id="categoria_id-busca"', 1)[1].split("</div>", 1)[0]
    assert "data-tomselect" not in bloco
    assert 'id="categoria_id" required' in resp.text


def test_get_editar_transacao_categoria_preenche_busca_com_nome(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'Aluguel categoria teste', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    t_id = db_conn_com_dados.execute("SELECT last_insert_rowid()").fetchone()[0]
    resp = client_autenticado.get(f"/financeiro/transacoes/{t_id}/editar")
    assert resp.status_code == 200
    assert 'id="categoria_id-busca"' in resp.text
    assert 'value="Aluguel"' in resp.text


def test_transacoes_index_filtro_categoria_preenche_busca_com_nome(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    resp = client_autenticado.get(f"/financeiro/transacoes/?categoria_id={cat_id}")
    assert resp.status_code == 200
    assert 'id="categoria_id-busca"' in resp.text
    assert 'value="Aluguel"' in resp.text


def test_transacoes_index_limpar_filtros_inclui_categoria_busca(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/")
    assert resp.status_code == 200
    esperado = "#tipo, #status, #categoria_id-busca, #categoria_id, #data_inicio, #data_fim, #busca"
    assert f'data-clear="{esperado}"' in resp.text


def test_busca_hx_include_nao_aponta_para_form_inteiro(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/")
    assert resp.status_code == 200
    assert "hx-include=\"#form-filtros, [name='page_size']\"" not in resp.text


def test_busca_hx_include_lista_campos_reais_da_lista(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/")
    assert resp.status_code == 200
    esperado = "hx-include=\"#tipo, #status, #categoria_id, #data_inicio, #data_fim, #busca, [name='page_size']\""
    assert resp.text.count(esperado) == 6  # tipo, status, categoria_id oculto, data_inicio, data_fim, busca


def test_busca_categoria_mantem_hx_include_this(client_autenticado):
    # O campo de sugestão de categoria continua isolado -- não faz parte da correção
    resp = client_autenticado.get("/financeiro/transacoes/")
    assert resp.status_code == 200
    assert resp.text.count('hx-include="this"') == 1


def test_paginacao_transacoes_hx_include_nao_aponta_para_form_inteiro(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    client_autenticado.post(
        "/financeiro/transacoes/nova",
        data={
            "tipo": "despesa",
            "categoria_id": str(cat_id),
            "descricao": "Aluguel Paginação",
            "valor": "1500.00",
            "data_vencimento": "2026-08-05",
        },
        follow_redirects=False,
    )
    resp = client_autenticado.get("/financeiro/transacoes/")
    assert resp.status_code == 200
    assert 'hx-include="#form-filtros"' not in resp.text
    assert 'hx-include="#tipo, #status, #categoria_id, #data_inicio, #data_fim, #busca"' in resp.text


def test_menu_principal_sem_item_categorias(client_autenticado):
    resp = client_autenticado.get("/financeiro/")
    assert resp.status_code == 200
    assert '<a href="/financeiro/categorias/" class="sb-item" title="Categorias">' not in resp.text


def test_painel_tem_botao_categorias(client_autenticado):
    resp = client_autenticado.get("/financeiro/")
    assert resp.status_code == 200
    assert '<a href="/financeiro/categorias/" class="btn btn-ghost">Categorias</a>' in resp.text


def test_categorias_mantem_botao_voltar_para_painel(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/")
    assert resp.status_code == 200
    assert '<a href="/financeiro/" class="btn btn-ghost">← Voltar</a>' in resp.text


def test_telas_de_acesso_direto_tem_botao_painel(client_autenticado):
    for url in ("/financeiro/transacoes/", "/financeiro/lotes/novo", "/financeiro/comissoes"):
        resp = client_autenticado.get(url)
        assert resp.status_code == 200
        assert '<a href="/financeiro/" class="btn btn-ghost">Painel</a>' in resp.text
        assert "← Voltar" not in resp.text


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_categorias_financeiras_sem_page_size_usa_default_5(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_categorias_financeiras_page_size_valido_e_respeitado(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_operadoras_sem_page_size_usa_default_5(client_autenticado):
    client_autenticado.post("/financeiro/operadoras/nova", data={"nome": "PS Operadora"}, follow_redirects=False)
    resp = client_autenticado.get("/financeiro/operadoras/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_transacoes_sem_page_size_usa_default_5(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'PS Transacao', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/financeiro/transacoes/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_transacoes_page_size_invalido_cai_no_default(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, descricao, valor, data_vencimento, status) "
        "VALUES ('despesa', ?, 'PS Transacao2', 100, '2026-08-01', 'pendente')",
        (cat_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/financeiro/transacoes/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_comissoes_minhas_buscar_page_size_valido_e_respeitado(client_autenticado, db_conn_com_dados):
    categoria_id = db_conn_com_dados.execute(
        "SELECT id FROM categorias_financeiras WHERE nome = 'Comissões'"
    ).fetchone()[0]
    db_conn_com_dados.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, usuario_id, descricao, valor, "
        "data_vencimento, status) VALUES ('despesa', ?, 1, 'PS Comissao', 50, '2026-08-01', 'pendente')",
        (categoria_id,),
    )
    db_conn_com_dados.commit()
    resp = client_autenticado.get("/financeiro/comissoes/minhas/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_comissoes_pagar_sem_pendentes_redireciona_com_erro_na_query(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/financeiro/comissoes/999/pagar", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == (
        "/financeiro/comissoes?erro=N%C3%A3o%20h%C3%A1%20comiss%C3%B5es%20pendentes%20para%20este%20profissional."
    )
    assert unquote(resp.headers["location"].split("erro=")[1]) == "Não há comissões pendentes para este profissional."


def test_comissoes_pagar_sem_pendentes_pagina_destino_mostra_alert_error(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/financeiro/comissoes/999/pagar", follow_redirects=True)
    assert resp.status_code == 200
    assert "alert-error" in resp.text
    assert "Não há comissões pendentes para este profissional." in resp.text


# ── emissão de cobrança por link de pagamento (Asaas, WhatsApp e e-mail) ────

import json as _json  # noqa: E402

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

from app.repositories import pagamentos as _repo_pag  # noqa: E402
from app.services.pagamentos import crypto as _crypto_pag  # noqa: E402
from app.settings import settings as _settings  # noqa: E402

_TPL_COBRANCA_ROUTER = _json.dumps(
    [
        {"type": "BODY", "text": "Olá {{1}}, {{2}} vence {{3}}."},
        {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Pagar", "url": "https://q/pagamentos/r/{{1}}"}]},
    ]
)


class _AsaasDaTela:
    nome = "asaas"

    def __init__(self):
        self.status_consulta = {"status": "PENDING", "gateway_status_bruto": "PENDING", "forma_pagamento": None}
        self.canceladas = []

    async def garantir_cliente(self, pessoa):
        return "cus_r"

    async def gerar_cobranca(self, transacao, return_url=""):
        return {
            "gateway_cobranca_id": "pay_r",
            "gateway_link_pagamento": "https://asaas.test/i/r",
            "gateway_status_bruto": "PENDING",
        }

    async def consultar_status(self, gateway_cobranca_id):
        return self.status_consulta

    async def cancelar_cobranca(self, gateway_cobranca_id):
        self.canceladas.append(gateway_cobranca_id)
        return True


@pytest.fixture
def _cobranca_ligada(monkeypatch):
    monkeypatch.setattr(_settings, "cobranca_habilitada", True)
    monkeypatch.setattr(_settings, "pagamentos_fernet_key", _Fernet.generate_key().decode())
    monkeypatch.setattr(_settings, "public_base_url", "https://clinica.example")


@pytest.fixture
def _asaas_da_tela(monkeypatch):
    gateway = _AsaasDaTela()
    # raising=False: o nome nasce no serviço junto com estes testes (T7).
    fabrica = "app.services.pagamentos_cobranca.obter_gateway_da_credencial"
    monkeypatch.setattr(fabrica, lambda credencial: gateway, raising=False)
    return gateway


def _seed_cobranca(db):
    db.execute("UPDATE pessoas SET telefone = '+5511990001122', cpf = '11144477735' WHERE id = 2")
    tx = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, pessoa_id, descricao, valor, data_vencimento) "
        "VALUES ('receita', 1, 2, 'Consulta', 250.0, '2026-09-30')"
    ).lastrowid
    db.execute(
        "INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade) "
        "VALUES ('m_cob_r', 'cob_tpl', 'pt_BR', 'UTILITY', 'APPROVED', ?, 'envio_cobranca')",
        (_TPL_COBRANCA_ROUTER,),
    )
    db.execute(
        "INSERT INTO usuario_whatsapp_config (usuario_id, wapp_phone_id, wapp_token_cifrado) VALUES (1, '1', 'x')"
    )
    db.commit()
    return tx


def _credencial_ativa(db, titular="pf"):
    pj = None
    if titular == "pj":
        pj = db.execute(
            "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) "
            "VALUES (1, '11222333000181', 'CLÍNICA SOL')"
        ).lastrowid
    empresa = _repo_pag.criar_empresa({"nome": f"Asaas {titular}", "provedor": "asaas"}, db)
    dados = {"empresa_id": empresa, "usuario_id": 1, "titular_tipo": titular, "pessoa_juridica_id": pj}
    dados |= {"api_key_cifrada": _crypto_pag.cifrar(b"chave-da-tela").decode(), "webhook_id_publico": f"w-{titular}"}
    credencial = _repo_pag.criar_credencial(dados, db)
    _repo_pag.ativar_credencial(credencial, db)
    db.commit()
    return credencial


@pytest.mark.usefixtures("_cobranca_ligada")
def test_cobranca_emitida_pela_tela_mostra_o_envio_por_canal(client_autenticado, db_conn_com_dados, _asaas_da_tela):
    tx = _seed_cobranca(db_conn_com_dados)
    credencial = _credencial_ativa(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/cobranca-whatsapp", follow_redirects=False)

    assert resp.status_code == 303
    assert resp.headers["location"] == f"/financeiro/transacoes/{tx}?ok=cobranca"
    row = db_conn_com_dados.execute(
        "SELECT gateway_nome, gateway_cobranca_id, gateway_link_token, pagamento_credencial_id, emissor_tipo "
        "FROM transacoes_financeiras WHERE id = ?",
        (tx,),
    ).fetchone()
    assert tuple(row)[:2] == ("asaas", "pay_r") and row["gateway_link_token"]
    assert (row["pagamento_credencial_id"], row["emissor_tipo"]) == (credencial, "pf")
    fila = db_conn_com_dados.execute("SELECT COUNT(*) FROM mensagem_fila WHERE finalidade = 'envio_cobranca'")
    assert fila.fetchone()[0] == 1
    tela = client_autenticado.get(resp.headers["location"]).text
    assert "Cobrança gerada. Veja abaixo o envio por canal." in tela
    assert "Cobrança atual: asaas (pessoa física)" in tela
    assert "<td>WhatsApp</td><td>na fila de envio</td>" in tela
    assert "<td>E-mail</td><td>não enviado: o e-mail não está configurado</td>" in tela
    assert f"/financeiro/transacoes/{tx}/limpar-cobranca" in tela
    assert f"/financeiro/transacoes/{tx}/cobranca-whatsapp" not in tela
    assert "chave-da-tela" not in tela


@pytest.mark.usefixtures("_cobranca_ligada")
def test_tela_do_lancamento_so_oferece_a_cobranca_com_emissor_e_canal(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    acao = f"/financeiro/transacoes/{tx}/cobranca-whatsapp"

    sem_credencial = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    _credencial_ativa(db_conn_com_dados)
    com_canal = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    db_conn_com_dados.execute("UPDATE usuario_whatsapp_config SET ativo = 0")
    db_conn_com_dados.commit()
    sem_canal = client_autenticado.get(f"/financeiro/transacoes/{tx}").text

    assert "Cobrança por link de pagamento" in sem_credencial and acao not in sem_credencial
    assert "Nenhuma credencial de pagamento ativa e em condições de uso." in sem_credencial
    assert acao in com_canal and "Enviar cobrança</button>" in com_canal
    assert "Emissor: Profissional Teste (pessoa física)." in com_canal and 'name="emissor_tipo"' not in com_canal
    assert "WhatsApp: disponível." in com_canal
    assert "E-mail: não será usado (o e-mail não está configurado)." in com_canal
    assert acao not in sem_canal
    aviso = "Não há canal para enviar a cobrança: o WhatsApp não está configurado e o e-mail não está configurado."
    assert aviso in sem_canal
    for tela in (sem_credencial, com_canal, sem_canal):
        assert "SumUp" not in tela and "Cobrança via WhatsApp" not in tela


# Item 14.9: o aviso de credencial ausente leva o administrador direto às credenciais; o colaborador só lê o aviso.
@pytest.mark.usefixtures("_cobranca_ligada")
def test_aviso_sem_credencial_leva_o_administrador_as_credenciais(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    link = '<a href="/identity/pagamentos/credenciais/">Configurações → Cobrança por link de pagamento</a>'

    do_administrador = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    colaborador = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "col_cob@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(colaborador))
    do_colaborador = client_autenticado.get(f"/financeiro/transacoes/{tx}").text

    assert "Nenhuma credencial de pagamento ativa e em condições de uso." in do_administrador
    assert link in do_administrador
    assert link not in do_colaborador
    assert "O administrador ativa a credencial em Configurações → Cobrança por link de pagamento." in do_colaborador


@pytest.mark.usefixtures("_cobranca_ligada")
def test_cobranca_recusada_devolve_o_emissor_escolhido(client_autenticado, db_conn_com_dados, _asaas_da_tela):
    tx = _seed_cobranca(db_conn_com_dados)
    _credencial_ativa(db_conn_com_dados)
    da_pj = _credencial_ativa(db_conn_com_dados, "pj")
    acao = f"/financeiro/transacoes/{tx}/cobranca-whatsapp"

    aberta = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    sem_escolha = client_autenticado.post(acao)
    db_conn_com_dados.execute("UPDATE pessoas SET cpf = NULL WHERE id = 2")
    db_conn_com_dados.commit()
    sem_cpf = client_autenticado.post(acao, data={"emissor_tipo": "pj"})

    assert '<select id="emissor_tipo" name="emissor_tipo" required>' in aberta
    assert '<option value="pj" >CLÍNICA SOL (pessoa jurídica)</option>' in aberta and "selected" not in aberta
    assert sem_escolha.status_code == 409 and "Escolha o emissor da cobrança" in sem_escolha.text
    assert sem_cpf.status_code == 409 and "O pagador não tem um CPF válido no cadastro." in sem_cpf.text
    assert '<option value="pj" selected>CLÍNICA SOL (pessoa jurídica)</option>' in sem_cpf.text
    assert '<option value="pf" >Profissional Teste (pessoa física)</option>' in sem_cpf.text
    db_conn_com_dados.execute("UPDATE pessoas SET cpf = '11144477735' WHERE id = 2")
    db_conn_com_dados.commit()
    emitida = client_autenticado.post(acao, data={"emissor_tipo": "pj"}, follow_redirects=False)
    assert emitida.status_code == 303
    row = db_conn_com_dados.execute(
        "SELECT pagamento_credencial_id, emissor_tipo FROM transacoes_financeiras WHERE id = ?", (tx,)
    ).fetchone()
    assert tuple(row) == (da_pj, "pj")


@pytest.mark.usefixtures("_cobranca_ligada")
def test_cobranca_whatsapp_403_para_profissional(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_cob@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.post("/financeiro/transacoes/1/cobranca-whatsapp")
    assert resp.status_code == 403


# ── limpar cobrança (cancela na conta do emissor) ──────────────────────────


def _ativar_gateway(db, tx, token="tok_r", credencial=None):
    db.execute(
        "UPDATE transacoes_financeiras SET gateway_nome = 'asaas', gateway_cobranca_id = 'pay_r', "
        "gateway_link_pagamento = 'https://asaas.test/i/r', gateway_link_token = ?, "
        "gateway_status_bruto = 'PENDING' WHERE id = ?",
        (token, tx),
    )
    _repo_pag.definir_emissor_transacao(tx, credencial, db)
    db.commit()


# Item 14.8: a lista de lançamentos mostra a situação da cobrança no Asaas (antes só o detalhe mostrava).
def test_lista_de_lancamentos_mostra_a_situacao_da_cobranca(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    db_conn_com_dados.execute("UPDATE transacoes_financeiras SET descricao = 'Cobranca lista 14.8' WHERE id = ?", (tx,))
    db_conn_com_dados.commit()
    busca = {"q": "Cobranca lista", "page_size": "5"}

    sem_cobranca = client_autenticado.get("/financeiro/transacoes/buscar", params=busca).text
    _ativar_gateway(db_conn_com_dados, tx)
    pendente = client_autenticado.get("/financeiro/transacoes/buscar", params=busca).text
    db_conn_com_dados.execute("UPDATE transacoes_financeiras SET gateway_status_bruto = NULL WHERE id = ?", (tx,))
    db_conn_com_dados.commit()
    sem_status = client_autenticado.get("/financeiro/transacoes/buscar", params=busca).text

    assert "Cobranca lista 14.8" in sem_cobranca and "Cobrança:" not in sem_cobranca
    assert '<div class="text-xs text-muted">Cobrança: PENDING</div>' in pendente
    assert '<div class="text-xs text-muted">Cobrança: aguardando pagamento</div>' in sem_status


@pytest.mark.usefixtures("_cobranca_ligada")
def test_limpar_cobranca_happy_path(client_autenticado, db_conn_com_dados, _asaas_da_tela):
    tx = _seed_cobranca(db_conn_com_dados)
    _ativar_gateway(db_conn_com_dados, tx, credencial=_credencial_ativa(db_conn_com_dados))

    resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/limpar-cobranca", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/financeiro/transacoes/{tx}?ok=1"

    row = db_conn_com_dados.execute(
        "SELECT status, gateway_nome, gateway_cobranca_id, gateway_link_pagamento, gateway_link_token, "
        "gateway_status_bruto, pagamento_credencial_id, emissor_tipo FROM transacoes_financeiras WHERE id = ?",
        (tx,),
    ).fetchone()
    assert tuple(row) == ("pendente", None, None, None, None, None, None, None)
    assert _asaas_da_tela.canceladas == ["pay_r"]


@pytest.mark.usefixtures("_cobranca_ligada")
def test_limpar_cobranca_com_pagamento_confirmado_redireciona_baixa_auto(
    client_autenticado, db_conn_com_dados, _asaas_da_tela
):
    _asaas_da_tela.status_consulta = {"status": "PAID", "gateway_status_bruto": "RECEIVED", "forma_pagamento": "pix"}
    tx = _seed_cobranca(db_conn_com_dados)
    _ativar_gateway(db_conn_com_dados, tx, credencial=_credencial_ativa(db_conn_com_dados))

    resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/limpar-cobranca", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/financeiro/transacoes/{tx}?ok=baixa_auto"

    row = db_conn_com_dados.execute("SELECT status FROM transacoes_financeiras WHERE id = ?", (tx,)).fetchone()
    assert row["status"] == "pago"
    assert _asaas_da_tela.canceladas == []


@pytest.mark.usefixtures("_cobranca_ligada")
def test_limpar_cobranca_403_para_profissional(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof_limpar@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.post("/financeiro/transacoes/1/limpar-cobranca")
    assert resp.status_code == 403


@pytest.mark.usefixtures("_cobranca_ligada")
def test_limpar_cobranca_sem_gateway_ativo_409(client_autenticado, db_conn_com_dados, _asaas_da_tela):
    tx = _seed_cobranca(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/limpar-cobranca")
    assert resp.status_code == 409
    assert "cobrança de gateway ativa" in resp.text


def test_lista_parcial_categorias_financeiras_atualiza_link_novo(client_autenticado):
    resp = client_autenticado.get(
        "/financeiro/categorias/buscar", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )

    assert resp.status_code == 200
    assert 'id="link-novo-categoria"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    assert 'href="/financeiro/categorias/nova?ret_page=1&ret_q=abc&ret_page_size=20"' in resp.text


def test_index_categorias_financeiras_link_novo_uma_vez_sem_oob(client_autenticado):
    resp = client_autenticado.get("/financeiro/categorias/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-novo-categoria"') == 1
    assert 'hx-swap-oob="true"' not in resp.text


def test_lista_parcial_transacoes_atualiza_links_nova(client_autenticado):
    resp = client_autenticado.get(
        "/financeiro/transacoes/buscar",
        params={"q": "abc", "tipo": "despesa", "page_size": "20"},
        headers={"HX-Request": "true"},
    )

    assert resp.status_code == 200
    assert 'id="link-nova-despesa"' in resp.text
    assert 'id="link-nova-receita"' in resp.text
    assert resp.text.count('hx-swap-oob="true"') == 2
    ret = (
        "ret_page=1&ret_q=abc&ret_tipo=despesa&ret_status=&ret_categoria_id="
        "&ret_data_inicio=&ret_data_fim=&ret_page_size=20"
    )
    assert f'href="/financeiro/transacoes/nova?tipo=despesa&{ret}" class="btn btn-secondary"' in resp.text
    assert f'href="/financeiro/transacoes/nova?tipo=receita&{ret}" class="btn btn-primary"' in resp.text


def test_index_transacoes_links_nova_uma_vez_sem_oob(client_autenticado):
    resp = client_autenticado.get("/financeiro/transacoes/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-nova-despesa"') == 1
    assert resp.text.count('id="link-nova-receita"') == 1
    assert 'hx-swap-oob="true"' not in resp.text


# ── item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado ──


def test_post_nova_categoria_erro_devolve_nome_e_tipo(client_autenticado):
    resp = client_autenticado.post("/financeiro/categorias/nova", data={"nome": "Atendimentos", "tipo": "receita"})

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "nome") == "Atendimentos"
    assert re.search(r'value="receita"\s+selected', resp.text)


def test_post_editar_categoria_erro_devolve_o_nome_limpo(client_autenticado, db_conn_com_dados):
    cat_id = db_conn_com_dados.execute(
        "INSERT INTO categorias_financeiras (nome, tipo) VALUES ('Cat Volta', 'despesa')"
    ).lastrowid
    db_conn_com_dados.commit()

    resp = client_autenticado.post(f"/financeiro/categorias/{cat_id}/editar", data={"nome": "", "tipo": "receita"})

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "nome") == ""
    assert re.search(r'value="receita"\s+selected', resp.text)


def test_post_nova_operadora_erro_devolve_o_nome(client_autenticado, db_conn_com_dados):
    db_conn_com_dados.execute("INSERT INTO operadoras (nome) VALUES ('Amil')")
    db_conn_com_dados.commit()

    resp = client_autenticado.post("/financeiro/operadoras/nova", data={"nome": "  Amil  "})

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "nome") == "  Amil  "


def test_transacoes_post_nova_erro_devolve_o_enviado(client_autenticado, db_conn_com_dados):
    _, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    dados = _dados_transacao(
        cat_id,
        tipo="receita",
        q="Aluguel",
        descricao="Texto digitado",
        valor="321.50",
        data_vencimento="2026-09-05",
        forma_pagamento="pix",
    )

    resp = client_autenticado.post("/financeiro/transacoes/nova", data=dados)

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "valor") == "321.50"
    assert _valor_do_input(resp.text, "descricao") == "Texto digitado"
    assert _valor_do_input(resp.text, "data_vencimento") == "2026-09-05"
    assert re.search(r'value="pix"\s+selected', resp.text)
    assert _valor_do_input(resp.text, "categoria_id") == str(cat_id)
    assert _valor_do_input(resp.text, "categoria_id-busca") == "Aluguel"


@pytest.mark.parametrize("tela", ["nova", "editar"])
def test_transacoes_erro_devolve_o_valor_zero(client_autenticado, db_conn_com_dados, tela):
    t_id, cat_id = _inserir_transacao_alug(db_conn_com_dados)
    url = "/financeiro/transacoes/nova" if tela == "nova" else f"/financeiro/transacoes/{t_id}/editar"

    resp = client_autenticado.post(url, data=_dados_transacao(cat_id, tipo="despesa", valor="0"))

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "valor") == "0.00"


def test_baixa_com_erro_devolve_a_data_enviada(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/baixa", data={"data_pagamento": "2026-08-15", "forma_pagamento": ""}
    )

    assert resp.status_code == 409
    assert _valor_do_input(resp.text, "data_pagamento") == "2026-08-15"


def _lote_com_atendimentos(db):
    operadora_id = db.execute("INSERT INTO operadoras (nome) VALUES ('Unimed Volta')").lastrowid
    ids = [
        _criar_agendamento(db, operadora_id=operadora_id, inicio=inicio)
        for inicio in ("2026-07-01T10:00:00", "2026-07-02T10:00:00", "2026-06-15T10:00:00", "2026-06-16T10:00:00")
    ]
    db.commit()
    return operadora_id, ids


def _linha_do_lote(html: str, agendamento_id: int) -> str | None:
    achado = re.search(rf'<input[^>]*name="agendamento_id" value="{agendamento_id}"[^>]*>', html)
    return achado.group(0) if achado else None


def _enviar_lote(client, operadora_id, **extra):
    dados = {
        "operadora_id": str(operadora_id),
        "q": "Unimed Volta",
        "valor_total": "0",
        "data_vencimento": "2026-08-20",
        "descricao": "Lote digitado",
        "data_inicio": "2026-07-01",
        "data_fim": "2026-07-31",
        "extra_data_inicio": "2026-06-01",
        "extra_data_fim": "2026-06-30",
        **extra,
    }
    resp = client.post("/financeiro/lotes/novo", data=dados)
    assert resp.status_code == 422
    return resp


def test_lote_com_erro_devolve_o_enviado_e_so_os_marcados(client_autenticado, db_conn_com_dados):
    operadora_id, (julho, julho_fora, junho, junho_fora) = _lote_com_atendimentos(db_conn_com_dados)

    resp = _enviar_lote(client_autenticado, operadora_id, agendamento_id=[str(julho), str(junho)])

    for campo, valor in (
        ("operadora-busca", "Unimed Volta"),
        ("operadora_id", str(operadora_id)),
        ("data_inicio", "2026-07-01"),
        ("data_fim", "2026-07-31"),
        ("extra_data_inicio", "2026-06-01"),
        ("extra_data_fim", "2026-06-30"),
        ("valor_total", "0"),
        ("data_vencimento", "2026-08-20"),
        ("descricao", "Lote digitado"),
    ):
        assert _valor_do_input(resp.text, campo) == valor, campo
    assert " checked" in _linha_do_lote(resp.text, julho)
    assert " checked" in _linha_do_lote(resp.text, junho)
    assert " checked" not in _linha_do_lote(resp.text, julho_fora)
    assert _linha_do_lote(resp.text, junho_fora) is None


def test_lote_com_erro_sem_nada_marcado_volta_desmarcado(client_autenticado, db_conn_com_dados):
    operadora_id, (julho, julho_fora, _, _) = _lote_com_atendimentos(db_conn_com_dados)

    resp = _enviar_lote(client_autenticado, operadora_id)

    assert "Selecione ao menos um agendamento." in resp.text
    assert " checked" not in _linha_do_lote(resp.text, julho)
    assert " checked" not in _linha_do_lote(resp.text, julho_fora)


@pytest.mark.parametrize("operadora_id", ["", "999999"])
def test_lote_com_erro_sem_operadora_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados, operadora_id):
    resp = _enviar_lote(client_autenticado, operadora_id, q="Unim")

    assert _valor_do_input(resp.text, "operadora-busca") == "Unim"
    assert _valor_do_input(resp.text, "operadora_id") == ""
    assert _valor_do_input(resp.text, "descricao") == "Lote digitado"


# Item 1.102 do painel Achados de Uso: o formulário de editar não tem o pagador e não pode apagá-lo.
def test_transacoes_post_editar_preserva_o_pagador(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    categoria = db.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()["id"]
    t_id = db.execute(
        "INSERT INTO transacoes_financeiras (tipo, categoria_id, pessoa_id, descricao, valor, data_vencimento, status)"
        " VALUES ('despesa', ?, 2, 'Antes', 10, '2026-08-10', 'pendente')",
        (categoria,),
    ).lastrowid
    db.commit()

    resp = client_autenticado.post(
        f"/financeiro/transacoes/{t_id}/editar",
        data={"categoria_id": str(categoria), "descricao": "Depois", "valor": "10", "data_vencimento": "2026-08-10"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    linha = db.execute("SELECT pessoa_id, descricao FROM transacoes_financeiras WHERE id = ?", (t_id,)).fetchone()
    assert linha["descricao"] == "Depois"
    assert linha["pessoa_id"] == 2


# Item 1.115 do painel Achados de Uso: a volta com erro do detalhe leva os botões da abertura.
def _href_do_botao(html: str, texto: str) -> str | None:
    achado = re.search(rf'<a href="([^"]*)" class="btn btn-ghost">{re.escape(texto)}</a>', html)
    return achado.group(1) if achado else None


def test_baixa_com_erro_mantem_voltar_e_editar_da_abertura(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados)

    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/baixa", data={"forma_pagamento": ""})

    assert resp.status_code == 409
    assert _href_do_botao(resp.text, "← Voltar") == f"/financeiro/transacoes/?_anchor=transacao-row-{t_id}"
    assert _href_do_botao(resp.text, "Editar") == f"/financeiro/transacoes/{t_id}/editar"


def test_cancelar_com_erro_mantem_o_voltar_da_abertura(client_autenticado, db_conn_com_dados):
    t_id, _ = _inserir_transacao_alug(db_conn_com_dados, status="pago")

    resp = client_autenticado.post(f"/financeiro/transacoes/{t_id}/cancelar", data={})

    assert resp.status_code == 409
    assert _href_do_botao(resp.text, "← Voltar") == f"/financeiro/transacoes/?_anchor=transacao-row-{t_id}"


# ── ret_* em /financeiro/operadoras/ (item 17.10) ─────────────────────────────


def _criar_operadora(client_autenticado, nome):
    resp = client_autenticado.post("/financeiro/operadoras/nova", data={"nome": nome}, follow_redirects=False)
    return int(resp.headers["location"].split("operadora-row-")[-1])


def test_get_nova_operadora_com_ret_context_preenche_hidden_fields_e_cancel_url(client_autenticado):
    resp = client_autenticado.get("/financeiro/operadoras/nova?ret_page=3&ret_q=unimed&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="unimed"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert 'href="/financeiro/operadoras/?page=3&amp;page_size=20&amp;q=unimed"' in resp.text


def test_get_nova_operadora_sem_ret_context_cai_no_cancel_url_padrao(client_autenticado):
    resp = client_autenticado.get("/financeiro/operadoras/nova")
    assert resp.status_code == 200
    assert 'name="ret_page" value="0"' in resp.text
    assert 'href="/financeiro/operadoras/"' in resp.text


def test_post_nova_operadora_sucesso_redireciona_preservando_ret_context(client_autenticado):
    resp = client_autenticado.post(
        "/financeiro/operadoras/nova",
        data={"nome": "Operadora Retorno", "ret_page": "3", "ret_q": "unimed", "ret_page_size": "20"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "ok=1&page=3&page_size=20&q=unimed&_anchor=operadora-row-" in location


def test_post_nova_operadora_erro_422_preserva_ret_context(client_autenticado):
    resp = client_autenticado.post(
        "/financeiro/operadoras/nova",
        data={"nome": "", "ret_page": "3", "ret_q": "unimed", "ret_page_size": "20"},
    )
    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="unimed"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text


def test_get_editar_operadora_com_ret_context_preenche_hidden_fields_e_cancel_url(client_autenticado):
    op_id = _criar_operadora(client_autenticado, "Operadora Editavel")
    resp = client_autenticado.get(f"/financeiro/operadoras/{op_id}/editar?ret_page=3&ret_q=unimed&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="unimed"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert f"page=3&amp;page_size=20&amp;q=unimed&amp;_anchor=operadora-row-{op_id}" in resp.text


def test_get_editar_operadora_sem_ret_context_mantem_cancel_url_com_ancora(client_autenticado):
    op_id = _criar_operadora(client_autenticado, "Operadora Sem Retorno")
    resp = client_autenticado.get(f"/financeiro/operadoras/{op_id}/editar")
    assert resp.status_code == 200
    assert f'href="/financeiro/operadoras/?_anchor=operadora-row-{op_id}"' in resp.text


def test_post_editar_operadora_sucesso_redireciona_preservando_ret_context(client_autenticado):
    op_id = _criar_operadora(client_autenticado, "Operadora Editavel 2")
    resp = client_autenticado.post(
        f"/financeiro/operadoras/{op_id}/editar",
        data={"nome": "Operadora Editavel 2 Renomeada", "ret_page": "3", "ret_q": "unimed", "ret_page_size": "20"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == (
        f"/financeiro/operadoras/?ok=1&page=3&page_size=20&q=unimed&_anchor=operadora-row-{op_id}"
    )


def test_post_editar_operadora_erro_422_preserva_ret_context(client_autenticado):
    op_id = _criar_operadora(client_autenticado, "Operadora Editavel 3")
    resp = client_autenticado.post(
        f"/financeiro/operadoras/{op_id}/editar",
        data={"nome": "", "ret_page": "3", "ret_q": "unimed", "ret_page_size": "20"},
    )
    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="unimed"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert f"page=3&amp;page_size=20&amp;q=unimed&amp;_anchor=operadora-row-{op_id}" in resp.text


def test_editar_link_na_listagem_de_operadoras_inclui_ret_context(client_autenticado):
    op_id = _criar_operadora(client_autenticado, "Operadora Listagem")
    resp = client_autenticado.get("/financeiro/operadoras/buscar?page=1&page_size=20&q=Listagem")
    assert resp.status_code == 200
    assert f"/financeiro/operadoras/{op_id}/editar?ret_page=1&ret_q=Listagem&ret_page_size=20" in resp.text


def test_nova_operadora_link_no_index_inclui_ret_context(client_autenticado):
    resp = client_autenticado.get("/financeiro/operadoras/?page=1&page_size=20")
    assert resp.status_code == 200
    assert 'href="/financeiro/operadoras/nova?ret_page=1&ret_q=&ret_page_size=20"' in resp.text


def test_lista_parcial_operadoras_atualiza_link_novo(client_autenticado):
    resp = client_autenticado.get(
        "/financeiro/operadoras/buscar", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )
    assert resp.status_code == 200
    assert 'id="link-novo-operadora"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    assert 'href="/financeiro/operadoras/nova?ret_page=1&ret_q=abc&ret_page_size=20"' in resp.text


# ── item 25.3: lançamento com cobrança em aberto no Asaas ──────────────────


def test_detalhe_com_cobranca_em_aberto_nao_oferece_baixa_nem_cancelamento(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    antes = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    assert f"/financeiro/transacoes/{tx}/baixa" in antes and "modal-cancelar" in antes
    _ativar_gateway(db_conn_com_dados, tx)
    tela = client_autenticado.get(f"/financeiro/transacoes/{tx}").text
    assert "uma cobrança em aberto no Asaas" in tela
    assert f"/financeiro/transacoes/{tx}/baixa" not in tela
    assert "modal-cancelar" not in tela


@pytest.mark.parametrize("acao", ["baixa", "cancelar"])
def test_baixa_e_cancelamento_com_cobranca_em_aberto_voltam_409(client_autenticado, db_conn_com_dados, acao):
    tx = _seed_cobranca(db_conn_com_dados)
    _ativar_gateway(db_conn_com_dados, tx)
    resp = client_autenticado.post(
        f"/financeiro/transacoes/{tx}/{acao}", data={"forma_pagamento": "dinheiro"}, follow_redirects=False
    )
    assert resp.status_code == 409
    assert "Use &#39;Limpar cobrança&#39; antes de" in resp.text
    atual = db_conn_com_dados.execute("SELECT status FROM transacoes_financeiras WHERE id = ?", (tx,)).fetchone()
    assert atual["status"] == "pendente"


def test_editar_o_valor_com_cobranca_em_aberto_volta_o_formulario_com_o_aviso(client_autenticado, db_conn_com_dados):
    tx = _seed_cobranca(db_conn_com_dados)
    _ativar_gateway(db_conn_com_dados, tx)
    assert "só mudam depois de" in client_autenticado.get(f"/financeiro/transacoes/{tx}/editar").text
    dados = {"categoria_id": "1", "descricao": "Consulta", "valor": "80.00", "data_vencimento": "2026-09-30"}
    resp = client_autenticado.post(f"/financeiro/transacoes/{tx}/editar", data=dados, follow_redirects=False)
    assert resp.status_code == 422
    assert "antes de mudar o valor, o vencimento ou o pagador" in resp.text
    assert _valor_do_input(resp.text, "valor") == "80.00"


# Item 25.12 (F5-03): antes, valor=inf era gravado e a lista e o painel passavam a responder 500.
@pytest.mark.parametrize("valor", ["inf", "nan", "1e999"])
def test_lancamento_com_valor_que_nao_e_numero_volta_com_erro(client_autenticado, db_conn_com_dados, valor):
    categoria = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE nome = 'Aluguel'").fetchone()
    dados = {**_dados_transacao(categoria["id"]), "tipo": "despesa", "valor": valor}

    resp = client_autenticado.post("/financeiro/transacoes/nova", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert "Informe um valor" in resp.text
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM transacoes_financeiras").fetchone()[0] == 0


@pytest.mark.parametrize("valor", ["inf", "nan", "1e999"])
def test_servico_com_valor_que_nao_e_numero_volta_com_erro(client_autenticado, db_conn_com_dados, valor):
    dados = {"codigo": "S9", "descricao": "Limpeza", "valor_unitario": valor}

    resp = client_autenticado.post("/servicos/novo", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert db_conn_com_dados.execute("SELECT COUNT(*) FROM servicos WHERE codigo = 'S9'").fetchone()[0] == 0


# Item 25.24: as duas recusas chegam à tela com o motivo.
def test_reaberto_no_lote_recusa_a_baixa_e_a_retirada_da_operadora_com_o_motivo(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    op_id = db.execute("INSERT INTO operadoras (nome) VALUES ('Unimed')").lastrowid
    ag_id = _criar_agendamento(db, operadora_id=op_id)
    db.commit()
    dados = {"operadora_id": op_id, "agendamento_id": ag_id, "valor_total": "100.00", "data_vencimento": "2026-08-01"}
    resp = client_autenticado.post("/financeiro/lotes/novo", data=dados, follow_redirects=False)
    assert resp.status_code == 303
    lote_id = db.execute("SELECT id FROM transacoes_financeiras").fetchone()["id"]
    assert client_autenticado.post(f"/atendimento/{ag_id}/reabrir", follow_redirects=False).status_code < 400

    baixa = client_autenticado.post(f"/financeiro/transacoes/{lote_id}/baixa", data={"forma_pagamento": "convenio"})
    edicao = client_autenticado.post(f"/atendimento/{ag_id}/editar", data={"operadora_id": "", "observacoes": ""})

    assert baixa.status_code == 409
    assert "atendimento que não está concluído" in baixa.text
    assert edicao.status_code == 422
    assert "receita ativa" in edicao.text
    row = db.execute("SELECT operadora_id FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["operadora_id"] == op_id
