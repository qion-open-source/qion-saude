import sys
from pathlib import Path

import pytest
import yaml

_RAIZ = Path(__file__).resolve().parents[2]


def _gerar(monkeypatch, capsys, *args):
    import scripts.gerar_ciclo_testes as gerador

    monkeypatch.setattr(sys, "argv", ["gerar_ciclo_testes.py", *args])
    assert gerador.main() == 0
    return capsys.readouterr().out.splitlines()


def _casos(linhas):
    return {linha.split(" — ")[0].removeprefix("| ") for linha in linhas[2:]}


def test_cabecalho_e_o_do_formulario_de_resultado(monkeypatch, capsys):
    formulario = yaml.safe_load((_RAIZ / ".github/ISSUE_TEMPLATE/resultado-ciclo.yml").read_text(encoding="utf-8"))
    campo = next(item for item in formulario["body"] if item.get("id") == "resultados")
    assert _gerar(monkeypatch, capsys, "--onda", "0")[:2] == campo["attributes"]["value"].splitlines()[:2]


def test_onda_traz_os_casos_dos_modulos_e_os_padroes_de_cada_um(monkeypatch, capsys):
    casos = _casos(_gerar(monkeypatch, capsys, "--onda", "1"))
    assert {"PES-01", "PRF-01", "SRV-01", "P1 em PES", "P1 em SRV", "P12 em PRF"} <= casos
    assert "P1 em PRF" not in casos
    assert not {caso for caso in casos if caso.startswith(("AGE", "J", "IDN"))}


def test_uma_linha_por_papel_com_quatro_colunas(monkeypatch, capsys):
    linhas = _gerar(monkeypatch, capsys, "--modulo", "AUD")
    papeis = [linha.split(" | ")[1] for linha in linhas if linha.startswith("| AUD-01 ")]
    assert papeis == ["administrador", "colaborador", "profissional"]
    assert all(linha.count("|") == 5 for linha in linhas)


def test_jornadas_e_modulos_continuos(monkeypatch, capsys):
    assert _casos(_gerar(monkeypatch, capsys, "--onda", "7")) == {f"J{n}" for n in range(1, 11)}
    continuos = _casos(_gerar(monkeypatch, capsys, "--onda", "continuo"))
    assert {"AUD-01", "CFG-01", "DSH-01", "API-01"} <= continuos


def test_ondas_juntas_cobrem_o_catalogo_inteiro(monkeypatch, capsys):
    import scripts._catalogo_testes as catalogo

    gerados = set()
    for onda in [*map(str, range(8)), "continuo"]:
        gerados |= {caso.split(" em ")[0] for caso in _casos(_gerar(monkeypatch, capsys, "--onda", onda))}
    ids = {caso["id"] for path in catalogo.arquivos(_RAIZ) for caso in catalogo.ler(path)["casos"]}
    assert gerados == ids


def test_barra_no_titulo_nao_quebra_a_tabela():
    import scripts.gerar_ciclo_testes as gerador

    caso = {"id": "SRV-01", "titulo": "Entrada | saída", "papeis": ["colaborador"]}
    assert gerador._linhas(caso) == ["| SRV-01 — Entrada \\| saída | colaborador |  |  |"]


@pytest.mark.parametrize("args", [[], ["--onda", "9"], ["--modulo", "XYZ"], ["--onda", "1", "--modulo", "AGE"]])
def test_escolha_que_nao_existe_para_com_erro(monkeypatch, capsys, args):
    import scripts.gerar_ciclo_testes as gerador

    monkeypatch.setattr(sys, "argv", ["gerar_ciclo_testes.py", *args])
    with pytest.raises(SystemExit) as saida:
        gerador.main()
    assert saida.value.code == 2
