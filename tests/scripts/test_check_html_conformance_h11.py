import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    chc.violations.clear()
    yield
    chc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório, então ROOT precisa apontar para lá durante o teste.
    monkeypatch.setattr(chc, "ROOT", tmp_path)


def _tpl(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return chc.violations["H11-no-disabled-elt"]


def test_button_hx_post_sem_disabled_elt_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_button.html",
        """
<button type="button" class="btn btn-primary"
        hx-post="/documentos/{{ documento.id }}/finalizar"
        hx-swap="none">
    Finalizar
</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert len(_violacoes()) == 1


def test_button_hx_post_com_disabled_elt_this_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_button.html",
        """
<button type="button" class="btn btn-primary"
        hx-post="/documentos/{{ documento.id }}/finalizar"
        hx-swap="none"
        hx-disabled-elt="this">
    Finalizar
</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert _violacoes() == []


def test_form_hx_post_sem_disabled_elt_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_form.html",
        """
<form hx-post="/atendimento/{{ agendamento.id }}/remarcar"
      hx-swap="none">
    <button type="submit">Salvar</button>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert len(_violacoes()) == 1


def test_form_hx_post_com_disabled_elt_find_submit_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_form.html",
        """
<form hx-post="/atendimento/{{ agendamento.id }}/remarcar"
      hx-swap="none"
      hx-disabled-elt="find button[type='submit']">
    <button type="submit">Salvar</button>
</form>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert _violacoes() == []


def test_hx_get_nunca_e_sinalizado(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "hx_get.html",
        """
<button type="button" class="btn"
        hx-get="/pessoas/buscar"
        hx-target="#resultado">
    Buscar
</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert _violacoes() == []


def test_noqa_h11_suprime_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "noqa.html",
        """
<button type="button" class="btn"
        hx-post="/pessoas/{{ p.id }}/toggle"> {# noqa: H11 #}
    Alternar
</button>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert _violacoes() == []


def test_select_hx_post_sem_disabled_elt_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ruim_select.html",
        """
<select
    hx-post="/mensageria/templates/{{ t.id }}/finalidade"
    hx-trigger="change"
    hx-target="#template-row-{{ t.id }}"
    hx-swap="outerHTML"
    hx-include="this"
    name="finalidade">
    <option value="">(nenhuma)</option>
</select>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert len(_violacoes()) == 1


def test_select_hx_post_com_disabled_elt_this_e_ok(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "ok_select.html",
        """
<select
    hx-post="/mensageria/templates/{{ t.id }}/finalidade"
    hx-trigger="change"
    hx-target="#template-row-{{ t.id }}"
    hx-swap="outerHTML"
    hx-include="this"
    hx-disabled-elt="this"
    name="finalidade">
    <option value="">(nenhuma)</option>
</select>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h11()
    assert _violacoes() == []
