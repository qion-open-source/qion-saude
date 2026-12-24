import pytest

# Item 3.39 do painel WhatsApp: a guarda de tests/conftest.py acusa a requisição que termina bem deixando uma gravação
# sem commit (em produção, get_db fecha a conexão no fim da requisição e a gravação se perde).

_ROTA = "/_teste/grava-sem-commit"


@pytest.fixture
def rota_que_grava():
    from fastapi import Depends

    from app.dependencies import get_db
    from app.main import app

    estado = {"commit": False}

    def _rota(conn=Depends(get_db)):
        conn.execute("INSERT OR REPLACE INTO schema_migrations (version) VALUES ('teste_3_39')")
        if estado["commit"]:
            conn.commit()
        return {"ok": True}

    app.add_api_route(_ROTA, _rota, methods=["POST"])
    yield estado
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != _ROTA]


def test_guarda_acusa_rota_que_termina_com_gravacao_sem_commit(client_autenticado, db_conn_com_dados, rota_que_grava):
    from tests import conftest

    assert client_autenticado.post(_ROTA).status_code == 200
    assert conftest._transacoes_abertas == [f"POST {_ROTA}"]
    conftest._transacoes_abertas.clear()
    db_conn_com_dados.rollback()


def test_guarda_nao_acusa_rota_que_faz_commit(client_autenticado, rota_que_grava):
    from tests import conftest

    rota_que_grava["commit"] = True
    assert client_autenticado.post(_ROTA).status_code == 200
    assert conftest._transacoes_abertas == []


def test_guarda_nao_acusa_transacao_aberta_pelo_proprio_teste(client_autenticado, db_conn_com_dados, rota_que_grava):
    from tests import conftest

    db_conn_com_dados.execute("INSERT OR REPLACE INTO schema_migrations (version) VALUES ('teste_3_39_antes')")
    assert client_autenticado.post(_ROTA).status_code == 200
    assert conftest._transacoes_abertas == []
    db_conn_com_dados.rollback()


# Item 3.62 do painel WhatsApp: a troca de get_db feita por update ou setdefault também é conferida; a que a guarda não
# sabe conferir avisa.
def _troca_sem_parametros():
    yield None


def test_guarda_confere_troca_feita_por_update():
    from app.dependencies import get_db
    from tests import conftest

    trocas = conftest._TrocasQueConferem()
    trocas.update({get_db: _troca_sem_parametros})
    assert trocas[get_db] is not _troca_sem_parametros


def test_guarda_confere_troca_feita_por_setdefault():
    from app.dependencies import get_db
    from tests import conftest

    trocas = conftest._TrocasQueConferem()
    trocas.setdefault(get_db, _troca_sem_parametros)
    assert trocas[get_db] is not _troca_sem_parametros


def test_guarda_avisa_troca_de_get_db_que_ela_nao_confere():
    from app.dependencies import get_db
    from tests import conftest

    trocas = conftest._TrocasQueConferem()
    with pytest.warns(UserWarning, match="3.62"):
        trocas[get_db] = lambda: None


def test_guarda_acusa_rota_quando_a_troca_vem_por_update(client_autenticado, db_conn_com_dados, rota_que_grava):
    from app.dependencies import get_db
    from app.main import app
    from tests import conftest

    def _outra_troca():
        yield db_conn_com_dados

    app.dependency_overrides.update({get_db: _outra_troca})
    assert client_autenticado.post(_ROTA).status_code == 200
    assert conftest._transacoes_abertas == [f"POST {_ROTA}"]
    conftest._transacoes_abertas.clear()
    db_conn_com_dados.rollback()


# Item 3.67 do painel WhatsApp: a troca feita por |= também é conferida, e o aviso da troca que a guarda não confere
# aponta quem trocou, qualquer que seja a forma da troca.
def test_guarda_confere_troca_feita_por_ior():
    from app.dependencies import get_db
    from tests import conftest

    trocas = conftest._TrocasQueConferem()
    trocas |= {get_db: _troca_sem_parametros}
    assert trocas[get_db] is not _troca_sem_parametros


def test_guarda_acusa_rota_quando_a_troca_vem_por_ior(client_autenticado, db_conn_com_dados, rota_que_grava):
    from app.dependencies import get_db
    from app.main import app
    from tests import conftest

    def _outra_troca():
        yield db_conn_com_dados

    app.dependency_overrides |= {get_db: _outra_troca}
    assert client_autenticado.post(_ROTA).status_code == 200
    assert conftest._transacoes_abertas == [f"POST {_ROTA}"]
    conftest._transacoes_abertas.clear()
    db_conn_com_dados.rollback()


def _por_atribuicao(trocas, chave, valor):
    trocas[chave] = valor


def _por_update(trocas, chave, valor):
    trocas.update({chave: valor})


def _por_setdefault(trocas, chave, valor):
    trocas.setdefault(chave, valor)


def _por_ior(trocas, chave, valor):
    trocas |= {chave: valor}


@pytest.mark.parametrize(
    "trocar",
    [_por_atribuicao, _por_update, _por_setdefault, _por_ior],
    ids=["atribuicao", "update", "setdefault", "ior"],
)
def test_aviso_da_troca_que_a_guarda_nao_confere_aponta_quem_trocou(trocar):
    from pathlib import Path

    from app.dependencies import get_db
    from tests import conftest

    with pytest.warns(UserWarning, match="3.62") as avisos:
        trocar(conftest._TrocasQueConferem(), get_db, lambda: None)
    assert [Path(aviso.filename).name for aviso in avisos] == [Path(__file__).name]


# Item 19.159: com a sessão aberta em c: e o cache compilado em C:, o aviso apontava o conftest.py, não quem trocou.
@pytest.mark.parametrize("trocar", [_por_update, _por_setdefault, _por_ior], ids=["update", "setdefault", "ior"])
def test_aviso_aponta_quem_trocou_com_a_letra_do_disco_em_outra_caixa(trocar, monkeypatch):
    import ntpath
    import os
    from pathlib import Path

    from app.dependencies import get_db
    from tests import conftest

    monkeypatch.setattr(os.path, "normcase", ntpath.normcase)
    monkeypatch.setattr(conftest, "__file__", conftest.__file__.swapcase())

    with pytest.warns(UserWarning, match="3.62") as avisos:
        trocar(conftest._TrocasQueConferem(), get_db, lambda: None)
    assert [Path(aviso.filename).name for aviso in avisos] == [Path(__file__).name]
