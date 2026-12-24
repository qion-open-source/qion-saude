#!/usr/bin/env python3
"""
check_pdf_conformance.py — QiON PDF/Papelaria Conformance Checker
Detects PDF1 (hex cru fora do :root em pdf.css) e PDF2 ({{ var | safe }} sem
escape em template WeasyPrint) violations.
Reference: docs/papelaria_documentos.md.
Returns exit code 1 if any violations are found.

Usage: python scripts/check_pdf_conformance.py [--summary]
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
PDF_CSS = ROOT / "app" / "static" / "css" / "pdf.css"
PDF_TEMPLATES = [
    ROOT / "app" / "templates" / "documentos" / "pdf.html",
    ROOT / "app" / "templates" / "pops" / "pdf.html",
    ROOT / "app" / "templates" / "partials" / "pdf" / "cabecalho.html",
]

violations: dict[str, list[tuple]] = defaultdict(list)


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []


# ── PDF1: hex cru fora do bloco :root em pdf.css ─────────────────────────────
# Tokens de papelaria (--pdf-*) vivem exclusivamente no :root; qualquer valor
# hex literal fora dele é drift — deveria referenciar um token existente ou
# ganhar um novo. Adicionar noqa: PDF1 na linha para exceções legítimas.

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
COMMENT_RE = re.compile(r"/\*.*?\*/")


def _root_block_range(lines: list[str]) -> tuple[int, int] | None:
    start = None
    depth = 0
    for i, line in enumerate(lines):
        if start is None:
            if re.search(r":root\s*\{", line):
                start = i
                depth = line.count("{") - line.count("}")
                if depth <= 0:
                    return (start, i)
            continue
        depth += line.count("{") - line.count("}")
        if depth <= 0:
            return (start, i)
    return None


def check_pdf1():
    lines = read_lines(PDF_CSS)
    root_range = _root_block_range(lines)
    for i, raw_line in enumerate(lines, 1):
        if root_range and root_range[0] + 1 <= i <= root_range[1] + 1:
            continue
        if "noqa: PDF1" in raw_line:
            continue
        line = COMMENT_RE.sub("", raw_line)
        if HEX_RE.search(line):
            add("PDF1", PDF_CSS, i, raw_line)


# ── PDF2: {{ var | safe }} sem escape em template WeasyPrint ────────────────
# Campos de usuário renderizados via `| safe` sem sanitização são vulneráveis
# a injeção de HTML no PDF gerado. Allowlist: variáveis pré-sanitizadas (nh3)
# ou pré-montadas por helper Python. Adicionar {# noqa: PDF2 #} na linha para
# exceções legítimas.

PDF2_RE = re.compile(r"\{\{-?\s*([\w][\w.]*)\s*\|\s*safe\s*-?\}\}")
PDF2_ALLOWLIST = {"cabecalho_logomarca", "conteudo_documento", "assinatura_imagem", "secao.conteudo_pop"}


def check_pdf2():
    for path in PDF_TEMPLATES:
        for i, line in enumerate(read_lines(path), 1):
            if "noqa: PDF2" in line:
                continue
            for m in PDF2_RE.finditer(line):
                if m.group(1) not in PDF2_ALLOWLIST:
                    add("PDF2", path, i, line)


def main():
    summary_only = "--summary" in sys.argv

    check_pdf1()
    check_pdf2()

    RULES = {
        "PDF1": "PDF1 -- Hex cru fora do bloco :root em pdf.css (usar variável --pdf-*)",
        "PDF2": (
            "PDF2 -- {{ var | safe }} sem escape em template WeasyPrint (usar allowlist de variáveis pré-sanitizadas)"
        ),
    }

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade PDF/Papelaria")
    print("=" * 72)
    for key, label in RULES.items():
        items = violations.get(key, [])
        count = len(items)
        total += count
        status = "OK  0" if count == 0 else f"NOK {count}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:20]:
                loc = f"{path}:{lineno}" if lineno else path
                print(f"    {loc}")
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
