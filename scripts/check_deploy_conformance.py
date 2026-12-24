#!/usr/bin/env python3
"""
check_deploy_conformance.py — QiON Deploy/Certificados Conformance Checker
Detects DP1 (certbot ou Let's Encrypt em deploy/, docs/runbook_*.md ou .github/workflows/).
Detects DP2 (*.sh rastreado ou arquivo de .githooks/ sem modo 100755 no Git: git ls-files -s).
A origem atrás da Cloudflare usa só Cloudflare Origin CA (incidente 526 de 04/10/2026).
Reference: docs/runbook_deploy_multicliente.md (Origin CA por cliente e rotação).
Returns exit code 1 if any violations are found.

Usage: python scripts/check_deploy_conformance.py [--summary]
"""

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent

violations: dict[str, list[tuple]] = defaultdict(list)


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


# ── DP1: certbot / Let's Encrypt fora do registro histórico ──────────────────
# Escopo: deploy/, docs/runbook_*.md e .github/workflows/. docs/archive/, docs/prompt_*,
# CHANGELOG.md e tests/ ficam fora (histórico e asserções que citam o termo de propósito).

DP1_RE = re.compile(r"certbot|letsencrypt|let['’]?s ?encrypt", re.IGNORECASE)


def _alvos() -> list[Path]:
    alvos = [p for p in (ROOT / "deploy").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    alvos += (ROOT / "docs").glob("runbook_*.md")
    alvos += (ROOT / ".github" / "workflows").glob("*.yml")
    alvos += (ROOT / ".github" / "workflows").glob("*.yaml")
    return sorted(alvos)


def check_dp1():
    for path in _alvos():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(lines, start=1):
            if DP1_RE.search(line):
                add("DP1", path, lineno, line)


# ── DP2: script ou hook sem permissão de execução no Git ─────────────────────
# No Windows (core.fileMode=false) o Git grava arquivo novo como 100644 sem avisar; no Linux e no
# macOS o Git ignora hook sem execução e o .sh só roda com bash na frente. Corrigir com
# git update-index --chmod=+x (chmod no disco não chega ao Git no Windows). Links (120000) ficam fora.


def _ls_files_s() -> str:
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "-z"], capture_output=True, check=False)
    except OSError:
        return ""
    return r.stdout.decode("utf-8", errors="replace") if r.returncode == 0 else ""


def check_dp2():
    for entrada in _ls_files_s().split("\0"):
        meta, _, caminho = entrada.partition("\t")
        modo = meta.split(" ", 1)[0]
        if modo == "100644" and (caminho.endswith(".sh") or caminho.startswith(".githooks/")):
            add("DP2", ROOT / caminho, 1, f"{modo} {caminho}")


def main():
    summary_only = "--summary" in sys.argv

    check_dp1()
    check_dp2()

    RULES = {
        "DP1": "DP1 -- certbot/Let's Encrypt em deploy/, runbook ou workflow (origem usa só Origin CA)",
        "DP2": "DP2 -- *.sh e .githooks/ com modo 100755 no Git (git update-index --chmod=+x)",
    }

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade Deploy/Certificados")
    print("=" * 72)
    for key, label in RULES.items():
        items = violations.get(key, [])
        count = len(items)
        total += count
        status = "OK  0" if count == 0 else f"NOK {count}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:20]:
                print(f"    {path}:{lineno}")
                print(f"      {snippet}")
            if len(items) > 20:
                print(f"    … +{len(items) - 20} more")

    print("\n" + "=" * 72)
    print(f"TOTAL: {total} violacao(oes) encontrada(s)")
    print("=" * 72)

    return 1 if total > 0 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
