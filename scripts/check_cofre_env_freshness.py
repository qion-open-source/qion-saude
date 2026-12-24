#!/usr/bin/env python3
"""
Checagem consultiva de frescor do cofre de desenvolvimento (.env.dev.enc) contra o .env local.

O app grava sozinho no .env as chaves Fernet que gera (app/services/_credencial_cifrada_utils.py) e o
cofre não acompanha: se o .env se perder, as credenciais cifradas no banco de dev com essas chaves ficam
ilegíveis. Sem opção, compara só os nomes de chave (não precisa da chave age). Com --valores, decifra o
cofre em memória pelo sops (nunca em disco) e compara também os valores. Imprime só nomes de chave,
nunca valores.

Uso:
    python scripts/check_cofre_env_freshness.py [--valores]

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no CHECKERS de
scripts/check_conformance.py nem em .githooks/pre-commit; é chamado pelo protocolo de release
(docs/prompt_governanca_versao.md, Passo 8.6) e pela rotina de docs/runbook_gestao_segredos.md.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
_PAR = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
_TAG = "[cofre-env-freshness]"


def _pares(texto: str, tirar_cr: bool) -> dict[str, str]:
    pares: dict[str, str] = {}
    for linha in texto.split("\n"):
        m = _PAR.match(linha.rstrip("\r") if tirar_cr else linha)
        if m and not m.group(1).startswith("sops_"):
            pares[m.group(1)] = m.group(2)
    return pares


def _decifrar(cofre: Path) -> str | None:
    chave = Path(os.environ.get("SOPS_AGE_KEY_FILE") or Path.home() / ".age" / "qion-env.key")
    if not chave.is_file():
        print(f"{_TAG} Valores não comparados: chave age não encontrada ({chave}).")
        return None
    cmd = ["sops", "decrypt", "--input-type", "dotenv", "--output-type", "dotenv", str(cofre)]
    try:
        r = subprocess.run(cmd, capture_output=True, env={**os.environ, "SOPS_AGE_KEY_FILE": str(chave)}, check=False)
    except FileNotFoundError:
        print(f"{_TAG} Valores não comparados: sops não encontrado no PATH.")
        return None
    if r.returncode != 0:
        print(f"{_TAG} Valores não comparados: sops saiu com código {r.returncode}.")
        return None
    return r.stdout.decode("utf-8")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    env_local, cofre = REPO / ".env", REPO / ".env.dev.enc"
    if not env_local.is_file() or not cofre.is_file():
        print(f"{_TAG} Não aplicável: .env ou .env.dev.enc ausente nesta máquina.")
        return 0

    local = _pares(env_local.read_bytes().decode("utf-8"), tirar_cr=True)
    nomes_cofre = set(_pares(cofre.read_bytes().decode("utf-8"), tirar_cr=True))
    print(f"{_TAG} Chaves: {len(local)} no .env local, {len(nomes_cofre)} no cofre.")
    achados = []
    if so_local := sorted(set(local) - nomes_cofre):
        achados.append(f"só no .env local: {', '.join(so_local)}")
    if so_cofre := sorted(nomes_cofre - set(local)):
        achados.append(f"só no cofre: {', '.join(so_cofre)}")

    comparou_valores = False
    if "--valores" in args:
        texto = _decifrar(cofre)
        if texto is not None:
            comparou_valores = True
            decifrado = _pares(texto, tirar_cr=False)
            diferentes = sorted(k for k in set(local) & set(decifrado) if decifrado[k] != local[k])
            so_cr = [k for k in diferentes if decifrado[k].rstrip("\r") == local[k]]
            if outros := [k for k in diferentes if k not in so_cr]:
                achados.append(f"valor diferente: {', '.join(outros)}")
            if so_cr:
                achados.append(f"valor no cofre com \\r no fim: {', '.join(so_cr)}")
    else:
        print(f"{_TAG} Valores não comparados (use --valores, exige sops e a chave age).")

    if achados:
        print(f"{_TAG} AVISO: cofre defasado em relação ao .env local.")
        for achado in achados:
            print(f"{_TAG}   - {achado}")
        print(
            f"{_TAG} Sincronizar pela seção 'Sincronizar o cofre com o .env local' de docs/runbook_gestao_segredos.md."
        )
    else:
        escopo = "nomes e valores" if comparou_valores else "nomes"
        print(f"{_TAG} OK: cofre em dia com o .env local ({escopo}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
