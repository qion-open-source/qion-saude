import pytest

import scripts.check_ui_conformance as cuc

BUNDLE = """
.sb-toggle {
    background: none;
    border: none;
    width: 28px;
    height: 28px;
    display: flex;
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


def _avisos():
    return cuc.warnings["R14"]


def test_mesmo_bundle_em_2_seletores_mesmo_arquivo_e_aviso(tmp_path):
    _css(tmp_path, "sidebar.css", BUNDLE + BUNDLE.replace(".sb-toggle", "#mob-menu-toggle"))
    cuc.check_r14()
    assert len(_avisos()) == 1


def test_seletor_unico_nao_e_aviso(tmp_path):
    _css(tmp_path, "sidebar.css", BUNDLE)
    cuc.check_r14()
    assert _avisos() == []


def test_r14_nao_entra_no_exit_code(tmp_path):
    _css(tmp_path, "sidebar.css", BUNDLE + BUNDLE.replace(".sb-toggle", "#outro"))
    cuc.check_r14()
    assert cuc.violations["R14"] == []  # R14 vai só p/ warnings, nunca violations


def test_menos_de_4_props_nao_e_aviso(tmp_path):
    tres = ".x { display: flex; gap: 4px; align-items: center; }"
    _css(tmp_path, "a.css", tres + tres.replace(".x", ".y"))
    cuc.check_r14()
    assert _avisos() == []


def test_noqa_r14_suprime(tmp_path):
    a = BUNDLE.replace("{", "{ /* noqa: R14 */", 1)
    _css(tmp_path, "sidebar.css", a + BUNDLE.replace(".sb-toggle", "#mob-menu-toggle"))
    cuc.check_r14()
    assert _avisos() == []
