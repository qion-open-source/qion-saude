#!/usr/bin/env python3
"""
Verificador de conformidade Python do QiON.

Duas responsabilidades:

1. Wrapper de `ruff check .` e de `ruff format --check .` -- as regras vivem em
   pyproject.toml [tool.ruff], não neste script. A saída e o código de saída do
   ruff são propagados como antes. O `ruff format --check .` não roda quando
   QION_RUFF_IGNORAR é válido (PostToolUse do Claude Code); o Stop, o pre-commit
   e a CI conferem o formatador (item 24.119).

2. Checagens custom de duplicação A3/A4 (família H18/BR10/BR11), sobre todo
   `app/**/*.py`, usando scripts/_dup_detect.py:
   - A3: função de nível de módulo (>=4 linhas, def + corpo, normalizado) idêntica
     entre 2+ arquivos distintos de `app/` EXCETO `app/repositories/` -- é a
     generalização de BR10 (que cobre só `app/services/*.py` raiz). Pares já
     cobertos por BR10 (ambos os membros em `app/services/` raiz) são deduplicados.
   - A4: string SQL (contém SELECT/INSERT/UPDATE/DELETE) passada a `.execute(...)`
     idêntica (texto-fonte normalizado) entre 2+ arquivos distintos de `app/` --
     generalização de BR11 (repositories-only). Pares já cobertos por BR11 (ambos
     em `app/repositories/`) são deduplicados. A4 NÃO é "proibir SQL fora de
     repositories" (isso é doutrina de code review) -- é só "não duplicar a mesma
     query"; SQL legítimo de submódulo que não duplica nada fica de fora.

   O texto original de A3/A4 não sobreviveu na análise de conformidade; esta é a
   interpretação aprovada (generalização de BR10/BR11) -- ver
   docs/padroes_canonicos.md § 12. Escape: `noqa: A3` / `noqa: A4` na linha.

Uso:
    python scripts/check_python_conformance.py
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _dup_detect  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
APP_DIR = REPO / "app"
REPOS_DIR = APP_DIR / "repositories"
SERVICES_DIR = APP_DIR / "services"
ROUTERS_DIR = APP_DIR / "routers"
WHATSAPP_DIR = APP_DIR / "whatsapp"  # submódulo tratado à parte (ver notas do projeto)
_UTF8_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}
# QION_RUFF_IGNORAR: regras que o hook PostToolUse do Claude Code desliga no meio de uma edição (item 17.32).
# Só códigos de regra separados por vírgula; qualquer outro valor é ignorado e o ruff confere tudo.
_RUFF_IGNORAR_RE = re.compile(r"[A-Z]+[0-9]+(,[A-Z]+[0-9]+)*")

A3_MIN_LINES = 4
A4_MIN_LEN = 40
# CR14: corpo (sem a linha `def`/decorators) de handler de rota IDÊNTICO entre 2+
# routers. Compara só o corpo -- ao contrário de A3 -- porque nessa família o que
# varia por domínio é justamente o NOME do handler (post_importar_modelos_analisar
# vs. _categorias_analisar vs. post_importar_analisar), enquanto o encanamento HTTP
# é copiado literalmente. min_lines=4: o corpo do handler de importação/analisar tem
# 5 linhas normalizadas; o resíduo de 2 linhas após extrair o helper fica abaixo do
# piso e não re-dispara. Threshold maior (8) perderia a família inteira.
CR14_MIN_LINES = 4
_SQL_KW_RE = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", re.I)
# Handlers de rota (decorados @router.get/post/...) são camada HTTP -- duplicação
# entre eles é escopo de check_cr14() (abaixo), não de A3 (generalização de BR10,
# "lógica de negócio de service"). Sem essa exclusão, A3 veria a família de 7
# handlers de importação/analisar (6 routers: calendario/servicos/documentos/
# prontuarios/financeiro/pops) e o par buscar_modelos de documentos/prontuarios --
# hoje ambos já unificados atrás de helpers (app/routers/_importacao.py e
# _modelos.py), CR14 os pega se reaparecerem.
_ROUTE_DECOR_RE = re.compile(r"\.(get|post|put|patch|delete|head|options|api_route|websocket)\(")


def _app_py_files() -> list[Path]:
    return sorted(p for p in APP_DIR.rglob("*.py") if "__pycache__" not in p.parts)


def _is_route_handler(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(_ROUTE_DECOR_RE.search(ast.unparse(d)) for d in node.decorator_list)


def _module_functions(path: Path) -> list[_dup_detect.Block]:
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return []
    lines = src.splitlines()
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and not _is_route_handler(node):
            seg = tuple(lines[node.lineno - 1 : node.end_lineno])
            out.append(_dup_detect.Block(path=path, name=node.name, lineno=node.lineno, lines=seg))
    return out


def _route_handler_bodies(path: Path) -> list[_dup_detect.Block]:
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return []
    lines = src.splitlines()
    out = []
    for node in tree.body:
        if not (isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _is_route_handler(node)):
            continue
        full = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        if "noqa: CR14" in full:
            continue
        body = tuple(lines[node.body[0].lineno - 1 : node.end_lineno])
        out.append(_dup_detect.Block(path=path, name=node.name, lineno=node.lineno, lines=body))
    return out


def check_cr14() -> list[str]:
    # Escopo: só handlers de rota de app/routers/*.py (camada HTTP). Não varre
    # app/repositories/ nem app/whatsapp/ (mesma exclusão de A3/A4). Padrão de
    # cauda BR9 (`if _aviso_periodo: aplicar_toast(...)`) não vira falso positivo:
    # a comparação é do corpo INTEIRO do handler, então a cauda só agrupa se dois
    # handlers forem idênticos por completo -- e aí é duplicação CR14 real, não a
    # convenção BR9. Escape: comentário noqa (dois-pontos) CR14 em qualquer linha do handler.
    blocks: list[_dup_detect.Block] = []
    for path in sorted(ROUTERS_DIR.glob("*.py")):
        blocks.extend(_route_handler_bodies(path))
    viols = []
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=CR14_MIN_LINES):
        names = sorted({m.name for m in grp.members})
        rotulo = names[0] if len(names) == 1 else "/".join(names)
        locs = " == ".join(f"{Path(m.path).relative_to(REPO).as_posix()}:{m.lineno}" for m in grp.members)
        viols.append(f"  corpo de handler '{rotulo}' duplicado (CR14): {locs}")
    return viols


def _execute_sql_literals(path: Path):
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return
    src_lines = src.splitlines()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute"):
            continue
        if not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            pass
        elif isinstance(arg, ast.JoinedStr):
            pass
        else:
            continue
        seg = ast.get_source_segment(src, arg)
        if not seg or not _SQL_KW_RE.search(seg):
            continue
        line = src_lines[arg.lineno - 1] if arg.lineno - 1 < len(src_lines) else ""
        yield _dup_detect.normalize_line(seg), arg.lineno, line


def check_a3() -> list[str]:
    blocks = []
    for path in _app_py_files():
        if REPOS_DIR in path.parents or WHATSAPP_DIR in path.parents:
            continue
        for b in _module_functions(path):
            if "noqa: A3" not in "\n".join(b.lines):
                blocks.append(b)
    viols = []
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=A3_MIN_LINES):
        if all(SERVICES_DIR == Path(m.path).parent for m in grp.members):
            continue  # já coberto por BR10 (check_backend_conformance.py)
        first = grp.members[0]
        locs = " == ".join(f"{Path(m.path).relative_to(REPO).as_posix()}:{m.lineno}" for m in grp.members)
        viols.append(f"  função '{first.name}' duplicada (A3): {locs}")
    return viols


def check_a4() -> list[str]:
    blocks = []
    for path in _app_py_files():
        if WHATSAPP_DIR in path.parents:
            continue  # submódulo tratado à parte -- SQL próprio, não é "duplicar"
        for norm, lineno, line in _execute_sql_literals(path):
            if len(norm) >= A4_MIN_LEN and "noqa: A4" not in line:
                blocks.append(_dup_detect.Block(path=path, name=norm[:70], lineno=lineno, lines=(norm,)))
    viols = []
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=1):
        if all(REPOS_DIR == Path(m.path).parent for m in grp.members):
            continue  # já coberto por BR11 (check_backend_conformance.py)
        first = grp.members[0]
        locs = " == ".join(f"{Path(m.path).relative_to(REPO).as_posix()}:{m.lineno}" for m in grp.members)
        viols.append(f"  query SQL duplicada (A4): {first.name}\n      {locs}")
    return viols


def _ruff_ignorar() -> list[str]:
    valor = os.environ.get("QION_RUFF_IGNORAR", "")
    return ["--ignore", valor] if _RUFF_IGNORAR_RE.fullmatch(valor) else []


def main() -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "check", ".", *_ruff_ignorar()],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_UTF8_ENV,
    )
    if proc.stdout:
        print(proc.stdout.rstrip())
    if proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr)

    # Formatador (item 24.119): fica fora do PostToolUse (QION_RUFF_IGNORAR válido), como o F401/F821 do item 17.32.
    formato = None
    if not _ruff_ignorar():
        formato = subprocess.run(
            [sys.executable, "-m", "ruff", "format", "--check", "--output-format", "concise", "."],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=_UTF8_ENV,
        )
        if formato.returncode != 0:
            print("\n[NOK] FORMATO -- arquivo fora do ruff format (rode ruff format nos arquivos listados):")
            print(((formato.stdout or "") + (formato.stderr or "")).rstrip())

    a3 = check_a3()
    a4 = check_a4()
    cr14 = check_cr14()
    if a3:
        print("\n[NOK] A3 -- função de negócio duplicada fora de app/repositories/ (extrair p/ módulo comum):")
        for v in a3:
            print(v)
    if a4:
        print("\n[NOK] A4 -- query SQL duplicada entre arquivos de app/ (chamar a função de repositório existente):")
        for v in a4:
            print(v)
    if cr14:
        print("\n[NOK] CR14 -- corpo de handler de rota duplicado entre routers (extrair helper compartilhado):")
        for v in cr14:
            print(v)

    rc = proc.returncode
    if a3 or a4 or cr14 or (formato is not None and formato.returncode != 0):
        rc = 1
    if not a3 and not a4 and not cr14 and proc.returncode == 0:
        print("A3/A4/CR14 -- OK  0")
    return rc


if __name__ == "__main__":
    sys.exit(main())
