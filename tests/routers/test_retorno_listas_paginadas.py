import html
import re
from urllib.parse import parse_qs, urlsplit


def _href(texto: str, prefixo: str) -> str:
    achado = re.search(r'href="(' + re.escape(prefixo) + r'[^"]*)"', texto)
    assert achado, f"sem link para {prefixo}"
    return html.unescape(achado.group(1))


def _consulta(url: str) -> dict:
    return {chave: valores[0] for chave, valores in parse_qs(urlsplit(url).query).items()}


# ── Relatório de atendimentos ────────────────────────────────────────────────


def _agendamento_concluido(conn) -> int:
    cur = conn.execute(
        """
        INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo)
        VALUES (1, 1, '2026-10-15T09:00:00', '2026-10-15T09:30:00', 'concluido', 'atendimento')
        """
    )
    conn.commit()
    return cur.lastrowid


def test_relatorio_ver_leva_o_retorno(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento_concluido(db_conn_com_dados)

    resposta = client_autenticado.get(
        "/atendimento/relatorio/buscar?q=paciente&data_inicio=2026-10-01&data_fim=2026-10-31&page_size=10"
    )

    assert resposta.status_code == 200
    assert f'id="relatorio-row-{ag_id}"' in resposta.text
    assert _consulta(_href(resposta.text, f"/atendimento/{ag_id}?")) == {
        "ret_source": "relatorio",
        "ret_page": "1",
        "ret_page_size": "10",
        "ret_q": "paciente",
        "ret_data_inicio": "2026-10-01",
        "ret_data_fim": "2026-10-31",
    }


def test_detalhes_volta_ao_relatorio_com_os_filtros(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento_concluido(db_conn_com_dados)

    resposta = client_autenticado.get(
        f"/atendimento/{ag_id}?ret_source=relatorio&ret_page=2&ret_page_size=10&ret_q=ana"
        "&ret_data_inicio=2026-10-01&ret_data_fim=2026-10-31"
    )

    assert resposta.status_code == 200
    assert _consulta(_href(resposta.text, "/atendimento/relatorio?")) == {
        "page": "2",
        "page_size": "10",
        "q": "ana",
        "data_inicio": "2026-10-01",
        "data_fim": "2026-10-31",
        "_anchor": f"relatorio-row-{ag_id}",
    }


def test_detalhes_sem_retorno_continua_voltando_a_agenda(client_autenticado, db_conn_com_dados):
    ag_id = _agendamento_concluido(db_conn_com_dados)

    resposta = client_autenticado.get(f"/atendimento/{ag_id}")

    assert resposta.status_code == 200
    assert "/atendimento/relatorio?" not in resposta.text
    assert f"focus=ag-{ag_id}" in resposta.text


# ── Possíveis duplicidades e comparação ──────────────────────────────────────


def _par(conn) -> tuple[int, int]:
    ids = []
    for _ in range(2):
        cur = conn.execute(
            "INSERT INTO pessoas (nome_completo, email, telefone) VALUES (?, ?, ?)",
            ("ZILDA PARELHA", "par.retorno@teste.com", "+5511977775555"),
        )
        ids.append(cur.lastrowid)
    conn.commit()
    return ids[0], ids[1]


_LISTA_DUPLICIDADES = "/pessoas/duplicidades?page=2&page_size=10&q=zilda"


def test_duplicidades_comparar_leva_o_retorno_e_nomes_abrem_em_nova_aba(client_autenticado, db_conn_com_dados):
    a, b = _par(db_conn_com_dados)

    resposta = client_autenticado.get("/pessoas/duplicidades/lista?q=zilda&page_size=10")

    assert resposta.status_code == 200
    assert _consulta(_href(resposta.text, f"/pessoas/{a}/mesclar/{b}?")) == {
        "ret_page": "1",
        "ret_page_size": "10",
        "ret_q": "zilda",
    }
    assert f'href="/pessoas/{a}" target="_blank" rel="noopener"' in resposta.text
    assert f'href="/pessoas/{b}" target="_blank" rel="noopener"' in resposta.text


def test_comparar_vindo_da_lista_volta_a_lista(client_autenticado, db_conn_com_dados):
    a, b = _par(db_conn_com_dados)

    resposta = client_autenticado.get(f"/pessoas/{a}/mesclar/{b}?ret_page=2&ret_q=zilda&ret_page_size=10")

    assert resposta.status_code == 200
    assert resposta.text.count(f'href="{html.escape(_LISTA_DUPLICIDADES)}"') == 2
    assert _consulta(_href(resposta.text, f"/pessoas/{b}/mesclar/{a}?")) == {
        "ret_page": "2",
        "ret_q": "zilda",
        "ret_page_size": "10",
    }
    assert 'name="ret_page" value="2"' in resposta.text


def test_comparar_sem_retorno_continua_como_antes(client_autenticado, db_conn_com_dados):
    a, b = _par(db_conn_com_dados)

    resposta = client_autenticado.get(f"/pessoas/{a}/mesclar/{b}")

    assert resposta.status_code == 200
    assert f'href="/pessoas/{a}/mesclar" class="btn btn-ghost">← Voltar' in resposta.text
    assert f'href="/pessoas/{b}/mesclar/{a}"' in resposta.text
    assert f'href="/pessoas/{a}" class="btn btn-ghost">Cancelar' in resposta.text
    assert "/pessoas/duplicidades?" not in resposta.text


def test_mesclar_sem_confirmacao_mantem_o_retorno(client_autenticado, db_conn_com_dados):
    a, b = _par(db_conn_com_dados)

    resposta = client_autenticado.post(
        f"/pessoas/{a}/mesclar/{b}", data={"ret_page": "2", "ret_q": "zilda", "ret_page_size": "10"}
    )

    assert resposta.status_code == 422
    assert resposta.text.count(f'href="{html.escape(_LISTA_DUPLICIDADES)}"') == 2


# ── Mensagens recebidas: Responder e Cadastrar paciente ──────────────────────


_RETORNO_RECEBIDAS = {
    "ret_source": "recebidas",
    "ret_page": "3",
    "ret_page_size": "10",
    "ret_data_inicio": "2026-11-01",
    "ret_data_fim": "2026-11-30",
}
_LISTA_RECEBIDAS = "/mensageria/mensagens-recebidas/?page=3&page_size=10&data_inicio=2026-11-01&data_fim=2026-11-30"


def _recebida(conn) -> int:
    cur = conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
        "VALUES ('wamid-retorno-1', '5511988887777', 'text', 'Oi', '{}', '0', 0)"
    )
    conn.commit()
    return cur.lastrowid


def _template_livre_e_optin(conn) -> None:
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} - {{3}} - {{4}}"}]', 'mensagem_livre')
        """
    )
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, '+5511999999999', 1, 'manual')"
    )
    conn.commit()


def test_recebidas_links_levam_o_retorno(client_autenticado, db_conn_com_dados):
    rid = _recebida(db_conn_com_dados)

    resposta = client_autenticado.get("/mensageria/mensagens-recebidas/buscar?data_inicio=2020-01-01&page_size=10")

    assert resposta.status_code == 200
    esperado = {
        "mensagem_recebida_id": str(rid),
        "ret_source": "recebidas",
        "ret_page": "1",
        "ret_page_size": "10",
        "ret_data_inicio": "2020-01-01",
    }
    assert _consulta(_href(resposta.text, "/pacientes/novo?")) == esperado
    assert _consulta(_href(resposta.text, "/mensageria/fila/nova?")) == esperado


def test_responder_volta_as_recebidas(client_autenticado, db_conn_com_dados):
    rid = _recebida(db_conn_com_dados)

    resposta = client_autenticado.get(
        "/mensageria/fila/nova", params={"mensagem_recebida_id": rid, **_RETORNO_RECEBIDAS}
    )

    assert resposta.status_code == 200
    assert resposta.text.count(f'href="{html.escape(_LISTA_RECEBIDAS)}"') == 2
    assert 'name="ret_source" value="recebidas"' in resposta.text


def test_responder_depois_de_enviar_volta_as_recebidas(client_autenticado, db_conn_com_dados):
    _template_livre_e_optin(db_conn_com_dados)

    resposta = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": "2", **_RETORNO_RECEBIDAS},
        follow_redirects=False,
    )

    assert resposta.status_code == 303
    assert resposta.headers["location"] == _LISTA_RECEBIDAS


def test_responder_com_erro_mantem_o_retorno(client_autenticado, db_conn_com_dados):
    resposta = client_autenticado.post(
        "/mensageria/fila/nova",
        data={"numero_destino": "invalido", "corpo": "Oi", **_RETORNO_RECEBIDAS},
        follow_redirects=False,
    )

    assert resposta.status_code == 422
    assert resposta.text.count(f'href="{html.escape(_LISTA_RECEBIDAS)}"') == 2
    assert 'name="ret_source" value="recebidas"' in resposta.text


def test_cadastrar_paciente_volta_as_recebidas(client_autenticado, db_conn_com_dados):
    rid = _recebida(db_conn_com_dados)

    resposta = client_autenticado.get("/pacientes/novo", params={"mensagem_recebida_id": rid, **_RETORNO_RECEBIDAS})

    assert resposta.status_code == 200
    assert resposta.text.count(f'href="{html.escape(_LISTA_RECEBIDAS)}"') == 2


def test_cadastrar_paciente_com_erro_mantem_o_retorno(client_autenticado, db_conn_com_dados):
    resposta = client_autenticado.post("/pacientes/novo", data={"nome_completo": "", **_RETORNO_RECEBIDAS})

    assert resposta.status_code == 422
    assert resposta.text.count(f'href="{html.escape(_LISTA_RECEBIDAS)}"') == 2


def test_responder_sem_retorno_continua_voltando_a_fila(client_autenticado, db_conn_com_dados):
    rid = _recebida(db_conn_com_dados)

    resposta = client_autenticado.get(f"/mensageria/fila/nova?mensagem_recebida_id={rid}")

    assert resposta.status_code == 200
    assert 'href="/mensageria/fila" class="btn btn-ghost">Cancelar' in resposta.text
