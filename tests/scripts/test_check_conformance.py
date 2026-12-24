import pytest

import scripts.check_conformance as cc

SCRIPT_FALSO = """import pathlib
import sys

pathlib.Path(__file__).with_suffix(".ran").touch()
print("saida-{nome}")
sys.exit({codigo})
"""


def _verificadores(monkeypatch, tmp_path, codigos):
    checkers = {}
    for nome, codigo in codigos.items():
        (tmp_path / f"{nome}.py").write_text(SCRIPT_FALSO.format(nome=nome, codigo=codigo), encoding="utf-8")
        checkers[nome] = f"{nome}.py"
    monkeypatch.setattr(cc, "REPO", tmp_path)
    monkeypatch.setattr(cc, "CHECKERS", checkers)


def _rodou(tmp_path):
    return {p.stem for p in tmp_path.glob("*.ran")}


def _main(monkeypatch, *args):
    monkeypatch.setattr(cc.sys, "argv", ["check_conformance.py", *args])
    return cc.main()


def test_todos_verdes_devolve_zero(monkeypatch, tmp_path, capsys):
    _verificadores(monkeypatch, tmp_path, {"a": 0, "b": 0, "c": 0})
    assert _main(monkeypatch) == 0
    assert "RESULTADO: tudo conforme" in capsys.readouterr().out
    assert _rodou(tmp_path) == {"a", "b", "c"}


@pytest.mark.parametrize(
    "codigos,esperado",
    [({"a": 0, "b": 1, "c": 0}, "1 domínio(s)"), ({"a": 1, "b": 0, "c": 1}, "2 domínio(s)")],
)
def test_vermelhos_somam_dominios_e_devolvem_um(monkeypatch, tmp_path, capsys, codigos, esperado):
    _verificadores(monkeypatch, tmp_path, codigos)
    assert _main(monkeypatch) == 1
    assert esperado in capsys.readouterr().out


@pytest.mark.parametrize("only", ["a,b", " a , b "])
def test_only_filtra_chaves(monkeypatch, tmp_path, capsys, only):
    _verificadores(monkeypatch, tmp_path, {"a": 0, "b": 0, "c": 1})
    assert _main(monkeypatch, "--only", only) == 0
    assert _rodou(tmp_path) == {"a", "b"}
    assert "saida-c" not in capsys.readouterr().out


def test_only_com_chave_desconhecida_executa_so_a_conhecida(monkeypatch, tmp_path):
    _verificadores(monkeypatch, tmp_path, {"a": 0, "b": 1})
    assert _main(monkeypatch, "--only", "a,desconhecida") == 0
    assert _rodou(tmp_path) == {"a"}


def test_only_so_desconhecida_devolve_dois(monkeypatch, tmp_path, capsys):
    _verificadores(monkeypatch, tmp_path, {"a": 1})
    assert _main(monkeypatch, "--only", "desconhecida") == 2
    assert "domínio desconhecido em --only" in capsys.readouterr().err
    assert _rodou(tmp_path) == set()


def test_verificador_ausente_conta_como_falha(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cc, "REPO", tmp_path)
    monkeypatch.setattr(cc, "CHECKERS", {"a": "nao_existe.py"})
    assert cc.run_one("a", quiet=False) == 1
    assert "ERRO: verificador ausente" in capsys.readouterr().err


def test_verificador_ausente_faz_main_devolver_um(monkeypatch, tmp_path):
    monkeypatch.setattr(cc, "REPO", tmp_path)
    monkeypatch.setattr(cc, "CHECKERS", {"a": "nao_existe.py"})
    assert _main(monkeypatch) == 1


@pytest.mark.parametrize("codigo,repete", [(0, False), (1, True)])
def test_quiet_so_repete_saida_do_vermelho(monkeypatch, tmp_path, capsys, codigo, repete):
    _verificadores(monkeypatch, tmp_path, {"a": codigo})
    _main(monkeypatch, "--quiet")
    assert ("saida-a" in capsys.readouterr().out) is repete


def test_sem_quiet_verde_repete_saida(monkeypatch, tmp_path, capsys):
    _verificadores(monkeypatch, tmp_path, {"a": 0})
    _main(monkeypatch)
    assert "saida-a" in capsys.readouterr().out


def test_checkers_reais_tem_as_dez_chaves_e_arquivos_existem():
    assert set(cc.CHECKERS) == {"ui", "js", "html", "backend", "python", "pdf", "deploy", "licenca", "testes", "casos"}
    for caminho in cc.CHECKERS.values():
        assert (cc.REPO / caminho).is_file(), caminho
