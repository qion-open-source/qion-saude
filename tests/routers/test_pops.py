import re

import pytest

from app.dependencies import criar_cookie_sessao
from app.services import pops as svc
from app.services import pops_pdf as svc_pdf
from tests.conftest import criar_usuario_com_papel


def _dados_modelo(**overrides):
    dados = {
        "categoria_id": 1,
        "codigo_pop": "POP-BIO-001",
        "titulo": "Higienização de mãos",
        "orgao_regulador": "ANVISA",
        "conteudo": "<p>Conteúdo do procedimento</p>",
        "versao": "1.0",
        "fonte_cabecalho": "auto",
    }
    dados.update(overrides)
    return dados


def _mock_pdf(monkeypatch):
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: b"%PDF-FAKE")


def _criar_modelo_via_http(client, **overrides) -> int:
    resp = client.post("/pops/", data=_dados_modelo(**overrides), follow_redirects=False)
    assert resp.status_code == 303
    return int(resp.headers["location"].split("pop-row-")[1])


def _criar_categoria_via_http(client, nome: str, descricao: str = "") -> int:
    resp = client.post("/pops/categorias/", data={"nome": nome, "descricao": descricao}, follow_redirects=False)
    assert resp.status_code == 303
    return int(resp.headers["location"].split("pop-categoria-row-")[1])


# ── RBAC ──────────────────────────────────────────────────────────────────────


