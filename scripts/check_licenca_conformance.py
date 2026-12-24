#!/usr/bin/env python3
"""
check_licenca_conformance.py — QiON Licenciamento Conformance Checker
Detects LC1 (arquivo de licença obrigatório ausente, LICENSE que não é a AGPL, ou licença citada no
REUSE.toml sem texto em LICENSES/).
Detects LC2 (arquivo rastreado que nenhuma anotação de REUSE.toml cobre; biblioteca de terceiros em
app/static/vendor/ só com anotação própria, nunca pela anotação geral "**").
Detects LC3 (script, folha de estilo ou fonte carregados de servidor externo em vez de app/static/vendor/).
Detects LC4 (nome QiON fixo ou arquivo do kit de marca em template, página estática ou sw.js).
Detects LC5 (nome QiON fixo em texto de app/**/*.py, fora o padrão de app/marca.py).
Reference: docs/licenciamento.md (a conferência completa da especificação REUSE é `reuse lint`).
Returns exit code 1 if any violations are found.

Usage: python scripts/check_licenca_conformance.py [--summary]
"""

import ast
import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent

violations: dict[str, list[tuple]] = defaultdict(list)

RULES = {
    "LC1": "LC1 — arquivo de licença obrigatório ausente ou texto de licença citada fora de LICENSES/",
    "LC2": "LC2 — arquivo rastreado sem licença declarada no REUSE.toml (em app/static/vendor/, anotação própria)",
    "LC3": "LC3 — recurso de terceiros carregado de servidor externo (CDN) em vez de app/static/vendor/",
    "LC4": "LC4 — nome QiON fixo ou arquivo do kit de marca em template ou sw.js (usar nome_sistema())",
    "LC5": "LC5 — nome QiON fixo em texto de app/**/*.py (usar app.marca)",
}


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def _reuse_anotacoes() -> list[dict]:
    try:
        dados = tomllib.loads((ROOT / "REUSE.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    return dados.get("annotations", [])


def _como_lista(valor) -> list[str]:
    if valor is None:
        return []
    return [valor] if isinstance(valor, str) else list(valor)


# ── LC1: arquivos de licença e textos em LICENSES/ ───────────────────────────

LC1_OBRIGATORIOS = (
    "LICENSE",
    "NOTICE",
    "REUSE.toml",
    "THIRD_PARTY_NOTICES.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
)
LC1_TITULO_AGPL = "GNU AFFERO GENERAL PUBLIC LICENSE"
LC1_SEPARADOR_SPDX_RE = re.compile(r"\bAND\b|\bOR\b|\bWITH\b|[()\s]+")


def check_lc1():
    for nome in LC1_OBRIGATORIOS:
        if not (ROOT / nome).is_file():
            add("LC1", ROOT / nome, 1, "arquivo obrigatório ausente")

    licenca = ROOT / "LICENSE"
    if licenca.is_file():
        linhas = [ln.strip() for ln in licenca.read_text(encoding="utf-8", errors="replace").splitlines()]
        primeira = next((ln for ln in linhas if ln), "")
        if primeira != LC1_TITULO_AGPL:
            add("LC1", licenca, 1, f"primeira linha deveria ser {LC1_TITULO_AGPL!r}, e é {primeira!r}")

    citadas: set[str] = set()
    for anotacao in _reuse_anotacoes():
        for expressao in _como_lista(anotacao.get("SPDX-License-Identifier")):
            citadas.update(t for t in LC1_SEPARADOR_SPDX_RE.split(expressao) if t)
    for ident in sorted(citadas):
        if not (ROOT / "LICENSES" / f"{ident}.txt").is_file():
            add("LC1", ROOT / "REUSE.toml", 1, f"licença {ident} sem LICENSES/{ident}.txt")


# ── LC2: todo arquivo rastreado coberto por uma anotação do REUSE.toml ───────
# `**` casa qualquer sequência (inclusive `/`); `*` casa qualquer sequência sem `/`.
# Item 18.15: em app/static/vendor/ só vale anotação cujo caminho começa ali; a geral "**" daria AGPL à biblioteca.

LC2_ISENTO_RE = re.compile(r"^(LICEN[CS]E|COPYING)([-.].*)?$")
LC2_TERCEIROS = "app/static/vendor/"


def _arquivos_rastreados() -> list[str]:
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=False)
    except OSError:
        return []
    if r.returncode != 0:
        return []
    return [p for p in r.stdout.decode("utf-8", errors="replace").split("\0") if p]


def _padrao_para_regex(padrao: str) -> re.Pattern:
    partes = re.split(r"(\*\*|\*)", padrao)
    regex = "".join(".*" if p == "**" else "[^/]*" if p == "*" else re.escape(p) for p in partes)
    return re.compile(regex)


def check_lc2():
    padroes = [(p, _padrao_para_regex(p)) for anotacao in _reuse_anotacoes() for p in _como_lista(anotacao.get("path"))]
    for caminho in _arquivos_rastreados():
        if caminho.startswith("LICENSES/") or LC2_ISENTO_RE.match(caminho.rsplit("/", 1)[-1]):
            continue
        terceiros = caminho.startswith(LC2_TERCEIROS)
        if not any(r.fullmatch(caminho) for p, r in padroes if not terceiros or p.startswith(LC2_TERCEIROS)):
            add("LC2", ROOT / caminho, 1, caminho)


# ── LC3: recurso de terceiros só de app/static/vendor/, nunca de CDN ─────────
# <a href> externo é navegação, não carga de recurso, e fica fora.

LC3_TAG_EXTERNA_RE = re.compile(
    r"<(?:script|link)\b[^>]*?(?<![\w-])(?:src|href)\s*=\s*[\"']?(?:https?:)?//", re.IGNORECASE
)
LC3_SW_LITERAL_RE = re.compile(r"[\"'`]https?://")
LC3_CSS_EXTERNO_RE = re.compile(r"(?:url\(\s*|@import\s+(?:url\(\s*)?)[\"']?(?:https?:)?//", re.IGNORECASE)


def _ler(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def check_lc3():
    static = ROOT / "app" / "static"
    htmls = sorted({*(ROOT / "app" / "templates").rglob("*.html"), *static.rglob("*.html")})
    for path in htmls:
        conteudo = _ler(path)
        linhas = conteudo.splitlines()
        for m in LC3_TAG_EXTERNA_RE.finditer(conteudo):
            lineno = conteudo.count("\n", 0, m.start()) + 1
            add("LC3", path, lineno, linhas[lineno - 1])

    sw = static / "js" / "sw.js"
    for lineno, line in enumerate(_ler(sw).splitlines(), start=1):
        if LC3_SW_LITERAL_RE.search(line):
            add("LC3", sw, lineno, line)

    for path in sorted(static.rglob("*.css")):
        for lineno, line in enumerate(_ler(path).splitlines(), start=1):
            if LC3_CSS_EXTERNO_RE.search(line):
                add("LC3", path, lineno, line)


# ── LC4: nome da marca configurável em templates, páginas estáticas e sw.js ──
# `QiON.` seguido de nome é o namespace do JavaScript (window.QiON), não exibição da marca.

LC4_NOME_RE = re.compile(r"\bQiON\b(?!\.\w)")
LC4_KIT_RE = re.compile(r"img/marca/qion-")
LC4_COMENTARIO_JINJA_RE = re.compile(r"\{#.*?#\}", re.DOTALL)


def _sem_comentarios_jinja(conteudo: str) -> str:
    return LC4_COMENTARIO_JINJA_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), conteudo)


