from app.jinja_filters import _sanitize_html, fmt_status, make_templates


def test_fmt_status_doc_rascunho():
    assert fmt_status("rascunho", "doc") == "Rascunho"


def test_fmt_status_doc_finalizado():
    assert fmt_status("finalizado", "doc") == "Finalizado"


def test_fmt_status_doc_assinado():
    assert fmt_status("assinado", "doc") == "Assinado"


def test_fmt_status_doc_cancelado():
    assert fmt_status("cancelado", "doc") == "Cancelado"


def test_fmt_status_agendamento_em_espera():
    assert fmt_status("em_espera", "agendamento") == "Em espera"


def test_fmt_status_agendamento_concluido():
    assert fmt_status("concluido", "agendamento") == "Concluído"


def test_fmt_status_agendamento_faltou():
    assert fmt_status("faltou", "agendamento") == "Falta"


def test_fmt_status_mensageria_enviado():
    assert fmt_status("enviado", "mensageria") == "Enviado"


def test_fmt_status_mensageria_falhou():
    assert fmt_status("falhou", "mensageria") == "Falhou"


def test_fmt_status_unknown_value_returns_raw():
    assert fmt_status("inexistente", "doc") == "inexistente"


def test_fmt_status_unknown_domain_returns_raw():
    assert fmt_status("rascunho", "dominio_invalido") == "rascunho"


def test_fmt_status_empty_value_returns_empty():
    assert fmt_status("", "doc") == ""


def test_fmt_status_no_domain_returns_raw():
    assert fmt_status("rascunho") == "rascunho"


def test_sanitize_html_preserva_img_com_src_de_upload_do_editor():
    html = '<p><img src="/api/editor/imagens/prontuarios/' + "a" * 32 + '.webp" alt="foto"></p>'
    assert html in _sanitize_html(html)


def test_sanitize_html_preserva_img_com_src_static_legado():
    html = '<p><img src="/static/uploads/antiga.png"></p>'
    resultado = _sanitize_html(html)
    assert 'src="/static/uploads/antiga.png"' in resultado


def test_sanitize_html_remove_src_externo():
    resultado = _sanitize_html('<img src="https://evil.example/x.png">')
    assert "src=" not in resultado
    assert "<img" in resultado


def test_sanitize_html_remove_src_data_uri():
    resultado = _sanitize_html('<img src="data:image/png;base64,AAAA">')
    assert "src=" not in resultado


def test_sanitize_html_remove_src_javascript():
    resultado = _sanitize_html('<img src="javascript:alert(1)">')
    assert "src=" not in resultado


def test_sanitize_html_remove_onerror_de_img():
    resultado = _sanitize_html('<img src="/static/x.png" onerror="alert(1)">')
    assert "onerror" not in resultado


def test_sanitize_html_conteudo_sem_imagem_permanece_inalterado():
    html = "<p><strong>texto</strong> normal</p>"
    assert _sanitize_html(html) == html


def test_sanitize_html_valor_vazio_retorna_vazio():
    assert _sanitize_html("") == ""


def test_filtro_utc_local_registrado_e_encadeavel_com_fmt_dt():
    env = make_templates().env
    assert "utc_local" in env.filters
    assert env.from_string("{{ v | utc_local | fmt_dt }}").render(v="2026-10-29 14:22:54") == "29/10/2026 11:22"
