import pytest

import scripts.check_python_conformance as cpc

# Handler de importação/analisar: mesmo corpo (5 linhas), nome que varia por domínio.
ANALISAR_MODELOS = """
@router.post("/modelos/importar/analisar", response_class=HTMLResponse)
async def post_importar_modelos_analisar(request: Request, arquivo=File(...), conn=Depends(get_db)):
    conteudo = await arquivo.read()
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        return _templates.TemplateResponse(request, "partials/importacao/preview.html", {"erro_arquivo": erro})
    ctx = svc_imp.analisar_para_preview(conteudo, conn)
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)
"""

ANALISAR_CATEGORIAS = ANALISAR_MODELOS.replace(
    "post_importar_modelos_analisar", "post_importar_categorias_analisar"
).replace("/modelos/importar/analisar", "/categorias/importar/analisar")

# Cauda BR9 da Onda 2 -- não pode virar falso positivo de CR14.
CAUDA_BR9_A = """
@router.get("/a")
async def listar_a(request: Request, conn=Depends(get_db)):
    itens = repo.listar_a(conn)
    resposta = _templates.TemplateResponse(request, "a.html", {"itens": itens})
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta
"""

CAUDA_BR9_B = """
@router.get("/b")
async def listar_b(request: Request, conn=Depends(get_db)):
    outros = repo.listar_b(conn)
    resposta = _templates.TemplateResponse(request, "b.html", {"outros": outros})
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta
"""

FUNC_MODULO = """
def _helper(a, b):
    conteudo = a.strip()
    erro = validar(conteudo, b)
    if erro:
        return {"erro": erro}
    return analisar(conteudo, b)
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
    monkeypatch.setattr(cpc, "ROUTERS_DIR", app / "routers")
    monkeypatch.setattr(cpc, "REPOS_DIR", app / "repositories")
    monkeypatch.setattr(cpc, "SERVICES_DIR", app / "services")
    monkeypatch.setattr(cpc, "WHATSAPP_DIR", app / "whatsapp")
    return app


def _w(app, rel, content):
    p = app / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def test_corpo_identico_com_nomes_diferentes_e_violacao(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/documentos.py", ANALISAR_MODELOS)
    _w(app, "routers/financeiro.py", ANALISAR_CATEGORIAS)
    viols = cpc.check_cr14()
    assert len(viols) == 1
    assert "documentos.py" in viols[0] and "financeiro.py" in viols[0]


def test_noqa_cr14_suprime(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    com_noqa = ANALISAR_MODELOS.replace(
        "conteudo = await arquivo.read()", "conteudo = await arquivo.read()  # noqa: CR14"
    )
    _w(app, "routers/documentos.py", com_noqa)
    _w(app, "routers/financeiro.py", ANALISAR_CATEGORIAS)
    assert cpc.check_cr14() == []


def test_dois_handlers_no_mesmo_arquivo_nao_e_violacao(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/documentos.py", ANALISAR_MODELOS + "\n" + ANALISAR_CATEGORIAS)
    assert cpc.check_cr14() == []


def test_funcao_de_modulo_nao_decorada_e_ignorada(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/documentos.py", FUNC_MODULO)
    _w(app, "routers/financeiro.py", FUNC_MODULO)
    assert cpc.check_cr14() == []


def test_cauda_br9_nao_e_falso_positivo(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "routers/agendamentos.py", CAUDA_BR9_A)
    _w(app, "routers/financeiro.py", CAUDA_BR9_B)
    assert cpc.check_cr14() == []


def test_whatsapp_e_repositories_fora_de_escopo(_dirs_em_tmp_path):
    app = _dirs_em_tmp_path
    _w(app, "whatsapp/x.py", ANALISAR_MODELOS)
    _w(app, "repositories/y.py", ANALISAR_CATEGORIAS)
    assert cpc.check_cr14() == []
