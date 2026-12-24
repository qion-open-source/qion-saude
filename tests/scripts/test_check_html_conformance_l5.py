import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_e_templates_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(chc, "ROOT", tmp_path)
    monkeypatch.setattr(chc, "TEMPLATES", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["L5-link-sem-ret-context"]


def test_link_irmao_sem_ret_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/pacientes/lista.html",
        '<a href="/pacientes/{{ p.id }}?ret_page={{ paginacao.pagina }}">Ver</a>\n'
        '<a href="/pacientes/{{ p.id }}/duplicar">Duplicar</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert len(_violacoes()) == 1


def test_linha_html_sem_nenhum_link_com_ret_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/identity/usuarios/linha.html",
        '<a href="/identity/usuarios/{{ u.id }}">Ver</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert len(_violacoes()) == 1


def test_lista_html_sem_nenhum_link_com_ret_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/operadoras/lista.html",
        '<a href="/operadoras/{{ o.id }}">Ver</a>\n<a href="/operadoras/{{ o.id }}/editar">Editar</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert len(_violacoes()) == 2


def test_partial_de_outro_nome_sem_nenhum_link_com_ret_fica_fora_de_escopo(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/pessoas/aviso_duplicidade.html",
        '<a href="/pessoas/{{ c.id }}">Ver</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []


def test_todos_os_links_com_ret_e_conforme(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/pessoas_juridicas/linha.html",
        '<a href="/pessoas-juridicas/{{ pj.id }}?ret_page={{ paginacao.pagina }}">Ver</a>\n'
        '<a href="/pessoas-juridicas/{{ pj.id }}/editar?ret_page={{ paginacao.pagina }}">Editar</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []


def test_noqa_l5_suprime(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/pacientes/lista.html",
        '<a href="/pacientes/{{ p.id }}?ret_page={{ paginacao.pagina }}">Ver</a>\n'
        '<a href="/pacientes/{{ p.id }}/duplicar">Duplicar</a>  {# noqa: L5 #}\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []


def test_noqa_l5_suprime_em_linha_html_sem_ret(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/servicos/linha.html",
        '<a href="/servicos/{{ s.id }}/baixar">Baixar</a>  {# noqa: L5 #}\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []


def test_link_em_nova_aba_fica_fora(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/documentos/lista.html",
        '<a href="/documentos/{{ d.id }}" target="_blank" rel="noopener">Ver</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []


def test_partial_com_paginacao_sem_ret_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/atendimento/relatorio_lista.html",
        '<a href="/atendimento/{{ ag.id }}">Ver</a>\n{% include "partials/paginacao.html" %}\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert len(_violacoes()) == 1


def test_link_com_interrogacao_antes_das_chaves_entra_na_regra(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/mensageria/lista.html",
        '<a href="/pacientes/novo?mensagem_recebida_id={{ m.id }}">Cadastrar paciente</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert len(_violacoes()) == 1


def test_link_com_interrogacao_antes_das_chaves_e_ret_e_conforme(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "partials/mensageria/lista.html",
        '<a href="/pacientes/novo?mensagem_recebida_id={{ m.id }}&{{ _ret_qs }}">Cadastrar paciente</a>\n',
    )
    monkeypatch.setattr(chc, "partial_templates", lambda: [p])
    chc.check_l5()
    assert _violacoes() == []