def test_profissional_403_nas_rotas_de_gestao(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "profissional-x@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_autenticado.get("/pops/novo").status_code == 403
    assert client_autenticado.post("/pops/", data=_dados_modelo()).status_code == 403
    assert client_autenticado.get("/pops/categorias/").status_code == 403
    assert client_autenticado.post("/pops/categorias/", data={"nome": "X"}).status_code == 403
    assert client_autenticado.post("/pops/caderno", data={"ids": [1]}).status_code == 403


def test_profissional_403_em_todo_o_modulo_incl_listagem_e_impressao(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "profissional-y@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_autenticado.get("/pops/").status_code == 403
    assert client_autenticado.get("/pops/buscar").status_code == 403
    assert client_autenticado.get(f"/pops/{modelo_id}/imprimir").status_code == 403
    assert client_autenticado.post(f"/pops/{modelo_id}/pdf").status_code == 403


def test_colaborador_403_nas_rotas_de_mutacao_e_categorias_e_importacao(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colaborador-x@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_autenticado.post("/pops/", data=_dados_modelo(codigo_pop="POP-COLAB-1")).status_code == 403
    assert client_autenticado.get(f"/pops/{modelo_id}/editar").status_code == 403
    assert client_autenticado.post(f"/pops/{modelo_id}", data=_dados_modelo()).status_code == 403
    assert client_autenticado.post(f"/pops/{modelo_id}/inativar").status_code == 403
    assert client_autenticado.post(f"/pops/{modelo_id}/reativar").status_code == 403
    assert client_autenticado.get("/pops/categorias/").status_code == 403
    assert client_autenticado.post("/pops/categorias/", data={"nome": "X"}).status_code == 403
    assert client_autenticado.get("/pops/importar").status_code == 403


def test_colaborador_200_na_listagem_e_sucesso_na_impressao(client_autenticado, db_conn_com_dados, monkeypatch):
    _mock_pdf(monkeypatch)
    modelo_id = _criar_modelo_via_http(client_autenticado)

    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colaborador-y@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    assert client_autenticado.get("/pops/").status_code == 200
    assert client_autenticado.get(f"/pops/{modelo_id}/imprimir").status_code == 200
    assert client_autenticado.post(f"/pops/{modelo_id}/pdf").status_code == 200
    assert client_autenticado.post("/pops/caderno", data={"ids": [modelo_id]}).status_code == 200


# ── Filtros (conformidade CR4 — fix search-bar/filter-bar) ────────────────────


def test_lista_usa_filter_bar_para_os_filtros(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert 'id="form-filtros-pops"' in resp.text
    assert 'class="filter-bar"' in resp.text


def test_lista_nao_tem_select_dentro_de_search_bar(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert 'class="search-bar"' not in resp.text


def test_caderno_form_nao_contem_campos_de_filtro(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    inicio_form_caderno = resp.text.index('id="form-caderno"')
    fim_form_caderno = resp.text.index("</form>", inicio_form_caderno)
    trecho_form_caderno = resp.text[inicio_form_caderno:fim_form_caderno]
    assert 'name="categoria_id"' not in trecho_form_caderno
    assert 'name="orgao_regulador"' not in trecho_form_caderno
    assert 'name="q"' not in trecho_form_caderno


def test_buscar_combina_filtros_de_texto_categoria_e_orgao(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-001", titulo="A")
    _criar_modelo_via_http(client_autenticado, categoria_id=2, codigo_pop="POP-LIM-001", titulo="B")

    resp = client_autenticado.get(
        "/pops/buscar", params={"categoria_id": 1, "orgao_regulador": "ANVISA", "q": "POP-BIO"}
    )
    assert resp.status_code == 200
    assert "POP-BIO-001" in resp.text
    assert "POP-LIM-001" not in resp.text


# ── Regressão do 422 (categoria_id="" via hx-include no form inteiro) ────────


def test_buscar_com_categoria_id_vazio_nao_retorna_422(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-001", titulo="Higienização")
    resp = client_autenticado.get("/pops/buscar?q=Higieniza%C3%A7%C3%A3o&categoria_id=&orgao_regulador=&page=1")
    assert resp.status_code == 200
    assert "POP-BIO-001" in resp.text


def test_buscar_com_orgao_e_categoria_id_vazio_nao_retorna_422(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-COF-001", titulo="X", orgao_regulador="COFEN")
    resp = client_autenticado.get("/pops/buscar?orgao_regulador=COFEN&q=&categoria_id=&page=1")
    assert resp.status_code == 200
    assert "POP-COF-001" in resp.text


def test_lista_com_categoria_id_vazio_nao_retorna_422(client_autenticado):
    resp = client_autenticado.get("/pops/?q=&categoria_id=&orgao_regulador=&page=1")
    assert resp.status_code == 200


def test_buscar_com_categoria_id_invalido_e_tratado_como_vazio(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-001", titulo="A")
    resp = client_autenticado.get("/pops/buscar?categoria_id=lixo")
    assert resp.status_code == 200
    assert "POP-BIO-001" in resp.text


def test_buscar_com_categoria_id_valido_continua_filtrando(client_autenticado):
    _criar_modelo_via_http(client_autenticado, categoria_id=1, codigo_pop="POP-BIO-001", titulo="A")
    _criar_modelo_via_http(client_autenticado, categoria_id=2, codigo_pop="POP-LIM-001", titulo="B")
    resp = client_autenticado.get("/pops/buscar?categoria_id=1")
    assert resp.status_code == 200
    assert "POP-BIO-001" in resp.text
    assert "POP-LIM-001" not in resp.text


# ── Select de Órgão Regulador (D2) ───────────────────────────────────────────


def test_lista_filtro_orgao_busca_sem_select(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert '<select id="filtro-orgao"' not in resp.text
    assert 'id="filtro-orgao-busca"' in resp.text
    assert "Todos os órgãos" in resp.text


def test_orgaos_buscar_filtro_inclui_em_uso_ordenado_alfabeticamente(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-A", titulo="A", orgao_regulador="ANVISA")
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-B", titulo="B", orgao_regulador="COFEN")

    resp = client_autenticado.get("/pops/orgaos/buscar-filtro")
    assert resp.status_code == 200
    assert resp.text.count('data-valor="ANVISA"') == 1
    assert resp.text.count('data-valor="COFEN"') == 1
    # ordem alfabética: ANVISA antes de COFEN
    assert resp.text.index("ANVISA") < resp.text.index("COFEN")


# ── autocomplete de categoria e órgão regulador (filtro pops/index.html) ─────


def test_categorias_buscar_filtro_sem_q_nao_retorna_itens(client_autenticado):
    resp = client_autenticado.get("/pops/categorias/buscar-filtro")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_categorias_buscar_filtro_um_caractere_nao_retorna_itens(client_autenticado):
    resp = client_autenticado.get("/pops/categorias/buscar-filtro?q=B")
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_categorias_buscar_filtro_com_q_retorna_item(client_autenticado):
    resp = client_autenticado.get("/pops/categorias/buscar-filtro?q=Biosseguran")
    assert resp.status_code == 200
    assert 'data-id="1"' in resp.text
    assert "Biossegurança" in resp.text


def test_orgaos_buscar_filtro_sem_q_retorna_canonicos(client_autenticado):
    resp = client_autenticado.get("/pops/orgaos/buscar-filtro")
    assert resp.status_code == 200
    assert "dropdown-item" in resp.text
    assert "ANVISA" in resp.text


def test_orgaos_buscar_filtro_case_insensitive(client_autenticado):
    resp = client_autenticado.get("/pops/orgaos/buscar-filtro?q=anvisa")
    assert resp.status_code == 200
    assert "ANVISA" in resp.text


def test_orgaos_buscar_filtro_inclui_canonico_nao_usado(client_autenticado):
    resp = client_autenticado.get("/pops/orgaos/buscar-filtro?q=crm")
    assert resp.status_code == 200
    assert "CRM" in resp.text


def test_orgaos_buscar_filtro_sem_acento_acha_grafia_com_acento(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-V1", titulo="V1", orgao_regulador="Vigilância Sanitária")

    resp = client_autenticado.get("/pops/orgaos/buscar-filtro?q=vigilancia")
    assert resp.status_code == 200
    assert 'data-valor="Vigilância Sanitária"' in resp.text


def test_orgaos_buscar_filtro_com_acento_acha_grafia_sem_acento(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-V2", titulo="V2", orgao_regulador="VIGILANCIA SANITARIA")

    resp = client_autenticado.get("/pops/orgaos/buscar-filtro?q=Vigilância")
    assert resp.status_code == 200
    assert 'data-valor="VIGILANCIA SANITARIA"' in resp.text


def test_lista_filtro_categoria_id_preenche_busca_com_nome(client_autenticado):
    resp = client_autenticado.get("/pops/?categoria_id=1")
    assert resp.status_code == 200
    assert 'id="filtro-categoria-busca"' in resp.text
    assert 'value="Biossegurança"' in resp.text


def test_lista_filtro_orgao_regulador_preenche_busca_com_valor(client_autenticado):
    resp = client_autenticado.get("/pops/?orgao_regulador=ANVISA")
    assert resp.status_code == 200
    inicio = resp.text.index('id="filtro-orgao-busca"')
    trecho = resp.text[inicio : resp.text.index(">", inicio)]
    assert 'value="ANVISA"' in trecho


def test_lista_limpar_filtros_inclui_os_4_ids_novos(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    esperado = "#filtro-categoria-busca, #filtro-categoria-id, #filtro-orgao-busca, #filtro-orgao-id, #busca"
    assert f'data-clear="{esperado}"' in resp.text


def test_busca_hx_include_nao_aponta_para_form_inteiro(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert "hx-include=\"#form-filtros-pops, [name='page_size']\"" not in resp.text


def test_busca_hx_include_lista_campos_reais_da_lista(client_autenticado):
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    esperado = "hx-include=\"#busca, #filtro-categoria-id, #filtro-orgao-id, [name='page_size']\""
    assert resp.text.count(esperado) == 3  # #busca, hidden categoria_id, hidden orgao_regulador


def test_busca_categoria_e_orgao_mantem_hx_include_this(client_autenticado):
    # Os campos de typeahead continuam isolados -- não fazem parte da correção
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert resp.text.count('hx-include="this"') == 2


def test_paginacao_pops_hx_include_nao_aponta_para_form_inteiro(client_autenticado):
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-PAG-001", titulo="Paginação")
    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert 'hx-include="#form-filtros-pops"' not in resp.text
    assert 'hx-include="#busca, #filtro-categoria-id, #filtro-orgao-id"' in resp.text


def test_form_novo_orgao_regulador_e_select_sem_datalist(client_autenticado):
    resp = client_autenticado.get("/pops/novo")
    assert resp.status_code == 200
    assert '<select id="orgao_regulador"' in resp.text
    assert 'value="ANVISA"' in resp.text
    assert 'value="CREFITO"' in resp.text
    assert '<option value="">Sem órgão regulador</option>' in resp.text
    assert 'list="lista-orgaos-reguladores"' not in resp.text
    assert '<datalist id="lista-orgaos-reguladores"' not in resp.text


def test_form_editar_orgao_fora_da_lista_canonica_aparece_selected(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado, orgao_regulador="CFM")

    resp = client_autenticado.get(f"/pops/{modelo_id}/editar")
    assert resp.status_code == 200
    inicio = resp.text.index('id="orgao_regulador"')
    fim = resp.text.index("</select>", inicio)
    trecho_select = resp.text[inicio:fim]
    assert '<option value="CFM" selected>CFM</option>' in trecho_select


def test_editar_altera_orgao_regulador_e_limpar_persiste_nulo(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado, orgao_regulador="ANVISA")

    resp = client_autenticado.post(
        f"/pops/{modelo_id}", data=_dados_modelo(orgao_regulador="COFEN"), follow_redirects=False
    )
    assert resp.status_code == 303
    modelo = svc.buscar_modelo(modelo_id, db_conn_com_dados)
    assert modelo["orgao_regulador"] == "COFEN"

    resp = client_autenticado.post(f"/pops/{modelo_id}", data=_dados_modelo(orgao_regulador=""), follow_redirects=False)
    assert resp.status_code == 303
    modelo = svc.buscar_modelo(modelo_id, db_conn_com_dados)
    assert modelo["orgao_regulador"] is None


def test_rerender_de_erro_no_cadastro_contem_select_orgao(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.post("/pops/", data=_dados_modelo(titulo="Outro"))
    assert resp.status_code == 409
    assert '<select id="orgao_regulador"' in resp.text


def test_lista_oculta_imprimir_e_checkbox_de_pop_inativo(client_autenticado):
    id_ativo = _criar_modelo_via_http(client_autenticado, codigo_pop="POP-ATIVO", titulo="Ativo")
    id_inativo = _criar_modelo_via_http(client_autenticado, codigo_pop="POP-INATIVO", titulo="Inativo")
    client_autenticado.post(f"/pops/{id_inativo}/inativar")

    resp = client_autenticado.get("/pops/")
    assert resp.status_code == 200
    assert f'href="/pops/{id_ativo}/imprimir?ret_page=1' in resp.text
    assert f"/pops/{id_inativo}/imprimir" not in resp.text

    inicio = resp.text.index(f'id="pop-row-{id_inativo}"')
    fim = resp.text.index("</tr>", inicio)
    trecho_inativo = resp.text[inicio:fim]
    assert 'name="ids"' not in trecho_inativo

    inicio_ativo = resp.text.index(f'id="pop-row-{id_ativo}"')
    fim_ativo = resp.text.index("</tr>", inicio_ativo)
    trecho_ativo = resp.text[inicio_ativo:fim_ativo]
    assert 'name="ids"' in trecho_ativo


def test_swap_pos_inativacao_remove_imprimir_e_reativacao_o_traz_de_volta(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    resp_inativar = client_autenticado.post(f"/pops/{modelo_id}/inativar")
    assert resp_inativar.status_code == 200
    assert "Imprimir" not in resp_inativar.text

    resp_reativar = client_autenticado.post(f"/pops/{modelo_id}/reativar")
    assert resp_reativar.status_code == 200
    assert "Imprimir" in resp_reativar.text


def test_defesa_404_persiste_para_imprimir_e_pdf_de_pop_inativo(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    modelo_id = _criar_modelo_via_http(client_autenticado)
    client_autenticado.post(f"/pops/{modelo_id}/inativar")

    assert client_autenticado.get(f"/pops/{modelo_id}/imprimir").status_code == 404
    assert client_autenticado.post(f"/pops/{modelo_id}/pdf").status_code == 404


# ── CRUD de modelos via HTTP ──────────────────────────────────────────────────


def test_criar_modelo_via_http_redireciona_com_anchor(client_autenticado):
    resp = client_autenticado.post("/pops/", data=_dados_modelo(), follow_redirects=False)
    assert resp.status_code == 303
    assert "pop-row-" in resp.headers["location"]


def test_criar_modelo_codigo_duplicado_retorna_409(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.post("/pops/", data=_dados_modelo(titulo="Outro"))
    assert resp.status_code == 409


def test_criar_modelo_titulo_vazio_retorna_422(client_autenticado):
    resp = client_autenticado.post("/pops/", data=_dados_modelo(titulo=""))
    assert resp.status_code == 422


def test_editar_modelo_inexistente_404(client_autenticado):
    assert client_autenticado.get("/pops/99999/editar").status_code == 404
    assert client_autenticado.post("/pops/99999", data=_dados_modelo()).status_code == 404


def test_editar_modelo_via_http(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    resp = client_autenticado.post(
        f"/pops/{modelo_id}", data=_dados_modelo(titulo="Título Editado"), follow_redirects=False
    )
    assert resp.status_code == 303

    resp_lista = client_autenticado.get("/pops/")
    assert "Título Editado" in resp_lista.text


def test_inativar_e_reativar_modelo_via_http(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    resp_inativar = client_autenticado.post(f"/pops/{modelo_id}/inativar")
    assert resp_inativar.status_code == 200
    assert "Reativar" in resp_inativar.text

    resp_reativar = client_autenticado.post(f"/pops/{modelo_id}/reativar")
    assert resp_reativar.status_code == 200
    assert "Inativar" in resp_reativar.text


def test_inativar_modelo_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.post("/pops/99999/inativar")
    assert resp.status_code == 404
    assert resp.json() == {"erro": "Modelo de POP não encontrado."}


# ── PDF individual ────────────────────────────────────────────────────────────


def test_gerar_pdf_individual_retorna_inline(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    modelo_id = _criar_modelo_via_http(client_autenticado)

    resp = client_autenticado.post(f"/pops/{modelo_id}/pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "inline" in resp.headers["content-disposition"]
    assert resp.headers.get("cache-control") == "private, no-store"
    assert resp.content == b"%PDF-FAKE"


def test_gerar_pdf_modelo_inexistente_404(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    resp = client_autenticado.post("/pops/99999/pdf")
    assert resp.status_code == 404


def test_gerar_pdf_nao_persiste_em_documentos_arquivos(client_autenticado, db_conn_com_dados, monkeypatch):
    _mock_pdf(monkeypatch)
    modelo_id = _criar_modelo_via_http(client_autenticado)

    total_antes = db_conn_com_dados.execute("SELECT COUNT(*) FROM documentos_arquivos").fetchone()[0]
    client_autenticado.post(f"/pops/{modelo_id}/pdf")
    total_depois = db_conn_com_dados.execute("SELECT COUNT(*) FROM documentos_arquivos").fetchone()[0]
    assert total_antes == total_depois == 0


def test_imprimir_carrega_conteudo_interpolado(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado, conteudo="<p>{{codigo_pop}}</p>")

    resp = client_autenticado.get(f"/pops/{modelo_id}/imprimir")
    assert resp.status_code == 200
    assert "POP-BIO-001" in resp.text


def test_imprimir_modelo_inexistente_404(client_autenticado):
    assert client_autenticado.get("/pops/99999/imprimir").status_code == 404


def test_get_imprimir_com_ret_context_preenche_cancel_url(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get(f"/pops/{modelo_id}/imprimir?ret_page=3&ret_page_size=20")
    assert resp.status_code == 200
    assert "page=3" in resp.text
    assert "page_size=20" in resp.text
    # cancel_url é usado em "← Voltar" (cabeçalho) e "Cancelar" (rodapé do form) — os 2 devem
    # carregar a mesma âncora, com o contexto de página/tamanho preservado.
    assert resp.text.count(f"pop-row-{modelo_id}") == 2


# ── Caderno ───────────────────────────────────────────────────────────────────


def test_caderno_com_multiplos_ids(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    id_a = _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-001", titulo="A")
    id_b = _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-002", titulo="B")

    resp = client_autenticado.post("/pops/caderno", data={"ids": [id_a, id_b]})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers.get("cache-control") == "private, no-store"


def test_caderno_ignora_ids_invalidos(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    id_a = _criar_modelo_via_http(client_autenticado)

    resp = client_autenticado.post("/pops/caderno", data={"ids": [id_a, 99999]})
    assert resp.status_code == 200


def test_caderno_sem_ids_validos_retorna_404(client_autenticado, monkeypatch):
    _mock_pdf(monkeypatch)
    resp = client_autenticado.post("/pops/caderno", data={"ids": ["99999"]})
    assert resp.status_code == 404


# ── Categorias ────────────────────────────────────────────────────────────────


def test_criar_categoria_via_http(client_autenticado):
    resp = client_autenticado.post(
        "/pops/categorias/",
        data={"nome": "Odontologia", "descricao": "POPs odonto"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "pop-categoria-row-" in resp.headers["location"]


def test_criar_categoria_duplicada_409(client_autenticado):
    resp = client_autenticado.post("/pops/categorias/", data={"nome": "Biossegurança"})
    assert resp.status_code == 409


def test_editar_categoria_inexistente_404(client_autenticado):
    assert client_autenticado.get("/pops/categorias/99999/editar").status_code == 404


def test_inativar_e_reativar_categoria_via_http(client_autenticado):
    categoria_id = _criar_categoria_via_http(client_autenticado, "Temp")

    resp = client_autenticado.post(f"/pops/categorias/{categoria_id}/inativar")
    assert resp.status_code == 200

    resp = client_autenticado.post(f"/pops/categorias/{categoria_id}/reativar")
    assert resp.status_code == 200


# ── page_size configurável ───────────────────────────────────────────────────


def test_buscar_modelos_sem_page_size_usa_default_5(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get("/pops/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_modelos_page_size_valido_e_respeitado(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get("/pops/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_modelos_page_size_invalido_cai_no_default(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get("/pops/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_categorias_sem_page_size_usa_default_5(client_autenticado):
    _criar_categoria_via_http(client_autenticado, "Categoria PS")
    resp = client_autenticado.get("/pops/categorias/buscar")
    assert '<option value="5" selected>5</option>' in resp.text


def test_buscar_categorias_page_size_valido_e_respeitado(client_autenticado):
    _criar_categoria_via_http(client_autenticado, "Categoria PS2")
    resp = client_autenticado.get("/pops/categorias/buscar?page_size=20")
    assert '<option value="20" selected>20</option>' in resp.text


def test_buscar_categorias_page_size_invalido_cai_no_default(client_autenticado):
    _criar_categoria_via_http(client_autenticado, "Categoria PS3")
    resp = client_autenticado.get("/pops/categorias/buscar?page_size=999")
    assert '<option value="5" selected>5</option>' in resp.text


# ── Achado 2 — retorno de criação/edição preserva contexto ──


def test_get_novo_com_ret_context_preenche_hidden_fields(client_autenticado):
    resp = client_autenticado.get(
        "/pops/novo?ret_page=3&ret_q=abc&ret_categoria_id=2&ret_orgao_regulador=ANVISA&ret_page_size=20"
    )
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="abc"' in resp.text
    assert 'name="ret_categoria_id" value="2"' in resp.text
    assert 'name="ret_orgao_regulador" value="ANVISA"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text


def test_get_novo_sem_ret_context_usa_pops_root_como_cancel_url(client_autenticado):
    resp = client_autenticado.get("/pops/novo")
    assert resp.status_code == 200
    assert 'href="/pops/"' in resp.text


def test_get_editar_com_ret_context_preenche_cancel_url(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get(f"/pops/{modelo_id}/editar?ret_page=3&ret_page_size=20")
    assert resp.status_code == 200
    assert "page=3" in resp.text
    assert "page_size=20" in resp.text
    assert f"pop-row-{modelo_id}" in resp.text


def test_post_novo_sucesso_redireciona_preservando_ret_context(client_autenticado):
    dados = _dados_modelo()
    dados.update(ret_page="3", ret_q="abc", ret_page_size="20")
    resp = client_autenticado.post("/pops/", data=dados, follow_redirects=False)
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3" in location
    assert "page_size=20" in location
    assert "q=abc" in location
    assert "pop-row-" in location


def test_post_editar_sucesso_redireciona_preservando_ret_context(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    dados = _dados_modelo(titulo="Título Editado")
    dados.update(ret_page="3", ret_categoria_id="1", ret_page_size="40")
    resp = client_autenticado.post(f"/pops/{modelo_id}", data=dados, follow_redirects=False)
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3" in location
    assert "page_size=40" in location
    assert "categoria_id=1" in location
    assert f"pop-row-{modelo_id}" in location


def test_post_novo_erro_validacao_preserva_ret_context_no_form_reexibido(client_autenticado):
    dados = _dados_modelo(titulo="")
    dados.update(ret_page="3", ret_q="abc", ret_page_size="20")
    resp = client_autenticado.post("/pops/", data=dados)
    assert resp.status_code == 422
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="abc"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text


def test_post_editar_erro_preserva_ret_context(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-002", titulo="Outro")
    dados = _dados_modelo(codigo_pop="POP-BIO-002")  # duplicado -> 409
    dados.update(ret_page="2", ret_page_size="10")
    resp = client_autenticado.post(f"/pops/{modelo_id}", data=dados)
    assert resp.status_code == 409
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text


def test_editar_link_na_listagem_inclui_ret_page_size(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get("/pops/?page_size=20")
    assert resp.status_code == 200
    assert "ret_page_size=20" in resp.text
    assert "ret_page=1" in resp.text


def test_imprimir_link_na_listagem_inclui_ret_context(client_autenticado):
    _criar_modelo_via_http(client_autenticado)
    resp = client_autenticado.get("/pops/?page_size=20")
    assert resp.status_code == 200
    assert "/imprimir?ret_page=1" in resp.text
    assert "ret_page_size=20" in resp.text


# ── ret_page_size em /pops/categorias/ ───────────────────────────────────────


def test_categorias_get_novo_com_ret_context_preenche_hidden_fields_e_cancel_url(client_autenticado):
    resp = client_autenticado.get("/pops/categorias/novo?ret_page=3&ret_q=clinica&ret_page_size=20")
    assert resp.status_code == 200
    assert 'name="ret_page" value="3"' in resp.text
    assert 'name="ret_q" value="clinica"' in resp.text
    assert 'name="ret_page_size" value="20"' in resp.text
    assert "page=3" in resp.text
    assert "page_size=20" in resp.text
    assert "q=clinica" in resp.text


def test_categorias_get_editar_com_ret_context_preenche_cancel_url_com_anchor(client_autenticado):
    categoria_id = _criar_categoria_via_http(client_autenticado, "Categoria Ret")
    resp = client_autenticado.get(f"/pops/categorias/{categoria_id}/editar?ret_page=3&ret_page_size=20")
    assert resp.status_code == 200
    assert "page=3" in resp.text
    assert "page_size=20" in resp.text
    assert f"pop-categoria-row-{categoria_id}" in resp.text


def test_categorias_post_novo_sucesso_redireciona_preservando_ret_context(client_autenticado):
    resp = client_autenticado.post(
        "/pops/categorias/",
        data={
            "nome": "Categoria Nova Ret",
            "descricao": "",
            "ret_page": "3",
            "ret_q": "clinica",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3" in location
    assert "page_size=20" in location
    assert "q=clinica" in location
    assert "pop-categoria-row-" in location


def test_categorias_post_editar_sucesso_redireciona_preservando_ret_context(client_autenticado):
    categoria_id = _criar_categoria_via_http(client_autenticado, "Categoria Editar Ret")
    resp = client_autenticado.post(
        f"/pops/categorias/{categoria_id}",
        data={
            "nome": "Categoria Editar Ret Atualizada",
            "descricao": "",
            "ret_page": "3",
            "ret_q": "clinica",
            "ret_page_size": "20",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert "page=3" in location
    assert "page_size=20" in location
    assert "q=clinica" in location
    assert f"pop-categoria-row-{categoria_id}" in location


def test_categorias_post_editar_erro_preserva_ret_context_no_form_reexibido(client_autenticado):
    categoria_id = _criar_categoria_via_http(client_autenticado, "Categoria Dup Ret")
    resp = client_autenticado.post(
        f"/pops/categorias/{categoria_id}",
        data={
            "nome": "Biossegurança",  # duplicado -> 409
            "descricao": "",
            "ret_page": "2",
            "ret_page_size": "10",
        },
    )
    assert resp.status_code == 409
    assert 'name="ret_page" value="2"' in resp.text
    assert 'name="ret_page_size" value="10"' in resp.text


def test_categorias_editar_link_na_listagem_inclui_ret_page_size(client_autenticado):
    _criar_categoria_via_http(client_autenticado, "Categoria Link Ret")
    resp = client_autenticado.get("/pops/categorias/buscar?page=1&page_size=20")
    assert resp.status_code == 200
    assert "ret_page_size=20" in resp.text
    assert "ret_page=1" in resp.text


# ── limpeza de HTML antes de entregar ao editor (N-01) ────────────────────────

_HTML_ANTIGO_PERIGOSO = '<p>Texto</p><img src="x" onerror="marcaXSS(1)">'


def test_editar_modelo_pop_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    db_conn_com_dados.execute("UPDATE pop_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, modelo_id))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/pops/{modelo_id}/editar")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


def test_imprimir_pop_limpa_html_antigo_perigoso(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    db_conn_com_dados.execute("UPDATE pop_modelos SET conteudo=? WHERE id=?", (_HTML_ANTIGO_PERIGOSO, modelo_id))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/pops/{modelo_id}/imprimir")
    assert resp.status_code == 200
    assert "marcaXSS" not in resp.text
    assert "Texto" in resp.text


# ── Salvar / Salvar e sair (item 1.91) ───────────────────────────────────────

_RET_POP = {"ret_page": "3", "ret_q": "abc", "ret_categoria_id": "1", "ret_page_size": "20"}
_QS_RET_POP = "ret_page=3&ret_page_size=20&ret_q=abc&ret_categoria_id=1"
_LISTA_RET_POP = "/pops/?ok=1&page=3&page_size=20&q=abc&categoria_id=1&_anchor=pop-row-"


def _ultimo_pop_id(db_conn):
    return db_conn.execute("SELECT MAX(id) AS id FROM pop_modelos").fetchone()["id"]


def test_form_pop_botoes_salvar_e_salvar_e_sair(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    for url in ("/pops/novo", f"/pops/{modelo_id}/editar"):
        html = client_autenticado.get(url).text
        assert 'value="salvar_sair"' in html
        assert ">Salvar e sair<" in html
        assert 'value="salvar"' in html
        assert html.index('value="salvar_sair"') < html.index('value="salvar"')


def test_post_novo_pop_salvar_vai_para_edicao_do_criado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/pops/", data=_dados_modelo(acao="salvar", **_RET_POP), follow_redirects=False)

    modelo_id = _ultimo_pop_id(db_conn_com_dados)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/pops/{modelo_id}/editar?ok=1&{_QS_RET_POP}"


def test_post_editar_pop_salvar_fica_na_tela_com_mensagem(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)

    resp = client_autenticado.post(
        f"/pops/{modelo_id}", data=_dados_modelo(acao="salvar", **_RET_POP), follow_redirects=False
    )

    destino = f"/pops/{modelo_id}/editar?ok=1&{_QS_RET_POP}"
    assert resp.status_code == 303
    assert resp.headers["location"] == destino
    html = client_autenticado.get(destino).text
    assert "Modelo salvo com sucesso." in html
    assert f"pop-row-{modelo_id}" in html


def test_post_novo_e_editar_pop_salvar_e_sair_mantem_destino(client_autenticado, db_conn_com_dados):
    novo = client_autenticado.post("/pops/", data=_dados_modelo(acao="salvar_sair", **_RET_POP), follow_redirects=False)
    modelo_id = _ultimo_pop_id(db_conn_com_dados)
    assert novo.status_code == 303
    assert novo.headers["location"] == f"{_LISTA_RET_POP}{modelo_id}"

    editar = client_autenticado.post(
        f"/pops/{modelo_id}", data=_dados_modelo(acao="salvar_sair", **_RET_POP), follow_redirects=False
    )
    assert editar.status_code == 303
    assert editar.headers["location"] == f"{_LISTA_RET_POP}{modelo_id}"


def test_post_novo_e_editar_pop_erro_mantem_botoes(client_autenticado, db_conn_com_dados):
    novo = client_autenticado.post("/pops/", data=_dados_modelo(titulo="", **_RET_POP), follow_redirects=False)
    assert novo.status_code == 422
    assert 'value="salvar_sair"' in novo.text
    assert 'name="ret_page" value="3"' in novo.text

    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-001")
    segundo = _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-002")
    editar = client_autenticado.post(
        f"/pops/{segundo}", data=_dados_modelo(codigo_pop="POP-BIO-001", **_RET_POP), follow_redirects=False
    )
    assert editar.status_code == 409
    assert 'value="salvar_sair"' in editar.text
    assert 'name="ret_page" value="3"' in editar.text


def test_post_novo_pop_erro_mantem_titulo_de_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post("/pops/", data=_dados_modelo(titulo=""))

    assert resp.status_code == 422
    assert "Novo Modelo de POP" in resp.text
    assert "Editar Modelo de POP" not in resp.text


def test_lista_parcial_pops_atualiza_link_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get(
        "/pops/buscar", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )

    assert resp.status_code == 200
    assert 'id="link-novo-pop"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    esperado = 'href="/pops/novo?ret_page=1&ret_q=abc&ret_categoria_id=&ret_orgao_regulador=&ret_page_size=20"'
    assert esperado in resp.text


def test_index_pops_link_novo_uma_vez_sem_oob(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pops/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-novo-pop"') == 1
    assert 'hx-swap-oob="true"' not in resp.text


def test_lista_parcial_pops_colaborador_sem_link_novo(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colaborador-link@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))

    resp = client_autenticado.get("/pops/buscar", headers={"HX-Request": "true"})

    assert resp.status_code == 200
    assert "link-novo-pop" not in resp.text


def test_lista_parcial_categorias_pop_atualiza_link_novo(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get(
        "/pops/categorias/buscar", params={"q": "abc", "page_size": "20"}, headers={"HX-Request": "true"}
    )

    assert resp.status_code == 200
    assert 'id="link-novo-categoria"' in resp.text
    assert 'hx-swap-oob="true"' in resp.text
    assert 'href="/pops/categorias/novo?ret_page=1&ret_q=abc&ret_page_size=20"' in resp.text


def test_index_categorias_pop_link_novo_uma_vez_sem_oob(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.get("/pops/categorias/")

    assert resp.status_code == 200
    assert resp.text.count('id="link-novo-categoria"') == 1
    assert 'hx-swap-oob="true"' not in resp.text


# ── item 1.3 do painel Aprendizado Coevolutivo: a volta com erro devolve o que foi enviado ──


def _conferir_volta_do_pop(html: str, dados: dict):
    for campo in ("codigo_pop", "titulo", "versao"):
        assert re.search(rf'name="{campo}"\s+value="{dados[campo]}"', html), campo
    assert re.search(rf'<option value="{dados["categoria_id"]}"\s+selected', html)
    assert re.search(rf'<option value="{dados["orgao_regulador"]}"\s+selected', html)
    assert "Texto digitado" in html


@pytest.mark.parametrize("versao", ["2.3", ""])
def test_post_novo_pop_com_erro_devolve_o_enviado(client_autenticado, versao):
    dados = _dados_modelo(
        categoria_id=2,
        codigo_pop="POP-X-9",
        titulo="",
        orgao_regulador="COFEN",
        versao=versao,
        conteudo="<p>Texto digitado</p>",
    )

    resp = client_autenticado.post("/pops/", data=dados)

    assert resp.status_code == 422
    _conferir_volta_do_pop(resp.text, dados)


def test_post_editar_pop_com_erro_devolve_o_enviado(client_autenticado):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    _criar_modelo_via_http(client_autenticado, codigo_pop="POP-BIO-002", titulo="Outro")
    dados = _dados_modelo(
        categoria_id=2,
        codigo_pop="POP-BIO-002",
        titulo="",
        orgao_regulador="COFEN",
        versao="",
        conteudo="<p>Texto digitado</p>",
    )

    resp = client_autenticado.post(f"/pops/{modelo_id}", data=dados)

    assert resp.status_code in (409, 422)
    _conferir_volta_do_pop(resp.text, dados)


def test_post_nova_categoria_com_erro_devolve_o_enviado(client_autenticado):
    resp = client_autenticado.post("/pops/categorias/", data={"nome": "Biossegurança", "descricao": "Minha descrição"})

    assert resp.status_code == 409
    assert re.search(r'name="nome"\s+value="Biossegurança"', resp.text)
    assert "Minha descrição" in resp.text


def test_post_editar_categoria_com_erro_devolve_a_descricao_limpa(client_autenticado):
    categoria_id = _criar_categoria_via_http(client_autenticado, "Temp volta", "Descrição antiga")

    resp = client_autenticado.post(f"/pops/categorias/{categoria_id}", data={"nome": "Biossegurança", "descricao": ""})

    assert resp.status_code == 409
    assert re.search(r'name="nome"\s+value="Biossegurança"', resp.text)
    assert "Descrição antiga" not in resp.text


# Item 1.105 do painel Achados de Uso: o órgão gravado com outra caixa continua escolhido na edição.
def test_editar_modelo_pop_mantem_orgao_gravado_com_outra_caixa(client_autenticado, db_conn_com_dados):
    modelo_id = _criar_modelo_via_http(client_autenticado)
    db_conn_com_dados.execute("UPDATE pop_modelos SET orgao_regulador = 'anvisa' WHERE id = ?", (modelo_id,))
    db_conn_com_dados.commit()

    resp = client_autenticado.get(f"/pops/{modelo_id}/editar")

    assert resp.status_code == 200
    assert '<option value="anvisa" selected>' in resp.text


# Item 1.115 do painel Achados de Uso: a volta com erro da categoria nova continua com o título de nova.
def test_post_nova_categoria_com_erro_mantem_o_titulo_de_nova(client_autenticado):
    resp = client_autenticado.post("/pops/categorias/", data={"nome": "Biossegurança", "descricao": "Minha"})

    assert resp.status_code == 409
    assert "Nova Categoria" in resp.text
    assert "Editar Categoria" not in resp.text
    assert re.search(r'name="descricao"\s+value="Minha"', resp.text)
