import pytest

import scripts.check_backend_conformance as cbc

LONGA = 'conn.execute(f"{_SEL} WHERE ativo = 1 ORDER BY nome, id DESC LIMIT ? OFFSET ?", p)\n'
CURTA = 'conn.execute(f"{_SEL} WHERE id = ?", (x,))\n'


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _repo(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _usar_repos_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "REPOS_DIR", _DiretorioFalso(paths))


def _violacoes():
    return cbc.violations["BR11"]


def test_query_longa_identica_entre_2_arquivos_e_violacao(tmp_path, monkeypatch):
    a = _repo(tmp_path, "financeiro.py", LONGA)
    b = _repo(tmp_path, "pops.py", LONGA)
    _usar_repos_falso(monkeypatch, a, b)
    cbc.check_br11()
    assert len(_violacoes()) == 1


def test_duplicata_intra_arquivo_nao_e_violacao(tmp_path, monkeypatch):
    a = _repo(tmp_path, "financeiro.py", LONGA + "\n" + LONGA)
    _usar_repos_falso(monkeypatch, a)
    cbc.check_br11()
    assert _violacoes() == []


def test_query_curta_duplicada_nao_e_violacao(tmp_path, monkeypatch):
    a = _repo(tmp_path, "financeiro.py", CURTA)
    b = _repo(tmp_path, "pops.py", CURTA)
    _usar_repos_falso(monkeypatch, a, b)
    cbc.check_br11()
    assert _violacoes() == []


def test_queries_diferentes_nao_e_violacao(tmp_path, monkeypatch):
    a = _repo(tmp_path, "financeiro.py", LONGA)
    b = _repo(tmp_path, "pops.py", LONGA.replace("ativo = 1", "sistema = 0"))
    _usar_repos_falso(monkeypatch, a, b)
    cbc.check_br11()
    assert _violacoes() == []


def test_noqa_br11_suprime(tmp_path, monkeypatch):
    a = _repo(tmp_path, "financeiro.py", LONGA.rstrip() + "  # noqa: BR11\n")
    b = _repo(tmp_path, "pops.py", LONGA)
    _usar_repos_falso(monkeypatch, a, b)
    cbc.check_br11()
    assert _violacoes() == []
