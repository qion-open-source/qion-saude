#!/usr/bin/env python3
"""
Verificador de conformidade canônica do QiON (amarrador único).

Executa todos os verificadores de padrão registrados em CHECKERS e agrega o resultado.
O amarrador em si usa apenas a stdlib; o domínio python exige ruff e o domínio
casos exige PyYAML (requirements-dev.txt).

Uso:
    python scripts/check_conformance.py            # roda todos, saída detalhada
    python scripts/check_conformance.py --only ui  # roda um subconjunto
                                                   # (ui|js|html|backend|python|pdf|deploy|licenca|testes|casos),
                                                   # aceita lista: --only ui,html
    python scripts/check_conformance.py --quiet     # resumo curto (para hooks/CI)

Código de saída: 0 = tudo conforme; 1 = há não conformidades ou verificador registrado ausente;
2 = --only sem nenhum domínio conhecido.
É a porta de qualidade única referenciada por:
  - CLAUDE.md (política vinculante)
  - .claude/settings.json (hooks do Claude Code)
  - .githooks/pre-commit (gate de commit)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

# UTF-8 I/O no processo pai (evita UnicodeEncodeError no terminal cp1252 do Windows)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
CHECKERS = {
    "ui": "scripts/check_ui_conformance.py",
    "js": "scripts/check_js_conformance.py",
    "html": "scripts/check_html_conformance.py",
    "backend": "scripts/check_backend_conformance.py",
    "python": "scripts/check_python_conformance.py",
    "pdf": "scripts/check_pdf_conformance.py",
    "deploy": "scripts/check_deploy_conformance.py",
    "licenca": "scripts/check_licenca_conformance.py",
    "testes": "scripts/check_tests_conformance.py",
    "casos": "scripts/check_casos_conformance.py",
}
# Força UTF-8 nos subprocessos filhos (evita UnicodeDecodeError ao capturar saída)
_UTF8_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


def run_one(key: str, quiet: bool) -> int:
    script = REPO / CHECKERS[key]
    if not script.exists():
        print(f"[conformance] ERRO: verificador ausente: {script}", file=sys.stderr)
        return 1
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_UTF8_ENV,
    )
    ok = proc.returncode == 0
    status = "OK" if ok else "NÃO CONFORME"
    print(f"== [{key.upper()}] {status} ==")
    if not quiet or not ok:
        if proc.stdout and proc.stdout.strip():
            print(proc.stdout.rstrip())
        if proc.stderr and proc.stderr.strip():
            print(proc.stderr.rstrip(), file=sys.stderr)
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Verificador de conformidade canônica do QiON")
    ap.add_argument(
        "--only", help="subconjunto: ui,js,html,backend,python,pdf,deploy,licenca,testes,casos (separado por vírgula)"
    )
    ap.add_argument("--quiet", action="store_true", help="resumo curto")
    args = ap.parse_args()

    keys = list(CHECKERS)
    if args.only:
        keys = [k.strip() for k in args.only.split(",") if k.strip() in CHECKERS]
        if not keys:
            print(
                "domínio desconhecido em --only (use ui,js,html,backend,python,pdf,deploy,licenca,testes,casos)",
                file=sys.stderr,
            )
            return 2

    total_fail = 0
    for k in keys:
        total_fail += run_one(k, args.quiet)

    print("-" * 48)
    if total_fail:
        print(f"RESULTADO: {total_fail} domínio(s) com não conformidades.")
        print(
            "Padrões: docs/design_system.md · docs/js_architecture.md · docs/template_architecture.md · "
            "docs/especificacao_crud_lista_gerenciavel.md (BR1/BR2 §5.1) · pyproject.toml [tool.ruff] · "
            "docs/papelaria_documentos.md (PDF1/PDF2) · docs/runbook_deploy_multicliente.md (DP1/DP2) · "
            "docs/licenciamento.md (LC1-LC5) · docs/especificacao_testes_manuais_qion.md §3.1 (CT1-CT4)"
        )
        return 1
    print("RESULTADO: tudo conforme ao padrão canônico do QiON. OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
