from app.jinja_filters import make_templates


def _render(chamada):
    env = make_templates().env
    fonte = '{% import "partials/_macros/ui.html" as ui %}' + chamada
    return env.from_string(fonte).render()


def test_page_header_sem_subtitulo_mantem_o_h1_simples():
    html = _render('{{ ui.page_header("Agendamentos") }}')
    assert '<div class="page-header">' in html
    assert "<h1>Agendamentos</h1>" in html
    assert "page-header-subtitulo" not in html


def test_page_header_com_subtitulo_usa_a_variante_quebra():
    html = _render('{{ ui.page_header("Horários de Atendimento", subtitulo="Ana Lima") }}')
    assert '<div class="page-header page-header-quebra">' in html
    assert "<h1>Horários de Atendimento</h1>" in html
    assert '<p class="page-header-subtitulo">Ana Lima</p>' in html


def test_page_header_subtitulo_com_selo_nao_escapa_o_html_da_macro():
    html = _render('{{ ui.page_header("Ana Lima", subtitulo=ui.ativo_badge(true)) }}')
    assert '<p class="page-header-subtitulo"><span class="badge badge-success">Ativo</span></p>' in html


def test_page_header_subtitulo_escapa_texto_comum():
    html = _render('{{ ui.page_header("Ana", subtitulo="<b>x</b>") }}')
    assert "&lt;b&gt;x&lt;/b&gt;" in html


def test_page_header_com_muitas_acoes_usa_a_variante_quebra_sem_subtitulo():
    html = _render('{% call ui.page_header("Ana", quebra=true) %}x{% endcall %}')
    assert '<div class="page-header page-header-quebra">' in html
    assert "<h1>Ana</h1>" in html
