#!/usr/bin/env python3
"""
Wrapper do hook SessionStart do Claude Code para o indice curto de regras
canonicas (achado C-04, item 17.7).

Modo de falha aberto (requisito do proprio achado): este wrapper NUNCA sai
com codigo != 0. Se scripts/gerar_indice_regras.py falhar por qualquer
motivo (excecao, ausencia do arquivo, saida vazia), registra um aviso em
stderr e a sessao comeca normalmente, sem o indice -- diferente de
claude_conformance_hook.py, que pode bloquear (sai 2); este hook e so de
injecao informativa.

Formato de saida (hookSpecificOutput.hookEventName/.additionalContext)
confirmado por leitura de texto cru de https://code.claude.com/docs/en/hooks
em 22/09/2026 -- ver relatorio final da execucao deste prompt.

Chamado pela chave hooks.SessionStart de .claude/settings.json
(versionado); ver docs/padroes_canonicos.md, secao 3 a).

Uso (contrato de hook -- nunca chamado manualmente em uso normal):
    python scripts/claude_session_start_indice_hook.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# UTF-8 em stdout/stderr -- indice tem acentos e "←" (L4); sem isto o print()
# quebra com UnicodeEncodeError no console cp1252 do Windows, e o modo de
# falha aberto (abaixo) engoliria o indice inteiro em toda sessao. Mesmo
# guard de check_conformance.py/claude_conformance_hook.py.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
GERADOR = REPO / "scripts" / "gerar_indice_regras.py"


def montar_contexto() -> str | None:
    try:
        proc = subprocess.run(
            [sys.executable, str(GERADOR)],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
    except Exception as exc:
        print(
            f"[claude_session_start_indice_hook] AVISO: falha ao executar {GERADOR.name}: {exc}",
            file=sys.stderr,
        )
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        print(
            f"[claude_session_start_indice_hook] AVISO: {GERADOR.name} saiu com codigo "
            f"{proc.returncode} ou saida vazia -- indice nao injetado.",
            file=sys.stderr,
        )
        return None
    return proc.stdout.strip()


def main() -> int:
    try:
        contexto = montar_contexto()
        if contexto:
            saida = {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": contexto,
                }
            }
            print(json.dumps(saida, ensure_ascii=False))
    except Exception as exc:  # modo de falha aberto -- nunca bloqueia a sessao
        print(f"[claude_session_start_indice_hook] AVISO: falha inesperada: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
