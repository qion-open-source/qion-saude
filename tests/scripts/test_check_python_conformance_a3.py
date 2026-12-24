import pytest

import scripts.check_python_conformance as cpc

FUNC = """
def _qs_retorno(ret_page, ret_q, ret_page_size):
    partes = [f"page={ret_page or 1}"]
    if ret_q:
        partes.append(f"q={ret_q}")
    return "&".join(partes)
"""

ROUTE = """
@router.get("/x")
async def handler(q: str = ""):
    partes = [f"page={q or 1}"]
    if q:
        partes.append(f"q={q}")
    return "&".join(partes)
"""


@pytest.fixture(autouse=True)
def _dirs_em_tmp_path(monkeypatch, tmp_path):
    app = tmp_path / "app"
    (app / "routers").mkdir(parents=True)
    (app / "services").mkdir()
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


def test_funcao_identica_em_2_routers_e_violacao(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/financeiro.py", FUNC)
    _w(app, "routers/pops.py", FUNC)
    assert len(cpc.check_a3()) == 1


def test_handler_de_rota_decorado_nao_e_violacao(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/a.py", ROUTE)
    _w(app, "routers/b.py", ROUTE)
    assert cpc.check_a3() == []


def test_pares_em_repositories_sao_ignorados(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "repositories/a.py", FUNC)
    _w(app, "repositories/b.py", FUNC)
    assert cpc.check_a3() == []


def test_par_todo_em_services_e_ignorado_coberto_por_br10(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "services/a.py", FUNC)
    _w(app, "services/b.py", FUNC)
    assert cpc.check_a3() == []


def test_whatsapp_e_ignorado(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "services/a.py", FUNC)
    _w(app, "whatsapp/scheduler.py", FUNC)
    assert cpc.check_a3() == []


def test_noqa_a3_suprime(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    com_noqa = FUNC.replace('partes = [f"page={ret_page or 1}"]', 'partes = [f"page={ret_page or 1}"]  # noqa: A3')
    _w(app, "routers/financeiro.py", com_noqa)
    _w(app, "routers/pops.py", FUNC)
    assert cpc.check_a3() == []
