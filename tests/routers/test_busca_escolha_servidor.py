import json
import re

import pytest

MSG = "O texto do campo não confere com o cadastro escolhido. Escolha a pessoa de novo."
NUMERO = "+5511999999999"
TEXTOS_DE_OUTRA = pytest.mark.parametrize("texto", ["Outra Pessoa", ""])
TEXTOS_ACEITOS = pytest.mark.parametrize("extra", [{"q": "Paciente Teste — 111.111.111-11"}, {}])


def _total(db, tabela: str) -> int:
    return db.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


def _valor_do_input(html: str, id_campo: str) -> str:
    tag = re.search(rf'<input[^>]*\bid="{id_campo}"[^>]*>', html).group(0)
    achado = re.search(r'\bvalue="([^"]*)"', tag)
    return achado.group(1) if achado else ""


def _liberar_mensagem(db) -> None:
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-livre', 'tpl_mensagem_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} - {{3}} - {{4}}"}]', 'mensagem_livre')
        """
    )
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (2, ?, 1, 'manual')", (NUMERO,)
    )
    db.commit()


def _dados_mensagem(**extra) -> dict:
    return {"numero_destino": NUMERO, "corpo": "Oi", "pessoa_id": "2", **extra}


def _dados_documento(**extra) -> dict:
    return {"titulo": "Declaração", "conteudo": "<p>x</p>", "pessoa_id": "2", **extra}


# ── responsável do paciente ──────────────────────────────────────────────────


def _outra_pessoa(db, nome: str = "Terceira Pessoa") -> int:
    cur = db.execute("INSERT INTO pessoas (nome_completo, data_nascimento) VALUES (?, '1980-01-01')", (nome,))
    db.commit()
    return cur.lastrowid


def _vincular(client, pessoa_id: int, **extra):
    return client.post("/pacientes/1/responsaveis", data={"pessoa_id": str(pessoa_id), "grau": "pai", **extra})


@TEXTOS_DE_OUTRA
def test_responsavel_com_texto_de_outra_pessoa_e_recusado(client_autenticado, db_conn_com_dados, texto):
    resp = _vincular(client_autenticado, _outra_pessoa(db_conn_com_dados), q=texto)

    assert resp.status_code == 422
    assert MSG in resp.text
    assert _total(db_conn_com_dados, "paciente_responsaveis") == 0
    assert _valor_do_input(resp.text, "resp-pessoa-id") == ""


@pytest.mark.parametrize("extra", [{"q": "Terceira Pessoa"}, {}])
def test_responsavel_com_texto_que_confere_ou_sem_texto_grava(client_autenticado, db_conn_com_dados, extra):
    resp = _vincular(client_autenticado, _outra_pessoa(db_conn_com_dados), **extra)

    assert resp.status_code == 200
    assert _total(db_conn_com_dados, "paciente_responsaveis") == 1


# ── documento novo ───────────────────────────────────────────────────────────


@TEXTOS_DE_OUTRA
def test_documento_novo_com_texto_de_outra_pessoa_e_recusado(client_autenticado, db_conn_com_dados, texto):
    resp = client_autenticado.post("/documentos/novo", data=_dados_documento(q=texto), follow_redirects=False)

    assert resp.status_code == 422
    assert "text/html" in resp.headers["content-type"]
    assert MSG in resp.text
    assert 'action="/documentos/novo"' in resp.text
    assert _valor_do_input(resp.text, "titulo") == "Declaração"
    assert _valor_do_input(resp.text, "pessoa-doc-id") == ""
    assert _valor_do_input(resp.text, "pessoa-busca") == texto
    assert _total(db_conn_com_dados, "documentos") == 0


def _recusar_documento_sem_conteudo(client, profissional: str):
    dados = _dados_documento(conteudo="", q="Paciente Teste", usuario_id_responsavel=profissional)
    resp = client.post("/documentos/novo", data=dados, follow_redirects=False)
    assert resp.status_code == 422
    assert "text/html" in resp.headers["content-type"]
    return resp


def test_documento_novo_recusado_mantem_pessoa_e_profissional(client_autenticado):
    resp = _recusar_documento_sem_conteudo(client_autenticado, "1")

    assert _valor_do_input(resp.text, "pessoa-doc-id") == "2"
    assert _valor_do_input(resp.text, "pessoa-busca") == "Paciente Teste"
    assert _valor_do_input(resp.text, "usuario_id_responsavel") == "1"
    assert _valor_do_input(resp.text, "titulo") == "Declaração"


def test_documento_novo_recusado_descarta_profissional_fora_da_lista(client_autenticado):
    resp = _recusar_documento_sem_conteudo(client_autenticado, "999999")

    assert _valor_do_input(resp.text, "usuario_id_responsavel") == ""
    assert _valor_do_input(resp.text, "profissional-busca") == ""


@TEXTOS_ACEITOS
def test_documento_novo_com_texto_que_confere_ou_sem_texto_grava(client_autenticado, db_conn_com_dados, extra):
    resp = client_autenticado.post("/documentos/novo", data=_dados_documento(**extra), follow_redirects=False)

    assert resp.status_code == 303
    assert _total(db_conn_com_dados, "documentos") == 1


def test_documento_novo_com_pessoa_mesclada_e_recusado(client_autenticado, db_conn_com_dados):
    fica = db_conn_com_dados.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        "/documentos/novo", data=_dados_documento(q="Paciente Teste"), follow_redirects=False
    )

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _valor_do_input(resp.text, "pessoa-doc-id") == ""
    assert _valor_do_input(resp.text, "pessoa-busca") == "Paciente Teste"
    assert _total(db_conn_com_dados, "documentos") == 0


# ── documento editado ────────────────────────────────────────────────────────


def _criar_documento(client, db) -> int:
    resp = client.post("/documentos/novo", data=_dados_documento(), follow_redirects=False)
    assert resp.status_code == 303
    return db.execute("SELECT id FROM documentos").fetchone()["id"]


def _pessoa_do_documento(db, documento_id: int) -> int:
    return db.execute("SELECT pessoa_id FROM documentos WHERE id = ?", (documento_id,)).fetchone()["pessoa_id"]


@TEXTOS_DE_OUTRA
def test_documento_editado_com_texto_de_outra_pessoa_e_recusado(client_autenticado, db_conn_com_dados, texto):
    documento_id = _criar_documento(client_autenticado, db_conn_com_dados)
    outra_id = _outra_pessoa(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/{documento_id}/editar",
        data=_dados_documento(pessoa_id=str(outra_id), q=texto),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert MSG in resp.text
    assert _pessoa_do_documento(db_conn_com_dados, documento_id) == 2
    assert _valor_do_input(resp.text, "pessoa-doc-id") == ""
    assert _valor_do_input(resp.text, "pessoa-busca") == texto


@pytest.mark.parametrize("extra", [{"q": "Terceira Pessoa"}, {}])
def test_documento_editado_com_texto_que_confere_ou_sem_texto_grava(client_autenticado, db_conn_com_dados, extra):
    documento_id = _criar_documento(client_autenticado, db_conn_com_dados)
    outra_id = _outra_pessoa(db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/{documento_id}/editar",
        data=_dados_documento(pessoa_id=str(outra_id), **extra),
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert _pessoa_do_documento(db_conn_com_dados, documento_id) == outra_id


# ── mensagem (fila e chat) ───────────────────────────────────────────────────


@TEXTOS_DE_OUTRA
def test_mensagem_da_fila_com_texto_de_outra_pessoa_e_recusada(client_autenticado, db_conn_com_dados, texto):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/fila/nova", data=_dados_mensagem(q=texto), follow_redirects=False)

    assert resp.status_code == 422
    assert MSG in resp.text
    assert _total(db_conn_com_dados, "mensagem_fila") == 0
    assert _valor_do_input(resp.text, "pessoa-id") == ""
    assert _valor_do_input(resp.text, "numero_destino") == ""


@TEXTOS_ACEITOS
def test_mensagem_da_fila_com_texto_que_confere_ou_sem_texto_grava(client_autenticado, db_conn_com_dados, extra):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/fila/nova", data=_dados_mensagem(**extra), follow_redirects=False)

    assert resp.status_code == 303
    assert _total(db_conn_com_dados, "mensagem_fila") == 1


def _campos_pessoa_id(html: str) -> list[str]:
    return re.findall(r'<input[^>]*\bname="pessoa_id"[^>]*>', html)


def _enviar_com_numero_invalido(client, **extra):
    return client.post(
        "/mensageria/fila/nova",
        data=_dados_mensagem(numero_destino="invalido", **extra),
        follow_redirects=False,
    )


def test_mensagem_da_fila_com_erro_volta_com_um_so_campo_pessoa_id(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)

    resp = _enviar_com_numero_invalido(client_autenticado)

    assert resp.status_code == 422
    assert len(_campos_pessoa_id(resp.text)) == 1


def test_mensagem_da_fila_com_erro_volta_com_a_pessoa_escolhida(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)

    resp = _enviar_com_numero_invalido(client_autenticado)

    assert resp.status_code == 422
    dados = re.search(r'id="dados-mensageria-fila-prefill">(.*?)</script>', resp.text).group(1)
    assert json.loads(dados)["pessoa_id"] == "2"


def test_mensagem_da_fila_reenvio_com_homonima_grava_a_pessoa_escolhida(client_autenticado, db_conn_com_dados):
    db = db_conn_com_dados
    _liberar_mensagem(db)
    numero_homonima = "+5511988880000"
    homonima_id = _outra_pessoa(db, "Paciente Teste")
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = ?", (numero_homonima, homonima_id))
    db.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 1, 'manual')",
        (homonima_id, numero_homonima),
    )
    db.commit()

    com_erro = _enviar_com_numero_invalido(client_autenticado)
    assert com_erro.status_code == 422
    # Reenvio como o navegador faria: o JavaScript só troca o valor de #pessoa-id.
    pessoa_ids = [
        str(homonima_id) if 'id="pessoa-id"' in tag else re.search(r'\bvalue="([^"]*)"', tag).group(1)
        for tag in _campos_pessoa_id(com_erro.text)
    ]
    resp = client_autenticado.post(
        "/mensageria/fila/nova",
        data=_dados_mensagem(pessoa_id=pessoa_ids, q="Paciente Teste", numero_destino=numero_homonima),
        follow_redirects=False,
    )

    assert resp.status_code == 303
    gravada = db.execute("SELECT pessoa_id, numero_destino FROM mensagem_fila ORDER BY id DESC LIMIT 1").fetchone()
    assert (gravada["pessoa_id"], gravada["numero_destino"]) == (homonima_id, numero_homonima)


def test_mensagem_da_fila_com_erro_volta_com_nome_com_apostrofo(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)
    pessoa_id = _outra_pessoa(db_conn_com_dados, "Maria D'Avila")

    resp = _enviar_com_numero_invalido(client_autenticado, pessoa_id=str(pessoa_id))

    assert resp.status_code == 422
    literal = re.search(r'id="dados-mensageria-fila-prefill">(.*?)</script>', resp.text).group(1)
    assert json.loads(literal)["pessoa_nome"] == "Maria D'Avila"


def test_mensagem_da_fila_recusada_pela_busca_volta_sem_pessoa(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post(
        "/mensageria/fila/nova", data=_dados_mensagem(q="Outra Pessoa"), follow_redirects=False
    )

    assert resp.status_code == 422
    assert len(_campos_pessoa_id(resp.text)) == 1
    assert _valor_do_input(resp.text, "pessoa-id") == ""
    assert 'var pessoaId = "2";' not in resp.text


@TEXTOS_DE_OUTRA
def test_mensagem_do_chat_com_texto_de_outra_pessoa_e_recusada(client_autenticado, db_conn_com_dados, texto):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/chat/nova-mensagem", data=_dados_mensagem(q=texto))

    assert resp.headers.get("HX-Retarget") == "#modal-nova-mensagem-corpo"
    assert MSG in resp.text
    assert _total(db_conn_com_dados, "mensagem_fila") == 0
    assert _valor_do_input(resp.text, "pessoa-id") == ""
    assert _valor_do_input(resp.text, "numero_destino") == ""


@TEXTOS_ACEITOS
def test_mensagem_do_chat_com_texto_que_confere_ou_sem_texto_grava(client_autenticado, db_conn_com_dados, extra):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/chat/nova-mensagem", data=_dados_mensagem(**extra))

    assert resp.headers.get("HX-Retarget") == "#chat-painel"
    assert _total(db_conn_com_dados, "mensagem_fila") == 1


# ── cadastro que saiu da mesclagem (item 1.4 do painel Aprendizado Coevolutivo) ─


def _mesclar_pessoa_2(db) -> None:
    fica = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2", (fica,))
    db.commit()


def test_responsavel_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    saiu = _outra_pessoa(db_conn_com_dados)
    fica = _outra_pessoa(db_conn_com_dados, "Quarta Pessoa")
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, saiu))
    db_conn_com_dados.commit()

    resp = _vincular(client_autenticado, saiu, q="Terceira Pessoa")

    assert "foi mesclado com outro" in resp.text
    assert _total(db_conn_com_dados, "paciente_responsaveis") == 0


def test_editar_documento_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    documento_id = _criar_documento(client_autenticado, db_conn_com_dados)
    saiu = _outra_pessoa(db_conn_com_dados)
    fica = _outra_pessoa(db_conn_com_dados, "Quarta Pessoa")
    db_conn_com_dados.execute("UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?", (fica, saiu))
    db_conn_com_dados.commit()

    resp = client_autenticado.post(
        f"/documentos/{documento_id}/editar",
        data=_dados_documento(pessoa_id=str(saiu), q="Terceira Pessoa"),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _pessoa_do_documento(db_conn_com_dados, documento_id) == 2


def test_fila_nova_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)
    _mesclar_pessoa_2(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/fila/nova", data=_dados_mensagem(), follow_redirects=False)

    assert resp.status_code == 422
    assert "foi mesclado com outro" in resp.text
    assert _total(db_conn_com_dados, "mensagem_fila") == 0


def test_chat_nova_mensagem_recusa_pessoa_mesclada(client_autenticado, db_conn_com_dados):
    _liberar_mensagem(db_conn_com_dados)
    _mesclar_pessoa_2(db_conn_com_dados)

    resp = client_autenticado.post("/mensageria/chat/nova-mensagem", data=_dados_mensagem())

    assert "foi mesclado com outro" in resp.text
    assert _total(db_conn_com_dados, "mensagem_fila") == 0


# ── item 1.3 do painel Aprendizado Coevolutivo: texto digitado na busca sem escolher ninguém ──


def test_documento_novo_sem_pessoa_escolhida_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados):
    resp = client_autenticado.post(
        "/documentos/novo", data=_dados_documento(pessoa_id="", q="Pacien"), follow_redirects=False
    )

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "pessoa-busca") == "Pacien"
    assert _valor_do_input(resp.text, "pessoa-doc-id") == ""


def test_documento_editado_sem_pessoa_escolhida_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados):
    documento_id = _criar_documento(client_autenticado, db_conn_com_dados)

    resp = client_autenticado.post(
        f"/documentos/{documento_id}/editar",
        data=_dados_documento(pessoa_id="", q="Terc"),
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert _valor_do_input(resp.text, "pessoa-busca") == "Terc"
    assert _valor_do_input(resp.text, "pessoa-doc-id") == ""


# Escolha descartada na mensagem (fila e chat): o texto digitado volta, com o id e o número vazios.
@pytest.mark.parametrize("url", ["/mensageria/fila/nova", "/mensageria/chat/nova-mensagem"])
def test_mensagem_recusada_pela_busca_devolve_o_texto_digitado(client_autenticado, db_conn_com_dados, url):
    _liberar_mensagem(db_conn_com_dados)

    resp = client_autenticado.post(url, data=_dados_mensagem(q="Outra Pessoa"), follow_redirects=False)

    assert MSG in resp.text
    assert _valor_do_input(resp.text, "pessoa-busca") == "Outra Pessoa"
    assert _valor_do_input(resp.text, "pessoa-id") == ""
    assert _valor_do_input(resp.text, "numero_destino") == ""
