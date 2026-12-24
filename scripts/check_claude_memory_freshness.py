#!/usr/bin/env python3
"""
Checagem consultiva de frescor da memória persistente do Claude Code para este projeto.

Lê cada arquivo de memória (`*.md`, exceto o índice `MEMORY.md`) na pasta apontada por
`CLAUDE_MEMORY_DIR` (ou pelo caminho documentado em
docs/protocolo_revisao_memoria_claude_code.md quando a variável não está definida) e avisa
quando um arquivo está mais velho que o limiar de revisão. Fonte de data: o campo `modified:`
do frontmatter YAML quando presente; na ausência dele (a maioria dos arquivos hoje), usa o
horário de modificação do próprio arquivo no sistema de arquivos.

Uso:
    python scripts/check_claude_memory_freshness.py

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas pelo
protocolo de release (docs/prompt_governanca_versao.md, Passo 8.3).
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime
from pathlib import Path, PurePath

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _pasta_da_memoria(raiz: PurePath) -> Path:
    # O Claude Code nomeia a pasta do projeto pelo caminho do repositório, com "-" no lugar de ":", "\", "/" e afins.
    nome = re.sub(r"[^A-Za-z0-9]", "-", str(raiz))
    return Path.home() / ".claude" / "projects" / (nome[:1].lower() + nome[1:]) / "memory"


_DEFAULT_MEMORY_DIR = _pasta_da_memoria(Path(__file__).resolve().parent.parent)
_LIMIAR_DIAS = 45

_MODIFIED_RE = re.compile(r"^\s*modified:\s*['\"]?([0-9]{4}-[0-9]{2}-[0-9]{2})", re.MULTILINE)


def _data_modificacao(caminho: Path) -> date:
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    m = _MODIFIED_RE.search(texto)
    if m:
        return date.fromisoformat(m.group(1))
    return datetime.fromtimestamp(caminho.stat().st_mtime).date()


def main() -> int:
    env_definida = "CLAUDE_MEMORY_DIR" in os.environ
    memory_dir = Path(os.environ.get("CLAUDE_MEMORY_DIR", str(_DEFAULT_MEMORY_DIR)))

    print(f"[claude-memory-freshness] Pasta de memória: {memory_dir}")

    if not memory_dir.is_dir():
        if env_definida:
            print(
                "[claude-memory-freshness] ERRO: CLAUDE_MEMORY_DIR está definida mas o diretório "
                "não existe — verifique a variável de ambiente."
            )
        else:
            print(
                "[claude-memory-freshness] AVISO: pasta de memória não encontrada neste ambiente "
                "— checagem não pôde rodar por falta do diretório."
            )
        return 0

    hoje = date.today()
    candidatos: list[tuple[str, int]] = []

    for caminho in sorted(memory_dir.glob("*.md")):
        if caminho.name == "MEMORY.md":
            continue
        modificado_em = _data_modificacao(caminho)
        dias = (hoje - modificado_em).days
        if dias >= _LIMIAR_DIAS:
            candidatos.append((caminho.name, dias))

    if not candidatos:
        print(f"[claude-memory-freshness] OK: memória em dia (limiar: {_LIMIAR_DIAS} dia(s)).")
        return 0

    print(
        f"[claude-memory-freshness] AVISO: {len(candidatos)} arquivo(s) além do limiar de "
        f"{_LIMIAR_DIAS} dia(s) — candidatos a revisão:"
    )
    for nome, dias in candidatos:
        print(f"[claude-memory-freshness]   {nome} ({dias} dia(s) desde a última modificação)")
    print(
        "[claude-memory-freshness] Executar a metodologia de "
        "docs/protocolo_revisao_memoria_claude_code.md e registrar o resultado onde ela indica."
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
