import pytest

import scripts.check_python_conformance as cpc

SEL = 'x = conn.execute("SELECT id FROM pacientes WHERE pessoa_id = ? AND ativo = 1", (p,)).fetchone()\n'
PRAGMA = 'conn.execute("PRAGMA foreign_keys = ON")\n'
CURTA = 'conn.execute("SELECT 1 FROM t")\n'


@pytest.fixture(autouse=True)
def _dirs_em_tmp_path(monkeypatch, tmp_path):
    app = tmp_path / "app"
    (app / "services" / "implantacao").mkdir(parents=True)
    (app / "repositories").mkdir()
    (app / "whatsapp").mkdir()
    monkeypatch.setattr(cpc, "REPO", tmp_path)
    monkeypatch.setattr(cpc, "APP_DIR", app)
    monkeypatch.setattr(cpc, "REPOS_DIR", app / "repositories")
    monkeypatch.setattr(cpc, "SERVICES_DIR", app / "services")
    monkeypatch.setattr(cpc, "WHATSAPP_DIR", app / "whatsapp")
    return app


def _w(app, rel, content):
    p = app / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def test_query_igual_repo_e_loader_e_violacao(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/pessoas.py", SEL)
    _w(app, "services/implantacao/loader_pacientes.py", SEL)
    assert len(cpc.check_a4()) == 1


def test_par_todo_em_repositories_e_ignorado_coberto_por_br11(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/a.py", SEL)
    _w(app, "repositories/b.py", SEL)
    assert cpc.check_a4() == []


def test_pragma_e_ignorado(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/a.py", PRAGMA)
    _w(app, "services/implantacao/b.py", PRAGMA)
    assert cpc.check_a4() == []


def test_query_curta_e_ignorada(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/a.py", CURTA)
    _w(app, "services/b.py", CURTA)
    assert cpc.check_a4() == []


def test_whatsapp_e_ignorado(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/pessoas.py", SEL)
    _w(app, "whatsapp/scheduler.py", SEL)
    assert cpc.check_a4() == []


def test_noqa_a4_suprime(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/pessoas.py", SEL.rstrip() + "  # noqa: A4\n")
    _w(app, "services/implantacao/loader_pacientes.py", SEL)
    assert cpc.check_a4() == []
