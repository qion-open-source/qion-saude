from urllib.parse import unquote

from tests.routers.test_prontuarios import _criar_agendamento, _criar_agendamento_de, _criar_prontuario_de

_NAVEGACAO = {"sec-fetch-mode": "navigate", "accept": "text/html"}
_HTMX = {"hx-request": "true"}
_FETCH = {"sec-fetch-mode": "cors", "accept": "*/*"}


def test_editar_ficha_de_outro_profissional_mostra_acesso_negado_na_pagina(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    dono_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "dono-erro@teste.com")
    pr_id, _ = _criar_prontuario_de(db_conn_com_dados, dono_id)
    resp = client_autenticado.get(f"/prontuarios/{pr_id}/editar", headers=_NAVEGACAO)
    assert resp.status_code == 403
    assert "<!DOCTYPE html>" in resp.text
    assert "Acesso negado" in resp.text


def test_ficha_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/prontuarios/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Prontuário não encontrado" in resp.text


def test_agendamento_inexistente_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/atendimento/999999", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Agendamento não encontrado" in resp.text


def test_remover_servico_por_fetch_devolve_o_motivo_em_json(client_autenticado):
    resp = client_autenticado.post("/atendimento/999999/servicos/1/remover", headers=_FETCH)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json() == {"erro": "Não encontrado"}


def test_optin_conceder_por_htmx_manda_o_motivo_no_toast(client_autenticado):
    resp = client_autenticado.post("/atendimento/999999/optin-conceder", headers=_HTMX)
    assert resp.status_code == 404
    assert unquote(resp.headers.get("x-toast-error", "")) == "Agendamento não encontrado."


def test_evento_inexistente_do_calendario_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.get("/calendario/999999/editar", headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Evento não encontrado" in resp.text


def test_lista_de_fichas_finaliza_pelo_script_que_mostra_o_motivo(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    outro_id = criar_usuario_com_papel(db_conn_com_dados, "profissional", "outro-erro@teste.com")
    ag_id = _criar_agendamento_de(db_conn_com_dados, outro_id)
    resp = client_autenticado.get(f"/prontuarios/agendamento/{ag_id}", follow_redirects=False)
    assert resp.status_code == 200
    from pathlib import Path

    assert "/static/js/pages/finalizar-atendimento.js" in resp.text
    assert "/static/js/pages/prontuarios-lista-agendamento.js" in resp.text
    js = (
        Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "pages" / "prontuarios-lista-agendamento.js"
    ).read_text(encoding="utf-8")
    assert "finalizarAtendimento(_agId)" in js
    assert "|| resp.url" not in resp.text
    assert "|| resp.url" not in js


def _ficha_assinada(client, db) -> str:
    ag_id = _criar_agendamento(db)
    r = client.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Conteúdo"}, follow_redirects=False)
    pr_id = r.headers["location"].split("/")[-2]
    client.post(f"/prontuarios/{pr_id}/assinar", follow_redirects=False)
    return pr_id


def test_assinar_ficha_ja_assinada_pelo_formulario_mostra_pagina_do_sistema(client_autenticado, db_conn_com_dados):
    pr_id = _ficha_assinada(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/assinar", headers=_NAVEGACAO)
    assert resp.status_code == 409
    assert "<!DOCTYPE html>" in resp.text
    assert "Prontuário já está assinado" in resp.text


def test_salvar_ficha_ja_assinada_pelo_formulario_mostra_pagina_do_sistema(client_autenticado, db_conn_com_dados):
    pr_id = _ficha_assinada(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/editar", data={"conteudo": "Outro"}, headers=_NAVEGACAO)
    assert resp.status_code == 409
    assert "<!DOCTYPE html>" in resp.text
    assert "Prontuário já está assinado" in resp.text


def test_nova_ficha_de_agendamento_inexistente_pelo_formulario_mostra_pagina_do_sistema(client_autenticado):
    resp = client_autenticado.post("/prontuarios/novo/999999", data={"conteudo": "Texto"}, headers=_NAVEGACAO)
    assert resp.status_code == 404
    assert "<!DOCTYPE html>" in resp.text
    assert "Agendamento não encontrado" in resp.text


def test_salvar_e_assinar_por_fetch_devolve_o_motivo_em_json(client_autenticado, db_conn_com_dados):
    pr_id = _ficha_assinada(client_autenticado, db_conn_com_dados)
    resp = client_autenticado.post(
        f"/prontuarios/{pr_id}/editar", data={"conteudo": "Outro", "acao": "assinar"}, headers=_FETCH
    )
    assert resp.status_code == 409
    assert resp.json() == {"erro": "Prontuário já está assinado"}


# ── item 1.114: o "Salvar" da ficha vai pelo fetch e o erro fica na tela com o texto ─


def test_editor_da_ficha_salva_pelo_fetch_para_nao_perder_o_texto(client_autenticado, db_conn_com_dados):
    ag_id = _criar_agendamento(db_conn_com_dados)
    resp = client_autenticado.get(f"/prontuarios/novo/{ag_id}")
    assert resp.status_code == 200
    from pathlib import Path

    assert "/static/js/pages/prontuarios-editor.js" in resp.text
    js = (Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "pages" / "prontuarios-editor.js").read_text(
        encoding="utf-8"
    )
    assert "value !== 'assinar') return;" not in js
    assert "const acao = document.getElementById('campo-acao').value;" in js


def test_salvar_ficha_com_atendimento_encerrado_por_fetch_devolve_o_motivo_em_json(
    client_autenticado, db_conn_com_dados
):
    ag_id = _criar_agendamento(db_conn_com_dados)
    r = client_autenticado.post(f"/prontuarios/novo/{ag_id}", data={"conteudo": "Texto"}, follow_redirects=False)
    pr_id = r.headers["location"].split("/")[-2]
    db_conn_com_dados.execute("UPDATE agendamentos SET status = 'concluido' WHERE id = ?", (ag_id,))
    db_conn_com_dados.commit()
    resp = client_autenticado.post(f"/prontuarios/{pr_id}/editar", data={"conteudo": "Texto novo"}, headers=_FETCH)
    assert resp.status_code == 409
    assert resp.json() == {"erro": "O atendimento desta ficha já foi encerrado."}
