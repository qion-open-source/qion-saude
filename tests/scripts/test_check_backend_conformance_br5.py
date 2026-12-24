import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


class _DiretorioFalso:
    """Substitui SERVICES_DIR nos testes -- expõe só o .glob() usado por check_br5()."""

    def __init__(self, paths):
        self._paths = paths

    def glob(self, pattern):
        return list(self._paths)


def _servico(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def _violacoes():
    return cbc.violations["BR5"]


def _usar_servico_falso(monkeypatch, *paths):
    monkeypatch.setattr(cbc, "SERVICES_DIR", _DiretorioFalso(paths))


_MUTACAO_SYNC_AUDITADA = """
from app.services import auditoria


def outra(conn, usuario_id):
    conn.execute("BEGIN IMMEDIATE")
    repo.enfileirar({}, usuario_id, conn)
    auditoria.registrar(conn, usuario_id, "CREATE", "x", 1)
    conn.commit()
"""


def test_async_def_mutacao_sem_auditoria_e_violacao(tmp_path, monkeypatch, _root_em_tmp_path):
    p = _servico(
        tmp_path,
        "ruim.py",
        _MUTACAO_SYNC_AUDITADA
        + """

async def criar(dados, usuario_id, conn):
    repo.enfileirar(dados, usuario_id, conn)
    conn.commit()
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br5()
    linhas = [v[1] for v in _violacoes()]
    # a linha do `async def criar` deve ser sinalizada
    assert any("async def criar" in p.read_text(encoding="utf-8").splitlines()[ln - 1] for ln in linhas)


def test_async_def_mutacao_com_auditoria_nao_e_violacao(tmp_path, monkeypatch, _root_em_tmp_path):
    p = _servico(
        tmp_path,
        "bom.py",
        _MUTACAO_SYNC_AUDITADA
        + """

async def criar(dados, usuario_id, conn):
    repo.enfileirar(dados, usuario_id, conn)
    auditoria.registrar(conn, usuario_id, "CREATE", "mensagem_fila", 1)
    conn.commit()
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br5()
    assert _violacoes() == []


def test_noqa_br5_na_linha_do_async_def_suprime(tmp_path, monkeypatch, _root_em_tmp_path):
    p = _servico(
        tmp_path,
        "noqa.py",
        _MUTACAO_SYNC_AUDITADA
        + """

async def criar(dados, usuario_id, conn):  # noqa: BR5 -- fila, ainda não enviada
    repo.enfileirar(dados, usuario_id, conn)
    conn.commit()
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br5()
    assert _violacoes() == []


def test_def_sync_mutacao_sem_auditoria_ainda_e_violacao(tmp_path, monkeypatch, _root_em_tmp_path):
    p = _servico(
        tmp_path,
        "sync.py",
        _MUTACAO_SYNC_AUDITADA
        + """

def criar_sync(dados, usuario_id, conn):
    repo.enfileirar(dados, usuario_id, conn)
    conn.commit()
""",
    )
    _usar_servico_falso(monkeypatch, p)
    cbc.check_br5()
    assert len(_violacoes()) >= 1


def test_mensageria_criar_real_esta_conforme(monkeypatch):
    """Regressão de integração: o repositório real não pode ter BR5 pendente em
    app/services/ depois deste lote (criar() de mensageria.py auditado)."""
    cbc.check_br5()
    assert cbc.violations["BR5"] == []