def check_lc4():
    static = ROOT / "app" / "static"
    arquivos = {*(ROOT / "app" / "templates").rglob("*.html"), *static.rglob("*.html"), static / "js" / "sw.js"}
    for path in sorted(arquivos):
        for lineno, line in enumerate(_sem_comentarios_jinja(_ler(path)).splitlines(), start=1):
            if LC4_NOME_RE.search(line) or LC4_KIT_RE.search(line):
                add("LC4", path, lineno, line)


# ── LC5: nome da marca configurável nos textos do Python ─────────────────────
# Docstrings e comentários não aparecem para o usuário; app/marca.py guarda o nome padrão.

LC5_FONTE_DO_NOME = "app/marca.py"


def _docstrings(arvore: ast.AST) -> set[int]:
    ids = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and no.body:
            primeiro = no.body[0]
            if isinstance(primeiro, ast.Expr) and isinstance(primeiro.value, ast.Constant):
                ids.add(id(primeiro.value))
    return ids


def check_lc5():
    for path in sorted((ROOT / "app").rglob("*.py")):
        if path.relative_to(ROOT).as_posix() == LC5_FONTE_DO_NOME:
            continue
        conteudo = _ler(path)
        arvore = ast.parse(conteudo)
        docstrings = _docstrings(arvore)
        linhas = conteudo.splitlines()
        for no in ast.walk(arvore):
            if (
                isinstance(no, ast.Constant)
                and isinstance(no.value, str)
                and "QiON" in no.value
                and id(no) not in docstrings
            ):
                add("LC5", path, no.lineno, linhas[no.lineno - 1])


def main():
    summary_only = "--summary" in sys.argv

    check_lc1()
    check_lc2()
    check_lc3()
    check_lc4()
    check_lc5()

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade Licenciamento")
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
