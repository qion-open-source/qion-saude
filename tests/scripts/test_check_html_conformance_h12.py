import pytest

import scripts.check_html_conformance as chc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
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


def test_busca_com_hidden_sem_botao_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <input type="text" id="x-busca" autocomplete="off">
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert len(chc.violations["H12-busca-sem-botao-limpar"]) == 1
    assert chc.violations["H12-busca-icone-nao-canonico"] == []


def test_busca_com_botao_x_e_icone_nao_canonico(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <div class="field-clear-wrap">
        <input type="text" id="x-busca" autocomplete="off">
        <button type="button" class="btn btn-ghost btn-sm field-clear-btn"
                data-clear="#x-busca, #x_id" aria-label="Limpar X">×</button>
    </div>
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []
    assert len(chc.violations["H12-busca-icone-nao-canonico"]) == 1


def test_busca_com_botao_fa_eraser_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <div class="field-clear-wrap">
        <input type="text" id="x-busca" autocomplete="off">
        <button type="button" class="btn btn-ghost btn-sm field-clear-btn"
                data-clear="#x-busca, #x_id" aria-label="Limpar X">
            <i class="fa-solid fa-eraser"></i>
        </button>
    </div>
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []
    assert chc.violations["H12-busca-icone-nao-canonico"] == []


def test_busca_sem_hidden_companion_fora_de_escopo(tmp_path, monkeypatch):
    # Padrão "Carregar modelo" (documentos/editor.html, prontuarios/editor.html):
    # busca de ação, sem estado de seleção persistido -- não há o que limpar.
    p = _tpl(
        tmp_path,
        "modulo/editor.html",
        """
<div class="form-group">
    <input type="text" id="modelo-busca" autocomplete="off">
    <div id="modelo-sugestoes" class="relative"></div>
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []
    assert chc.violations["H12-busca-icone-nao-canonico"] == []


def test_noqa_h12_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <input type="text" id="x-busca" autocomplete="off"> {# noqa: H12 -- motivo #}
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []


def test_noqa_h12_na_linha_de_fechamento_de_tag_multilinha_sem_violacao(tmp_path, monkeypatch):
    # Mesmo padrão real do item 1 (profissional-busca, atendimento/agendamentos/form.html): a tag
    # <input> abre numa linha e fecha em outra (atributos quebrados em várias linhas) -- o noqa entra
    # na linha do "> " de fechamento, não na linha de abertura.
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <input type="text" id="x-busca" placeholder="Buscar..."
        autocomplete="off"
        class="mb-1"> {# noqa: H12 -- motivo #}
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []


def test_busca_com_id_dinamico_sem_botao_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <input type="text" id="x-busca-{{ loop.index0 }}" autocomplete="off">
    <input type="hidden" name="x_id" id="x-id-{{ loop.index0 }}">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert len(chc.violations["H12-busca-sem-botao-limpar"]) == 1


def test_busca_com_id_dinamico_e_botao_fa_eraser_sem_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <div class="field-clear-wrap">
        <input type="text" id="x-busca-{{ loop.index0 }}" autocomplete="off">
        <button type="button" class="btn btn-ghost btn-sm field-clear-btn"
                data-clear="#x-busca-{{ loop.index0 }}, #x-id-{{ loop.index0 }}" aria-label="Limpar X">
            <i class="fa-solid fa-eraser"></i>
        </button>
    </div>
    <input type="hidden" name="x_id" id="x-id-{{ loop.index0 }}">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert chc.violations["H12-busca-sem-botao-limpar"] == []
    assert chc.violations["H12-busca-icone-nao-canonico"] == []


def test_busca_type_search_com_hidden_sem_botao_e_violacao(tmp_path, monkeypatch):
    p = _tpl(
        tmp_path,
        "modulo/form.html",
        """
<div class="form-group">
    <input type="search" id="x-busca" autocomplete="off">
    <input type="hidden" name="x_id" id="x_id">
</div>
""",
    )
    monkeypatch.setattr(chc, "all_templates", lambda: [p])
    chc.check_h12()
    assert len(chc.violations["H12-busca-sem-botao-limpar"]) == 1
