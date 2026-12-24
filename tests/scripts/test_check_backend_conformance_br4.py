import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    """Substitui SERVICES_DIR nos testes -- expõe só o .glob() usado por check_br4()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _servico(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return cbc.violations["BR4"]


def _usar_servico_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "SERVICES_DIR", _DiretorioFalso(paths))


def test_upload_sob_static_e_violacao(tmp_path, monkeypatch):
    p = _servico(
        tmp_path,
        "ruim.py",
        """
_UPLOAD_DIR = Path(__file__).parent.parent / "static" / "uploads" / "assinaturas"
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br4()
    assert len(_violacoes()) >= 1


def test_upload_sob_static_aspas_simples_e_violacao(tmp_path, monkeypatch):
    p = _servico(
        tmp_path,
        "ruim2.py",
        """
_UPLOAD_DIR = Path(__file__).parent.parent / 'static' / 'uploads' / 'logomarcas'
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br4()
    assert len(_violacoes()) >= 1


def test_noqa_br4_suprime_violacao(tmp_path, monkeypatch):
    p = _servico(
        tmp_path,
        "noqa.py",
        """
_UPLOAD_DIR = Path(__file__).parent.parent / "static" / "uploads" / "legado"  # noqa: BR4 -- legado
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br4()
    assert _violacoes() == []


def test_upload_sob_pasta_quion_nao_e_violacao(tmp_path, monkeypatch):
    p = _servico(
        tmp_path,
        "bom.py",
        """
def _pasta_assinaturas():
    return pasta_quion() / "uploads_perfil" / "assinaturas"
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br4()
    assert _violacoes() == []


def test_static_sem_uploads_nao_e_violacao(tmp_path, monkeypatch):
    p = _servico(
        tmp_path,
        "estatico.py",
        """
_STATIC_DIR = Path(__file__).parent.parent / "static"
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br4()
    assert _violacoes() == []
