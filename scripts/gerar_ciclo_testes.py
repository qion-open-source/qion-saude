#!/usr/bin/env python3
"""
gerar_ciclo_testes.py — tabela de uma rodada de testes manuais, pronta para o campo "Resultados" do formulário
"Resultado de ciclo de testes" (.github/ISSUE_TEMPLATE/resultado-ciclo.yml).

Lê tests/manual/ e as ondas da §5 de docs/especificacao_testes_manuais_qion.md. Cada linha é um caso com um papel; os
padrões (P1 a P27) saem uma vez por módulo da onda em que se aplicam.

Uso:
    python scripts/gerar_ciclo_testes.py --onda 1          # 0 a 7, ou continuo
    python scripts/gerar_ciclo_testes.py --modulo AGE      # só um módulo (regressão depois de uma correção)
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _catalogo_testes as catalogo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CABECALHO = ("| Caso | Papel | Resultado (passou, falhou, bloqueado) | Defeito |", "|---|---|---|---|")


def _linhas(caso: dict, modulo: str | None = None) -> list[str]:
    nome = f"{caso['id']} em {modulo}" if modulo else caso["id"]
    titulo = caso["titulo"].replace("|", "\\|")
    return [f"| {nome} — {titulo} | {papel} |  |  |" for papel in caso["papeis"]]


def tabela(escolhidos: list[str]) -> str:
    catalogos = {path.stem: catalogo.ler(path)["casos"] for path in catalogo.arquivos(ROOT)}
    linhas = list(CABECALHO)
    for modulo in escolhidos:
        for caso in catalogos[modulo]:
            linhas += _linhas(caso)
        for caso in catalogos["P"]:
            if modulo in caso["modulos"]:
                linhas += _linhas(caso, modulo)
    return "\n".join(linhas)


def main() -> int:
    ondas = catalogo.ondas(catalogo.texto_da_especificacao(ROOT))
    ondas["J"] = catalogo.ONDA_DAS_JORNADAS
    ap = argparse.ArgumentParser(description="Tabela de uma rodada de testes manuais do QiON")
    escolha = ap.add_mutually_exclusive_group(required=True)
    escolha.add_argument("--onda", choices=sorted({str(onda) for onda in ondas.values()}))
    escolha.add_argument("--modulo", choices=sorted(ondas))
    args = ap.parse_args()
    print(tabela([args.modulo] if args.modulo else [m for m, onda in ondas.items() if str(onda) == args.onda]))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
