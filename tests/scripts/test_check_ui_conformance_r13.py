import pytest

import scripts.check_ui_conformance as cuc

RULE = """
.galeria-img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
}
"""


@pytest.fixture(autouse=True)
def _limpar():
    cuc.violations.clear()
    cuc.warnings.clear()
    yield
    cuc.violations.clear()
    cuc.warnings.clear()


@pytest.fixture(autouse=True)
def _css_dir_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cuc, "ROOT", tmp_path)
    monkeypatch.setattr(cuc, "CSS_DIR", tmp_path)


def _css(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return cuc.violations["R13"]


def test_mesmo_conjunto_props_em_2_arquivos_e_violacao(tmp_path):
    _css(tmp_path, "a.css", RULE)
    _css(tmp_path, "b.css", RULE.replace(".galeria-img", ".galeria-viewer-filmstrip-item img"))
    cuc.check_r13()
    assert len(_violacoes()) == 1


def test_mesmo_arquivo_nao_e_violacao(tmp_path):
    _css(tmp_path, "a.css", RULE + RULE.replace(".galeria-img", ".outra-classe"))
    cuc.check_r13()
    assert _violacoes() == []


def test_menos_de_4_props_nao_e_violacao(tmp_path):
    tres = ".x { display: flex; gap: 4px; align-items: center; }"
    _css(tmp_path, "a.css", tres)
    _css(tmp_path, "b.css", tres.replace(".x", ".y"))
    cuc.check_r13()
    assert _violacoes() == []


def test_noqa_r13_suprime(tmp_path):
    _css(tmp_path, "a.css", RULE.replace("{", "{ /* noqa: R13 */", 1))
    _css(tmp_path, "b.css", RULE.replace(".galeria-img", ".z"))
    cuc.check_r13()
    assert _violacoes() == []


def test_tokens_pdf_offline_sao_excluidos(tmp_path):
    for name in ("tokens.css", "pdf.css", "offline.css"):
        _css(tmp_path, name, RULE.replace(".galeria-img", f".sel-{name.split('.')[0]}"))
    cuc.check_r13()
    assert _violacoes() == []


def test_ordem_das_props_nao_importa(tmp_path):
    _css(tmp_path, "a.css", RULE)
    reordenada = """
.reordenada {
    display: block;
    object-fit: cover;
    width: 100%;
    height: 100%;
}
"""
    _css(tmp_path, "b.css", reordenada)
    cuc.check_r13()
    assert len(_violacoes()) == 1
