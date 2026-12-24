import argparse
import importlib
import re
import shlex
import sys
import types
from pathlib import Path

import pytest

import scripts._catalogo_testes as catalogo

_RAIZ = Path(__file__).resolve().parents[1]
_TEXTO = (_RAIZ / "docs" / "runbook_ambiente_teste_comunitario.md").read_text(encoding="utf-8")
_COMANDOS = [
    (script, shlex.split(resto, comments=True)) for script, resto in re.findall(r"python (\S+\.py)([^`\n]*)", _TEXTO)
]
_GERADOR = "scripts/gerar_pacote_seed_faker.py"
_COM_OPCOES = {_GERADOR, "scripts/implantacao.py", "scripts/gerar_ciclo_testes.py", "start.py"}
# Item 6.14: opção citada sozinha no texto, como `--seed 43`, e o script em que ela tem de existir.
_SOLTAS = {"--pessoas": _GERADOR, "--dry-run": "scripts/implantacao.py", "--seed": _GERADOR}
# Item 6.14: só `python <script>.py` é conferido; outra forma de chamar um script do repositório passaria sem ser vista.
_FORMA_SEM_CONFERENCIA = re.compile(
    r"(?<![\w.-])(?:python3|python\.exe|py)\s+(?:-\S+\s+)*\S+\.py\b|python\S*\s+-m\s+(?:scripts|deploy|app)\b"
)
_INICIO_DA_LINHA_DE_SERVIDOR = "| Com `ambiente: servidor`"


class _OpcoesLidas(Exception):
    pass


# Item 6.13: roda o main() do script só até ele ler as opções; nada depois disso é executado. Item 6.14: o parse_args
# chama o parse_known_args, e trocar este para também quem chama parse_known_args direto.
def _ler_opcoes(monkeypatch, script, argumentos):
    original = argparse.ArgumentParser.parse_known_args

    def ler_e_parar(self, args=None, namespace=None):
        opcoes, sobra = original(self, args, namespace)
        if sobra:
            self.error(f"unrecognized arguments: {' '.join(sobra)}")
        raise _OpcoesLidas(opcoes, set(self._option_string_actions))

    modulo = importlib.import_module(script.removesuffix(".py").replace("/", "."))
    with monkeypatch.context() as troca:
        troca.setattr(argparse.ArgumentParser, "parse_known_args", ler_e_parar)
        troca.setattr(sys, "argv", [script, *argumentos])
        with pytest.raises(_OpcoesLidas) as lidas:
            modulo.main()
    return lidas.value.args


def _casos_citados(texto):
    return set(re.findall(r"`([A-Z]{1,3}-?\d+)`", texto))


def _casos_do_catalogo():
    return [caso for caminho in catalogo.arquivos(_RAIZ) for caso in catalogo.ler(caminho)["casos"]]


def test_scripts_aceitam_os_comandos_do_guia(monkeypatch):
    assert {script for script, _ in _COMANDOS} == _COM_OPCOES | {"deploy/codigo_primeiro_acesso.py"}
    existentes = set()
    for script, argumentos in _COMANDOS:
        assert (_RAIZ / script).is_file(), script
        if script not in _COM_OPCOES:
            assert argumentos == [], script
            continue
        opcoes, nomes = _ler_opcoes(monkeypatch, script, argumentos)
        existentes |= nomes
        if script == _GERADOR:
            # O Git ignora data/, e recomeçar do zero apaga o pacote junto.
            assert opcoes.saida.parts[0] == "data"
            assert len(opcoes.usuario_ids_qion) == 2

    soltas = set(re.findall(r"`(--[a-z-]+)[^`]*`", _TEXTO))
    assert soltas == set(_SOLTAS)
    for opcao, script in _SOLTAS.items():
        argumentos = next(argumentos for citado, argumentos in _COMANDOS if citado == script)
        assert opcao in _ler_opcoes(monkeypatch, script, argumentos)[1], opcao


def test_guia_so_chama_script_do_repositorio_com_python():
    assert _FORMA_SEM_CONFERENCIA.findall(_TEXTO) == []


def test_forma_sem_conferencia_ve_python3_python_exe_py_e_menos_m():
    texto = (
        "python3 scripts/a.py; .venv\\Scripts\\python.exe start.py; py -3 scripts/b.py; python -m scripts.c;"
        " python -m venv .venv; python -m pip install x; python start.py"
    )
    assert len(_FORMA_SEM_CONFERENCIA.findall(texto)) == 4


def test_ler_opcoes_para_tambem_em_parse_known_args(monkeypatch):
    modulo = types.ModuleType("script_de_teste_6_14")

    def main():
        argparse.ArgumentParser().parse_known_args([])

    modulo.main = main
    monkeypatch.setitem(sys.modules, "script_de_teste_6_14", modulo)
    _ler_opcoes(monkeypatch, "script_de_teste_6_14.py", [])


@pytest.mark.parametrize("script", sorted(_COM_OPCOES))
def test_guarda_recusa_opcao_que_o_script_nao_tem(monkeypatch, capsys, script):
    argumentos = next(argumentos for citado, argumentos in _COMANDOS if citado == script)
    with pytest.raises(SystemExit):
        _ler_opcoes(monkeypatch, script, [*argumentos, "--nao-existe"])
    assert "--nao-existe" in capsys.readouterr().err


def test_guia_lista_os_casos_que_so_rodam_num_servidor():
    linhas = [linha for linha in _TEXTO.splitlines() if linha.startswith(_INICIO_DA_LINHA_DE_SERVIDOR)]
    assert len(linhas) == 1, f"o guia tem de ter uma linha de tabela que começa com {_INICIO_DA_LINHA_DE_SERVIDOR!r}"
    so_servidor = {caso["id"] for caso in _casos_do_catalogo() if caso["ambiente"] == "servidor"}
    assert _casos_citados(linhas[0]) == so_servidor


def test_guia_so_cita_caso_que_existe():
    citados = _casos_citados(_TEXTO)
    assert citados
    assert citados <= {caso["id"] for caso in _casos_do_catalogo()}


def test_busca_de_casos_ve_modulo_padrao_e_jornada():
    texto = "`AGE-03`, `P5`, `J2` e `AGE-3`, mas não P7 nem `--onda 0`"
    assert _casos_citados(texto) == {"AGE-03", "P5", "J2", "AGE-3"}
