import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _linhas_violadas(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "t.html"
    p.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h25()
    return [lineno for _, lineno, _ in chc.violations["H25-texto-extra-no-h1"]]


def test_h1_so_com_titulo_e_ok(tmp_path, monkeypatch):
    conteudo = '<div class="page-header">\n    <h1>Agendamentos</h1>\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []


def test_variante_quebra_com_selo_no_subtitulo_e_ok(tmp_path, monkeypatch):
    conteudo = (
        '<div class="page-header page-header-quebra">\n'
        '    <div class="page-header-titulo">\n'
        "        <h1>{{ agendamento.paciente_nome }}</h1>\n"
        '        <p class="page-header-subtitulo"><span class="status-badge">Agendado</span></p>\n'
        "    </div>\n"
        "</div>"
    )
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []


def test_jinja_sem_tag_dentro_do_h1_e_ok(tmp_path, monkeypatch):
    conteudo = '<div class="page-header">\n<h1>{% if a %}{{ a.nome }}{% else %}Compromisso{% endif %}</h1>\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []


def test_span_dentro_do_h1_e_violacao(tmp_path, monkeypatch):
    conteudo = '<div class="page-header">\n<h1>\nDocumentos\n<span>{{ p.nome }}</span>\n</h1>\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [2]


def test_travessao_dentro_do_h1_e_violacao(tmp_path, monkeypatch):
    conteudo = '<div class="page-header">\n<h1>Documentos — {{ p.nome }}</h1>\n</div>'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [2]


def test_travessao_no_titulo_da_macro_e_violacao(tmp_path, monkeypatch):
    conteudo = '{{ ui.page_header("Horários de Atendimento — " + u.nome_completo) }}'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [1]


def test_macro_dentro_do_titulo_da_macro_e_violacao(tmp_path, monkeypatch):
    conteudo = '{% call ui.page_header(u.nome ~ " " ~ ui.ativo_badge(u.ativo)) %}\n{% endcall %}'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == [1]


def test_subtitulo_da_macro_e_ok(tmp_path, monkeypatch):
    conteudo = '{% call ui.page_header("Dados (x)", subtitulo=ui.ativo_badge(u.ativo)) %}\n{% endcall %}'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []


def test_noqa_suprime(tmp_path, monkeypatch):
    conteudo = '{{ ui.page_header("A — " ~ b) }}{# noqa: H25 #}'
    assert _linhas_violadas(tmp_path, monkeypatch, conteudo) == []
