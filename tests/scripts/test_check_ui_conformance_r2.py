import pytest

import scripts.check_ui_conformance as cuc

_LINHA_R2 = ".x { padding: 1.25rem 1.5rem; margin-bottom: 12px; }\n"


@pytest.fixture(autouse=True)
def _limpar():
    cuc.violations.clear()
    cuc.warnings.clear()
    yield
    cuc.violations.clear()
    cuc.warnings.clear()


@pytest.fixture
def _css_isolado(monkeypatch, tmp_path):
    monkeypatch.setattr(cuc, "ROOT", tmp_path)
    monkeypatch.setattr(cuc, "CSS_DIR", tmp_path)

    def _montar(blocantes: dict, warn_only: dict):
        blk_paths, warn_paths = [], []
        for nome, conteudo in blocantes.items():
            p = tmp_path / nome
            p.write_text(conteudo, encoding="utf-8")
            blk_paths.append(p)
        for nome, conteudo in warn_only.items():
            p = tmp_path / nome
            p.write_text(conteudo, encoding="utf-8")
            warn_paths.append(p)
        monkeypatch.setattr(cuc, "COMPONENT_CSS_R2_WARN_ONLY", warn_paths)
        monkeypatch.setattr(cuc, "COMPONENT_CSS", [*blk_paths, *warn_paths])

    return _montar


def test_rem_px_em_arquivo_blocante_e_violacao(_css_isolado):
    _css_isolado({"components.css": _LINHA_R2}, {})
    cuc.check_r2()
    assert len(cuc.violations["R2"]) == 1
    assert cuc.warnings["R2-onda1"] == []


def test_rem_px_em_arquivo_warn_only_e_aviso_nao_bloqueante(_css_isolado):
    _css_isolado({}, {"auth.css": _LINHA_R2})
    cuc.check_r2()
    assert cuc.violations["R2"] == []
    assert len(cuc.warnings["R2-onda1"]) == 1


def test_noqa_r2_suprime_em_arquivo_warn_only(_css_isolado):
    _css_isolado({}, {"dashboard.css": _LINHA_R2.replace("}", "} /* noqa: R2 */")})
    cuc.check_r2()
    assert cuc.warnings["R2-onda1"] == []


def test_r2_onda1_nunca_conta_no_exit_code(_css_isolado):
    _css_isolado({}, {"sidebar.css": _LINHA_R2})
    cuc.check_r2()
    assert cuc.violations["R2"] == []


def test_quatro_arquivos_novos_no_escopo_real_sem_r1_blocante():
    """Integração: os 4 arquivos entraram em COMPONENT_CSS e as correções de R1
    do lote (tokens novos) zeram R1 blocante; R2 aparece só como aviso."""
    for nome in ("auth.css", "dashboard.css", "importacao.css", "sidebar.css"):
        assert cuc.CSS_DIR / nome in cuc.COMPONENT_CSS
    cuc.check_r1()
    cuc.check_r2()
    assert [k for k in cuc.violations if k.startswith("R1")] == []
    assert cuc.violations["R2"] == []
    assert len(cuc.warnings["R2-onda1"]) >= 1
