import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_avisos():
    cbc.warnings.clear()
    yield
    cbc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add_warning() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    """Substitui ROUTERS_DIR nos testes -- expõe só o .glob() usado por check_br9()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _avisos(tmp_path, monkeypatch, conteudo):
    p = tmp_path / "rota.py"
    p.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(cbc, "ROUTERS_DIR", _DiretorioFalso([p]))
    cbc.check_br9()
    return cbc.warnings["BR9"]


ROTA = """
@router.get("/lista")
async def lista(data_inicio: str = "", data_fim: str = ""):
    return repo.listar(data_inicio, data_fim)
"""


def test_rota_sem_validacao_e_aviso(tmp_path, monkeypatch):
    assert len(_avisos(tmp_path, monkeypatch, ROTA)) == 1


def test_rota_com_sanitizar_periodo_nao_e_aviso(tmp_path, monkeypatch):
    sanitiza = "    data_inicio, data_fim, aviso = sanitizar_periodo(data_inicio, data_fim)\n    return"
    conteudo = ROTA.replace("    return", sanitiza)
    assert _avisos(tmp_path, monkeypatch, conteudo) == []


def test_rota_com_fromisoformat_nao_e_aviso(tmp_path, monkeypatch):
    conteudo = ROTA.replace("    return", "    date.fromisoformat(data_inicio)\n    return")
    assert _avisos(tmp_path, monkeypatch, conteudo) == []


def test_api_route_conta_como_rota(tmp_path, monkeypatch):
    conteudo = """
@router.api_route("/lista", methods=["GET", "POST"])
def lista(data_fim: str | None = None):
    return repo.listar(data_fim)
"""
    assert len(_avisos(tmp_path, monkeypatch, conteudo)) == 1


def test_parametro_ret_nao_conta(tmp_path, monkeypatch):
    conteudo = ROTA.replace('data_inicio: str = "", data_fim: str = ""', 'ret_data_inicio: str = ""')
    assert _avisos(tmp_path, monkeypatch, conteudo) == []


def test_helper_sem_decorador_de_rota_nao_e_aviso(tmp_path, monkeypatch):
    conteudo = """
def _ctx_base(periodo: str, data_inicio: str, data_fim: str) -> dict:
    return {"periodo": periodo, "data_inicio": data_inicio, "data_fim": data_fim}
"""
    assert _avisos(tmp_path, monkeypatch, conteudo) == []


def test_helper_com_decorador_que_nao_e_rota_nao_e_aviso(tmp_path, monkeypatch):
    conteudo = """
@functools.cache
def _filtros(data_inicio: str, data_fim: str) -> dict:
    return {"data_inicio": data_inicio, "data_fim": data_fim}
"""
    assert _avisos(tmp_path, monkeypatch, conteudo) == []


def test_noqa_na_rota_continua_suprimindo(tmp_path, monkeypatch):
    conteudo = ROTA.replace('data_fim: str = ""):', 'data_fim: str = ""):  # noqa: BR9')
    assert _avisos(tmp_path, monkeypatch, conteudo) == []
