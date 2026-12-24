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
    """Substitui ROUTERS_DIR nos testes -- expõe só o .glob() usado por check_br3()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _router(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return cbc.violations["BR3"]


def _usar_router_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "ROUTERS_DIR", _DiretorioFalso(paths))


def test_int_opcional_com_default_none_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "ruim.py",
        """
@router.get("/buscar")
async def buscar(
    categoria_id: int | None = None,
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert len(_violacoes()) >= 1


def test_int_opcional_com_query_default_none_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "ruim2.py",
        """
@router.get("/novo")
async def get_novo(
    pessoa_id: int | None = Query(default=None),
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert len(_violacoes()) >= 1


def test_optional_int_com_query_none_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "ruim3.py",
        """
@router.get("/buscar")
async def buscar(
    pessoa_id: Optional[int] = Query(None),
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert len(_violacoes()) >= 1


def test_noqa_br3_suprime_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "noqa.py",
        """
@router.get("/novo")
async def get_novo(
    pessoa_id: int | None = Query(default=None),  # noqa: BR3 -- link direto com id real
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert _violacoes() == []


def test_str_com_query_int_opcional_nao_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "bom.py",
        """
@router.get("/buscar")
async def buscar(
    categoria_id: str = "",
):
    cat_id = query_int_opcional(categoria_id)
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert _violacoes() == []


def test_helper_com_retorno_int_opcional_nao_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "helper.py",
        """
def _to_int(v) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert _violacoes() == []


def test_parametros_de_paginacao_em_rota_nao_sao_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "paginacao.py",
        """
@router.get("/buscar")
async def buscar(
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    ret_page_size: int | None = Query(None),
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert _violacoes() == []


def test_helper_sem_decorador_de_rota_nao_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "helper_lista.py",
        """
def _contexto_lista(
    conn,
    primeiro_registro: int | None = None,
    form_pessoa_id: int | None = None,
):
    pass


def _render_oob(conn, page_size: int | None = None) -> str:
    return ""
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert _violacoes() == []


def test_query_none_com_outros_argumentos_e_violacao(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "query_extra.py",
        """
@router.post("/filtrar")
async def filtrar(
    categoria_id: int | None = Query(None, description="categoria"),
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert len(_violacoes()) == 1


def test_violacao_aponta_linha_do_parametro(tmp_path, monkeypatch):
    p = _router(
        tmp_path,
        "linha.py",
        """
@router.get("/buscar")
async def buscar(
    q: str = "",
    *,
    profissional_id: None | int = None,
):
    pass
""",
    )
    _usar_router_falso(monkeypatch, p)
    cbc.check_br3()
    assert [(v[0], v[1]) for v in _violacoes()] == [("linha.py", 6)]
