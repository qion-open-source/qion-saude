#!/usr/bin/env python3
"""
Gerador do indice curto de regras canonicas do QiON (achado C-04).

Varre os 10 verificadores de dominio (scripts/check_*_conformance.py, exceto o
proprio amarrador check_conformance.py) e extrai, para cada regra realmente
definida (funcao `check_<codigo>()`), uma linha `codigo | dominio | frase |
verificador`. Nunca inventa descricao: quando nenhuma estrategia de extracao
encontra o texto real da regra no codigo-fonte, a linha usa o marcador
"descricao nao extraivel automaticamente -- revisar".

Estrategias de extracao tentadas em ordem de prioridade (a primeira que
encontrar o codigo vence, sem duplicar a regra na saida):
  1. dict literal `RULES`/`WARN_RULES` (ex.: check_ui_conformance.py,
     check_backend_conformance.py, check_html_conformance.py,
     check_pdf_conformance.py) -- descricao ja curada, "CODIGO -- frase".
  2. print() literal de main() que combina codigo e frase (ex.:
     check_python_conformance.py: `[NOK] A3 -- frase:`; check_js_conformance.py:
     `[A] frase (J1)`).
  3. docstring da funcao `check_<codigo>()`, quando a 1a linha comeca com o
     codigo (ex.: docstring iniciando em "CR1: onclick dentro de bloco search-bar...").
  4. comentario de bloco imediatamente acima de `def check_<codigo>...():`,
     quando nao ha docstring (ex.: `# -- H6b: status values ... ----`).

Uso:
    python scripts/gerar_indice_regras.py
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent

DOMINIOS = {
    "backend": "scripts/check_backend_conformance.py",
    "casos": "scripts/check_casos_conformance.py",
    "deploy": "scripts/check_deploy_conformance.py",
    "html": "scripts/check_html_conformance.py",
    "js": "scripts/check_js_conformance.py",
    "licenca": "scripts/check_licenca_conformance.py",
    "pdf": "scripts/check_pdf_conformance.py",
    "python": "scripts/check_python_conformance.py",
    "testes": "scripts/check_tests_conformance.py",
    "ui": "scripts/check_ui_conformance.py",
}

LINE_CAP = 80
_SEM_DESCRICAO = "descricao nao extraivel automaticamente -- revisar"

_DEF_RE = re.compile(r"^def (check_[a-z0-9_]+)\s*\(", re.MULTILINE)
_FUNCNAME_RE = re.compile(r"^check_([a-z]+)(\d+)([a-z]?)(?:_\w+)?$")
_CODE_PREFIX_RE = re.compile(r"^([A-Za-z]+\d+[a-z]?)")
_BORDER_CHARS = "─═-— \t"


def _code_from_funcname(name: str) -> str | None:
    m = _FUNCNAME_RE.match(name)
    if not m:
        return None
    letras, digitos, sufixo = m.groups()
    return f"{letras.upper()}{digitos}{sufixo}"


def _enumerate_check_function_codes(source: str) -> set[str]:
    codigos: set[str] = set()
    for m in _DEF_RE.finditer(source):
        codigo = _code_from_funcname(m.group(1))
        if codigo:
            codigos.add(codigo)
    return codigos


def _strip_code_prefix(texto: str, codigo: str) -> str:
    m = re.match(rf"^{re.escape(codigo)}\s*(?:--|—|-|:)\s*(.+)$", texto.strip())
    return m.group(1).strip() if m else texto.strip()


def _extract_dict_descriptions(source: str) -> dict[str, str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    saida: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id in ("RULES", "WARN_RULES") for t in node.targets):
            continue
        if not isinstance(node.value, ast.Dict):
            continue
        for chave, valor in zip(node.value.keys, node.value.values, strict=True):
            if not (isinstance(chave, ast.Constant) and isinstance(chave.value, str)):
                continue
            if not (isinstance(valor, ast.Constant) and isinstance(valor.value, str)):
                continue
            m = _CODE_PREFIX_RE.match(chave.value)
            if not m:
                continue
            codigo = m.group(1)
            saida.setdefault(codigo, _strip_code_prefix(valor.value, codigo))
    return saida


_PY_PRINT_RE = re.compile(r"\[NOK\]\s+(?P<codigo>[A-Z]+\d+[a-z]?)\s+--\s+(?P<desc>.+?):")
_JS_PRINT_RE = re.compile(r"\[.\]\s*(?P<desc>.+?)\s*\((?P<codigo>[A-Z]+\d+[a-z]?)\)")


def _extract_print_literal_descriptions(source: str) -> dict[str, str]:
    saida: dict[str, str] = {}
    for regex in (_PY_PRINT_RE, _JS_PRINT_RE):
        for m in regex.finditer(source):
            saida.setdefault(m.group("codigo"), m.group("desc").strip())
    return saida


def _extract_docstring_descriptions(tree: ast.AST) -> dict[str, str]:
    saida: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if not node.name.startswith("check_"):
            continue
        codigo = _code_from_funcname(node.name)
        if not codigo:
            continue
        doc = ast.get_docstring(node, clean=True)
        if not doc:
            continue
        primeira_linha = doc.strip().splitlines()[0].strip()
        m = re.match(rf"^{re.escape(codigo)}\s*(?::|--|—|-)\s*(.+)$", primeira_linha)
        if m:
            saida.setdefault(codigo, m.group(1).strip().rstrip("."))
    return saida


def _clean_comment_line(raw: str) -> str:
    s = raw.strip()
    if s.startswith("#"):
        s = s[1:]
    return s.strip(_BORDER_CHARS)


def _desc_from_comment(s: str, codigo: str) -> str | None:
    m = re.match(rf"^{re.escape(codigo)}\s*[:\-—]\s*(.+)$", s)
    if m:
        return m.group(1).strip().rstrip(".")
    sem_indice = re.sub(r"^[A-Z]\.\s*", "", s)
    m = re.match(rf"^(.+?)\s*\({re.escape(codigo)}\)\s*$", sem_indice)
    if m and m.group(1):
        return m.group(1).strip()
    return None


def _extract_header_comment_descriptions(source: str) -> dict[str, str]:
    linhas = source.splitlines()
    def_re = re.compile(r"^def (check_[a-z0-9_]+)\s*\(")
    saida: dict[str, str] = {}
    for i, linha in enumerate(linhas):
        m = def_re.match(linha)
        if not m:
            continue
        codigo = _code_from_funcname(m.group(1))
        if not codigo:
            continue
        j = i - 1
        comentarios: list[str] = []
        while j >= 0 and linhas[j].strip().startswith("#"):
            comentarios.append(linhas[j])
            j -= 1
        comentarios.reverse()
        for raw in comentarios:
            desc = _desc_from_comment(_clean_comment_line(raw), codigo)
            if desc:
                saida.setdefault(codigo, desc)
                break
    return saida


def extract_file_rules(path: Path) -> dict[str, str]:
    """Extrai {codigo: descricao} de um verificador de dominio, sem inventar texto."""
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        tree = ast.parse("")

    encontrado: dict[str, str] = {}
    for extrator in (_extract_dict_descriptions, _extract_print_literal_descriptions):
        for codigo, desc in extrator(source).items():
            encontrado.setdefault(codigo, desc)
    for codigo, desc in _extract_docstring_descriptions(tree).items():
        encontrado.setdefault(codigo, desc)
    for codigo, desc in _extract_header_comment_descriptions(source).items():
        encontrado.setdefault(codigo, desc)

    codigos = _enumerate_check_function_codes(source) | set(encontrado)
    return {codigo: encontrado.get(codigo, _SEM_DESCRICAO) for codigo in codigos}


def _code_sort_key(codigo: str):
    m = _FUNCNAME_RE.match(f"check_{codigo.lower()}")
    if not m:
        return (codigo, 0, "")
    letras, digitos, sufixo = m.groups()
    return (letras, int(digitos), sufixo)


def gerar_linhas() -> list[str]:
    entradas: list[tuple[str, str, str, str]] = []
    for dominio, rel in DOMINIOS.items():
        path = REPO / rel
        if not path.exists():
            continue
        for codigo, desc in extract_file_rules(path).items():
            entradas.append((dominio, codigo, desc, rel))
    entradas.sort(key=lambda e: (e[0], _code_sort_key(e[1])))
    return [f"{codigo} | {dominio} | {desc} | {rel}" for dominio, codigo, desc, rel in entradas]


def main() -> int:
    linhas = gerar_linhas()
    for linha in linhas:
        print(linha)
    if len(linhas) > LINE_CAP:
        print(
            f"[gerar_indice_regras] AVISO: indice com {len(linhas)} linhas, acima do teto de ~{LINE_CAP}.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
