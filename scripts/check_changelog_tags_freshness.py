#!/usr/bin/env python3
"""
Checagem consultiva de cobertura do CHANGELOG.md contra as tags de release já publicadas.

Compara a lista de tags locais no padrão `vX.Y.Z` (`git tag --list`) contra os cabeçalhos
`## [X.Y.Z]` de CHANGELOG.md e avisa quando existe tag sem entrada correspondente — sinal de que
o Passo 6 (atualizar CHANGELOG.md) foi pulado ou a entrada foi perdida em alguma release já
publicada. Achado que motivou este script: v1.47.2 e v1.47.3 têm tag mas nunca ganharam entrada em
CHANGELOG.md (descoberto em revisão de diff da release v1.48.0, 2026-08-13) — dívida pré-existente
ao Passo 6, não uma falha dele; corrigida uma vez manualmente e detectável daqui para frente por
este script.

Uso:
    python scripts/check_changelog_tags_freshness.py

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas pelo
protocolo de release (docs/prompt_governanca_versao.md, Passo 8.5).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
_CHANGELOG = REPO / "CHANGELOG.md"
_TAG_RE = re.compile(r"^v(\d+\.\d+\.\d+)$")
_CHANGELOG_HEADER_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)


def _tags_locais() -> list[str] | None:
    try:
        resultado = subprocess.run(
            ["git", "tag", "--list"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[changelog-tags-freshness] AVISO: não foi possível listar tags via git ({exc}) — nada a verificar.")
        return None
    return [linha.strip() for linha in resultado.stdout.splitlines() if linha.strip()]


def main() -> int:
    if not _CHANGELOG.is_file():
        print("[changelog-tags-freshness] AVISO: CHANGELOG.md não encontrado — nada a verificar.")
        return 0

    tags = _tags_locais()
    if tags is None:
        return 0

    texto_changelog = _CHANGELOG.read_text(encoding="utf-8", errors="replace")
    versoes_com_entrada = set(_CHANGELOG_HEADER_RE.findall(texto_changelog))

    versoes_tag = [m.group(1) for m in (_TAG_RE.match(t) for t in tags) if m]
    faltando = sorted(
        (v for v in versoes_tag if v not in versoes_com_entrada),
        key=lambda v: [int(p) for p in v.split(".")],
    )

    print(f"[changelog-tags-freshness] Tags locais no padrão vX.Y.Z: {len(versoes_tag)}")

    if not faltando:
        print("[changelog-tags-freshness] OK: toda tag vX.Y.Z tem entrada correspondente em CHANGELOG.md.")
        return 0

    print(f"[changelog-tags-freshness] AVISO: {len(faltando)} tag(s) sem entrada em CHANGELOG.md:")
    for v in faltando:
        print(f"[changelog-tags-freshness]   v{v}")
    print(
        "[changelog-tags-freshness] Avaliar, junto ao usuário, se vale reconstruir a(s) entrada(s) "
        "retroativamente (a partir do git log/diff da tag) ou registrar a lacuna como aceita."
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
