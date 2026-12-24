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
    pasta = tmp_path / "app" / "routers"
    pasta.mkdir(parents=True)
    (pasta / "modulo.py").write_text(codigo, encoding="utf-8")
    monkeypatch.setattr(cbc, "APP_DIR", tmp_path / "app")


def _violacoes():
    return [(v[0].replace("\\", "/"), v[1]) for v in cbc.violations["BR17"]]


def test_rota_async_sem_await_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, '@router.get("/")\nasync def index(conn):\n    return repo.listar(conn)\n')
    cbc.check_br17()
    assert _violacoes() == [("app/routers/modulo.py", 2)]


def test_rota_async_com_await_nao_e_violacao(tmp_path, monkeypatch):
    codigo = '@router.post("/")\nasync def salvar(request):\n    form = await request.form()\n    return form\n'
    _preparar(monkeypatch, tmp_path, codigo)
    cbc.check_br17()
    assert _violacoes() == []


def test_rota_def_e_funcao_async_sem_rota_nao_sao_violacao(tmp_path, monkeypatch):
    codigo = '@router.get("/")\ndef index(conn):\n    return 1\n\n\nasync def auxiliar():\n    return 2\n'
    _preparar(monkeypatch, tmp_path, codigo)
    cbc.check_br17()
    assert _violacoes() == []


def test_noqa_br17_suprime_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, '@router.get("/")\nasync def index():  # noqa: BR17 -- teste\n    return 1\n')
    cbc.check_br17()
    assert _violacoes() == []
