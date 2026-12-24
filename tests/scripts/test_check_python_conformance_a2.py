import pytest

import scripts.check_python_conformance as cpc

_PYPROJECT_REAL = cpc.REPO / "pyproject.toml"


@pytest.fixture
def repo_isolado(tmp_path, monkeypatch):
    # O ruff sobe diretorios a partir do cwd procurando config; tmp_path fica fora
    # da arvore do repo real, entao sem esta copia o ruff cairia nos defaults (que
    # NAO incluem TID) e o teste passaria sem exercitar a regra.
    (tmp_path / "pyproject.toml").write_text(_PYPROJECT_REAL.read_text(encoding="utf-8"), encoding="utf-8")
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text("NUM = 1\n", encoding="utf-8")
    app_vazio = tmp_path / "app"
    app_vazio.mkdir()
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setattr(cpc, "APP_DIR", app_vazio)
    return pkg


def test_import_relativo_dispara_tid252(repo_isolado, capsys):
    (repo_isolado / "a.py").write_text("from .mod import NUM\n\nvalor = NUM\n", encoding="utf-8")
    codigo = cpc.main()
    assert codigo != 0
    assert "TID252" in capsys.readouterr().out


def test_import_absoluto_equivalente_nao_e_violacao(repo_isolado, capsys):
    (repo_isolado / "a.py").write_text("from pkg.mod import NUM\n\nvalor = NUM\n", encoding="utf-8")
    assert cpc.main() == 0
