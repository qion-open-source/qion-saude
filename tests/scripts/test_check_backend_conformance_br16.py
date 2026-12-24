import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


def _preparar(monkeypatch, tmp_path, codigo):
    pasta = tmp_path / "app" / "services"
    pasta.mkdir(parents=True)
    (pasta / "modulo.py").write_text(codigo, encoding="utf-8")
    monkeypatch.setattr(cbc, "APP_DIR", tmp_path / "app")


def _violacoes():
    return [(v[0].replace("\\", "/"), v[1]) for v in cbc.violations["BR16"]]


def test_chamada_no_import_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "from x import pasta_quion\n\n_PASTA = pasta_quion() / 'anexos'\n")
    cbc.check_br16()
    assert _violacoes() == [("app/services/modulo.py", 3)]


def test_padrao_de_parametro_e_corpo_de_classe_sao_violacao(tmp_path, monkeypatch):
    codigo = "def f(p=caminho_banco()):\n    return p\n\n\nclass C:\n    PASTA = paths.pasta_quion()\n"
    _preparar(monkeypatch, tmp_path, codigo)
    cbc.check_br16()
    assert _violacoes() == [("app/services/modulo.py", 1), ("app/services/modulo.py", 6)]


def test_chamada_dentro_de_funcao_nao_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "def _pasta():\n    return pasta_quion() / 'anexos'\n")
    cbc.check_br16()
    assert _violacoes() == []


def test_noqa_br16_suprime_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "_PASTA = pasta_quion()  # noqa: BR16 -- teste\n")
    cbc.check_br16()
    assert _violacoes() == []
