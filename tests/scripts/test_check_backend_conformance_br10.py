import pytest

import scripts.check_backend_conformance as cbc

FUNC = """
def _normalizar_conteudo(html):
    html = html.strip()
    html = html.replace("x", "y")
    return html
"""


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


def _svc(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _usar_services_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "SERVICES_DIR", _DiretorioFalso(paths))


def _violacoes():
    return cbc.violations["BR10"]


def test_funcao_identica_em_2_arquivos_e_violacao(tmp_path, monkeypatch):
    a = _svc(tmp_path, "documentos.py", FUNC)
    b = _svc(tmp_path, "prontuarios.py", FUNC)
    _usar_services_falso(monkeypatch, a, b)
    cbc.check_br10()
    assert len(_violacoes()) == 1
    assert "_normalizar_conteudo" in _violacoes()[0][2]


def test_funcao_so_num_arquivo_nao_e_violacao(tmp_path, monkeypatch):
    a = _svc(tmp_path, "documentos.py", FUNC)
    _usar_services_falso(monkeypatch, a)
    cbc.check_br10()
    assert _violacoes() == []


def test_funcao_trivial_abaixo_do_limiar_nao_e_violacao(tmp_path, monkeypatch):
    curta = "\ndef _conteudo_tem_texto(html):\n    return bool(html.strip())\n"
    a = _svc(tmp_path, "documentos.py", curta)
    b = _svc(tmp_path, "prontuarios.py", curta)
    _usar_services_falso(monkeypatch, a, b)
    cbc.check_br10()
    assert _violacoes() == []


def test_funcoes_diferentes_nao_e_violacao(tmp_path, monkeypatch):
    a = _svc(tmp_path, "documentos.py", FUNC)
    b = _svc(tmp_path, "prontuarios.py", FUNC.replace('"x", "y"', '"a", "b"'))
    _usar_services_falso(monkeypatch, a, b)
    cbc.check_br10()
    assert _violacoes() == []


def test_noqa_br10_suprime(tmp_path, monkeypatch):
    com_noqa = FUNC.replace("def _normalizar_conteudo(html):", "def _normalizar_conteudo(html):  # noqa: BR10")
    a = _svc(tmp_path, "documentos.py", com_noqa)
    b = _svc(tmp_path, "prontuarios.py", FUNC)
    _usar_services_falso(monkeypatch, a, b)
    cbc.check_br10()
    assert _violacoes() == []
