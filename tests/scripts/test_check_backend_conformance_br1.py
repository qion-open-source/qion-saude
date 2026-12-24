import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path,
    # fora do repositório, então ROOT precisa apontar para lá durante o teste.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    """Substitui REPOS_DIR nos testes -- expõe só o .glob() usado por check_br1()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _repo(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return cbc.violations["BR1"]


def _usar_repo_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "REPOS_DIR", _DiretorioFalso(paths))


def test_coluna_texto_sem_normalize_e_violacao(tmp_path, monkeypatch):
    p = _repo(
        tmp_path,
        "ruim.py",
        """
        clausulas.append("prof.identidade LIKE ?")
""",
    )
    _usar_repo_falso(monkeypatch, p)
    cbc.check_br1()
    assert len(_violacoes()) == 1


def test_coluna_normalizada_dos_dois_lados_nao_e_violacao(tmp_path, monkeypatch):
    p = _repo(
        tmp_path,
        "bom.py",
        """
        clausulas.append("normalize(prof.identidade) LIKE normalize(?)")
""",
    )
    _usar_repo_falso(monkeypatch, p)
    cbc.check_br1()
    assert _violacoes() == []


def test_coluna_exempt_sem_normalize_nao_e_violacao(tmp_path, monkeypatch):
    p = _repo(
        tmp_path,
        "exempt.py",
        """
        filtros.append("(codigo LIKE ? OR cpf LIKE ? OR numero_telefone LIKE ?)")
""",
    )
    _usar_repo_falso(monkeypatch, p)
    cbc.check_br1()
    assert _violacoes() == []


def test_noqa_br1_suprime_violacao(tmp_path, monkeypatch):
    p = _repo(
        tmp_path,
        "noqa.py",
        """
        clausulas.append("prof.identidade LIKE ?")  # noqa: BR1 -- exceção legítima
""",
    )
    _usar_repo_falso(monkeypatch, p)
    cbc.check_br1()
    assert _violacoes() == []


def test_duas_colunas_mesma_linha_uma_normalizada_outra_nao_e_1_violacao(tmp_path, monkeypatch):
    p = _repo(
        tmp_path,
        "misto.py",
        """
        clausulas.append("(normalize(pe.nome_completo) LIKE normalize(?) OR prof.identidade LIKE ?)")
""",
    )
    _usar_repo_falso(monkeypatch, p)
    cbc.check_br1()
    assert len(_violacoes()) == 1
