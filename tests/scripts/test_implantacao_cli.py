from pathlib import Path

import pytest

import scripts.implantacao as cli
from app import database, marca


@pytest.fixture(autouse=True)
def banco(db_conn, monkeypatch):
    monkeypatch.setattr(database, "get_connection", lambda: db_conn)
    monkeypatch.setattr(marca, "_TELA", {"nome": None})
    monkeypatch.setattr(marca, "_IMAGENS", {"tela": False, "versao": 0})
    return db_conn


def test_dry_run_e_o_default(tmp_path, monkeypatch):
    capturado = {}

    def _fake_pipeline(pasta_pacote, executar, origem=None):
        capturado["pasta"] = pasta_pacote
        capturado["executar"] = executar
        return 0

    monkeypatch.setattr("app.services.implantacao.orquestrador.executar_pipeline", _fake_pipeline)
    monkeypatch.setattr("sys.argv", ["implantacao.py", "--pacote", str(tmp_path)])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 0
    assert capturado["executar"] is False
    assert capturado["pasta"] == Path(tmp_path)


def test_executar_flag_repassada(tmp_path, monkeypatch):
    capturado = {}

    def _fake_pipeline(pasta_pacote, executar, origem=None):
        capturado["executar"] = executar
        return 1

    monkeypatch.setattr("app.services.implantacao.orquestrador.executar_pipeline", _fake_pipeline)
    monkeypatch.setattr("sys.argv", ["implantacao.py", "--pacote", str(tmp_path), "--executar"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert capturado["executar"] is True


def test_pacote_obrigatorio(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["implantacao.py"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_dry_run_e_executar_sao_mutuamente_exclusivos(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["implantacao.py", "--pacote", str(tmp_path), "--dry-run", "--executar"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_usa_o_nome_gravado_na_tela(tmp_path, monkeypatch, banco):
    banco.execute("UPDATE marca_config SET nome = 'Clínica Sol' WHERE id = 1")
    banco.commit()
    capturado = {}

    def _fake_pipeline(pasta_pacote, executar, origem=None):
        capturado["nome"] = marca.nome_sistema()
        return 0

    monkeypatch.setattr("app.services.implantacao.orquestrador.executar_pipeline", _fake_pipeline)
    monkeypatch.setattr("sys.argv", ["implantacao.py", "--pacote", str(tmp_path)])

    with pytest.raises(SystemExit):
        cli.main()

    assert capturado["nome"] == "Clínica Sol"


def test_sem_nome_gravado_usa_o_da_instalacao(tmp_path, monkeypatch):
    capturado = {}

    def _fake_pipeline(pasta_pacote, executar, origem=None):
        capturado["nome"] = marca.nome_sistema()
        return 0

    monkeypatch.setattr("app.services.implantacao.orquestrador.executar_pipeline", _fake_pipeline)
    monkeypatch.setattr("sys.argv", ["implantacao.py", "--pacote", str(tmp_path)])

    with pytest.raises(SystemExit):
        cli.main()

    assert capturado["nome"] == marca.nome_instalacao()
