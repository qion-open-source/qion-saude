#!/usr/bin/env python3
"""
check_ui_conformance.py — QiON UI Conformance Checker
Detects violations of R1-R9 per docs/design_system.md.
Returns exit code 1 if any violations are found.

Usage: python scripts/check_ui_conformance.py [--summary]
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _dup_detect  # noqa: E402

ROOT = Path(__file__).parent.parent
TEMPLATES = ROOT / "app" / "templates"
CSS_DIR = ROOT / "app" / "static" / "css"
TOKENS = CSS_DIR / "tokens.css"

COMPONENT_CSS = [
    CSS_DIR / "components.css",
    CSS_DIR / "layout.css",
    CSS_DIR / "forms.css",
    CSS_DIR / "tables.css",
    CSS_DIR / "calendar.css",
    CSS_DIR / "utilities.css",
    CSS_DIR / "mensageria.css",
    CSS_DIR / "mensageria-chat.css",
    CSS_DIR / "wapp-drawer.css",
    CSS_DIR / "galeria-viewer.css",
]

# Arquivos de CSS de componente/página que entraram no escopo de R1–R9 na Onda 1
# pós-roteiro. R1 (hex/rgb cru) e as demais regras são bloqueantes normalmente;
# só R2 (valor rem/px cru de dimensão) entra como AVISO NÃO-BLOQUEANTE para
# estes — são 4 telas inteiras com ~55 ocorrências de espaçamento cru, mudança
# visual grande sem QA tela a tela, pendente de prompt de limpeza dedicado. Os
# 10 arquivos de COMPONENT_CSS acima continuam com R2 bloqueante.
COMPONENT_CSS_R2_WARN_ONLY = [
    CSS_DIR / "auth.css",
    CSS_DIR / "dashboard.css",
    CSS_DIR / "importacao.css",
    CSS_DIR / "sidebar.css",
]
COMPONENT_CSS += COMPONENT_CSS_R2_WARN_ONLY

# Folhas de impressão — explicitamente excluídas de R1–R9.
# Usam pt/mm/cm, hex crus, serifa e tokens próprios (ver docs/design_system.md § "Folha de Impressão").
PRINT_CSS = {
    CSS_DIR / "pdf.css",
}

# Auth standalone pages (do NOT extend base.html) -- generalizado para qualquer
# módulo, não só identity/ (ver docs/template_architecture.md § H9/H10).
AUTH_STANDALONE = [
    TEMPLATES / "identity" / "login.html",
    TEMPLATES / "identity" / "setup.html",
    TEMPLATES / "identity" / "aceitar_convite.html",
    TEMPLATES / "identity" / "recuperar_senha.html",
    TEMPLATES / "identity" / "redefinir_senha.html",
    TEMPLATES / "documentos" / "verificar.html",
    TEMPLATES / "sobre" / "index.html",
    TEMPLATES / "erro.html",
]

CANONICAL_BTN_VARIANTS = {
    "primary",
    "success",
    "danger",
    "secondary",
    "ghost",
    "sm",
    "lg",
    "block",
    "link",
}
# Defined components that use btn- prefix but are NOT rogue classes
BTN_EXCEPTIONS = {"pag", "fechar"}  # btn-pag (paginação), alert-btn-fechar

violations: dict[str, list[tuple]] = defaultdict(list)
# Avisos não-bloqueantes -- mesmo mecanismo de check_html_conformance.py/check_backend_conformance.py:
# impressos à parte, fora da soma que decide o exit code.
warnings: dict[str, list[tuple]] = defaultdict(list)


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def add_warning(rule: str, path: Path, lineno: int, line: str):
    warnings[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


# ── helpers ──────────────────────────────────────────────────────────────────


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []


def is_jinja_dynamic(line: str) -> bool:
    """True if the line contains a Jinja2 expression (dynamic server value)."""
    return "{{" in line or "{%" in line


def strip_jinja(line: str) -> str:
    """Remove Jinja2 blocks so we don't false-positive on their content."""
    return re.sub(r"\{\{.*?\}\}|\{%.*?%\}", "", line)


# ── R1: no :root outside tokens.css; no raw hex/rgb in non-token files ───────

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RGB_RE = re.compile(r"\b(rgba?|hsla?)\s*\(")


def check_r1():
    # :root blocks outside tokens.css
    for path in [*COMPONENT_CSS, *TEMPLATES.rglob("*.html")]:
        if not path.exists():
            continue
        for i, line in enumerate(read_lines(path), 1):
            if re.search(r"^\s*:root\s*\{", line):
                add("R1-root", path, i, line)

    # Raw hex/rgb in non-tokens CSS
    for path in COMPONENT_CSS:
        if not path.exists():
            continue
        for i, raw in enumerate(read_lines(path), 1):
            line = re.sub(r"/\*.*?\*/", "", raw)  # strip inline comments
            if line.strip().startswith("//"):
                continue
            if HEX_RE.search(line):
                add("R1-hex-css", path, i, raw)
            elif RGB_RE.search(line):
                add("R1-rgb-css", path, i, raw)

    # Raw hex/rgb in HTML templates
    for path in TEMPLATES.rglob("*.html"):
        in_style_block = False
        for i, raw in enumerate(read_lines(path), 1):
            stripped = raw.strip()
            if re.search(r"<style\b", raw, re.I):
                in_style_block = True
            if re.search(r"</style>", raw, re.I):
                in_style_block = False

            # Skip pure HTML comments
            if stripped.startswith("<!--") and stripped.endswith("-->"):
                continue

            line_no_jinja = strip_jinja(raw)

            if in_style_block or 'style="' in raw or "style='" in raw:
                if HEX_RE.search(line_no_jinja):
                    add("R1-hex-tpl", path, i, raw)
                elif RGB_RE.search(line_no_jinja):
                    add("R1-rgb-tpl", path, i, raw)


# ── R2: raw rem/px dimension values in component/layout CSS ──────────────────

DIM_PROPS = (
    r"(font-size|margin(?:-(?:top|bottom|left|right))?|padding(?:-(?:top|bottom|left|right))?|"
    r"gap|row-gap|column-gap|border-radius|height|width|min-width|max-width|min-height|line-height)"
)
DIM_RE = re.compile(rf"{DIM_PROPS}\s*:\s*[\d.]+\s*(rem|px)\b", re.I)


def check_r2():
    for path in COMPONENT_CSS:
        if not path.exists():
            continue
        warn_only = path in COMPONENT_CSS_R2_WARN_ONLY
        for i, raw in enumerate(read_lines(path), 1):
            if "noqa: R2" in raw:
                continue
            line = re.sub(r"/\*.*?\*/", "", raw)
            if re.search(r"^\s*@(media|keyframes)\b", line):
                continue  # media queries may legitimately use px breakpoints
            if DIM_RE.search(line):
                if warn_only:
                    add_warning("R2-onda1", path, i, raw)
                else:
                    add("R2", path, i, raw)


# ── R3: <style> blocks in templates ──────────────────────────────────────────

STYLE_TAG_RE = re.compile(r"<style\b", re.I)


def check_r3():
    for path in TEMPLATES.rglob("*.html"):
        for i, line in enumerate(read_lines(path), 1):
            if STYLE_TAG_RE.search(line):
                add("R3", path, i, line)


# ── R4: rogue btn-* classes (anything beyond canonical set) ──────────────────

# Only match within class="..." attribute values (not id=, not JS references)
CLASS_ATTR_RE = re.compile(r'\bclass="([^"]*)"')
BTN_IN_CLASS_RE = re.compile(r"\bbtn-([a-z][a-z0-9-]*)\b")
BTN_CSS_RE = re.compile(r"(?<![a-z#])\.btn-([a-z][a-z0-9-]*)\b")


def check_r4():
    for path in TEMPLATES.rglob("*.html"):
        in_script = False
        for i, line in enumerate(read_lines(path), 1):
            if re.search(r"<script\b", line, re.I):
                in_script = True
            if re.search(r"</script>", line, re.I):
                in_script = False
            if in_script:
                continue
            for cm in CLASS_ATTR_RE.finditer(line):
                classes = cm.group(1)
                for m in BTN_IN_CLASS_RE.finditer(classes):
                    variant = m.group(1)
                    if variant not in CANONICAL_BTN_VARIANTS and variant not in BTN_EXCEPTIONS:
                        add("R4", path, i, line)
                        break

    # Also check CSS for rogue .btn-* selectors (excluding exceptions)
    for path in COMPONENT_CSS:
        if not path.exists():
            continue
        for i, line in enumerate(read_lines(path), 1):
            for m in BTN_CSS_RE.finditer(line):
                variant = m.group(1)
                if variant not in CANONICAL_BTN_VARIANTS and variant not in BTN_EXCEPTIONS:
                    add("R4-css", path, i, line)
                    break


# ── R5: <form style="display:inline"> near .btn ──────────────────────────────

FORM_INLINE_RE = re.compile(r'<form\b[^>]*style="[^"]*display\s*:\s*inline', re.I)


def check_r5():
    for path in TEMPLATES.rglob("*.html"):
        for i, line in enumerate(read_lines(path), 1):
            if FORM_INLINE_RE.search(line):
                add("R5", path, i, line)


# ── R6: static style="" (no Jinja expression inside) in templates ─────────────

STYLE_ATTR_RE = re.compile(r'\bstyle="([^"]*)"')


def check_r6():
    for path in TEMPLATES.rglob("*.html"):
        in_script = False
        for i, raw in enumerate(read_lines(path), 1):
            if re.search(r"<script\b", raw, re.I):
                in_script = True
            if re.search(r"</script>", raw, re.I):
                in_script = False
            if in_script:
                continue  # skip JS string literals
            for m in STYLE_ATTR_RE.finditer(raw):
                value = m.group(1)
                # Dynamic: contains Jinja expression
                if "{{" in value or "{%" in value:
                    continue
                add("R6", path, i, raw)
                break  # one violation per line is enough


# ── R7: button order in action groups (heuristic check) ─────────────────────
# We check that .page-actions /.form-actions /.modal-actions don't start with btn-primary.


def check_r7():
    for path in TEMPLATES.rglob("*.html"):
        lines = read_lines(path)
        text = "\n".join(lines)
        # Find page-actions / form-actions / modal-actions blocks and check if
        # the FIRST .btn inside them is btn-primary (wrong — primary should be last).
        for block_re in [
            r'class="page-actions"[^>]*>(.*?)</div>',
            r'class="form-actions"[^>]*>(.*?)</div>',
            r'class="modal-actions"[^>]*>(.*?)</div>',
        ]:
            for m in re.finditer(block_re, text, re.S | re.I):
                block = m.group(1)
                # Extract class lists in order
                btn_classes = re.findall(r'class="([^"]*btn[^"]*)"', block)
                if not btn_classes:
                    continue
                first_classes = btn_classes[0]
                if "btn-primary" in first_classes and len(btn_classes) > 1:
                    # Primary is first but there are more buttons — likely wrong order
                    start_line = text[: m.start()].count("\n") + 1
                    add("R7", path, start_line, f"btn-primary appears FIRST in action group: {block[:80].strip()!r}")


# ── R8: accessibility — focus-visible, aria-label on icon-only buttons ────────

ICON_ONLY_BTN_RE = re.compile(
    r'<(?:button|a)\b[^>]*class="[^"]*btn[^"]*"[^>]*>\s*<i\b[^>]*/?>?\s*</(?:button|a)>',
    re.I | re.S,
)
ARIA_LABEL_RE = re.compile(r"\baria-label\s*=", re.I)


def check_r8_aria():
    for path in TEMPLATES.rglob("*.html"):
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        for m in ICON_ONLY_BTN_RE.finditer(text):
            snippet = m.group(0)
            if not ARIA_LABEL_RE.search(snippet):
                lineno = text[: m.start()].count("\n") + 1
                add("R8-aria", path, lineno, snippet[:120].replace("\n", " "))


def check_r8_focus():
    """Check that each interactive CSS selector has a :focus-visible rule nearby."""
    # Light heuristic: check component/layout CSS for interactive selectors
    # without a corresponding :focus-visible rule in the same file.
    focus_selectors = set()
    for path in COMPONENT_CSS:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r":focus-visible\b", text):
            # Grab the selector to the left of :focus-visible
            before = text[: m.start()].rsplit("\n", 2)[-1]
            focus_selectors.add(before.strip())
    # (Informational: report which CSS files define :focus-visible)
    return focus_selectors


# ── GF1: forms.css deve incluir input[type="search"] no seletor global ───────

SEARCH_SELECTOR_RE = re.compile(r'input\[type=["\']search["\']\]', re.I)


def check_gf1():
    path = CSS_DIR / "forms.css"
    if not path.exists():
        return
    for raw in read_lines(path):
        line = re.sub(r"/\*.*?\*/", "", raw)
        if SEARCH_SELECTOR_RE.search(line):
            return  # encontrado — OK
    add("GF1-search-input-ausente", path, 0, "input[type='search'] ausente no seletor global de inputs (forms.css)")


# ── R9: tokens.css + components.css loaded in auth standalone pages ───────────


def check_r9():
    for path in AUTH_STANDALONE:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if "tokens.css" not in text:
            add("R9", path, 0, "tokens.css not loaded")
        if "components.css" not in text:
            add("R9", path, 0, "components.css not loaded")


# ── R13 / R14: conjunto de propriedades CSS duplicado ───────────────────────
# R13 (vinculante): regra CSS inteira (conjunto de >=4 propriedades) idêntica entre
#   2+ ARQUIVOS .css distintos -- duplicação real a extrair p/ classe utilitária.
# R14 (AVISO não-bloqueante): mesmo conjunto de >=4 propriedades em 2+ SELETORES
#   distintos (mesmo arquivo conta) -- sinal mais fraco de "deveria ser utilitário";
#   corrigir exige julgamento de design (mesma razão de H16/BR6/BR9).
# Escopo: CSS_DIR/*.css menos tokens.css (fonte de tokens, não é componente),
#   pdf.css (folha de impressão, já fora de R1-R9) e offline.css -- este último é
#   usado SÓ por app/static/offline.html, o fallback standalone do service worker
#   (sw.js cache.addAll), um HTML 100% autocontido fora do Jinja/base.html; o reset
#   `*{box-sizing;margin;padding}` que ele compartilha com sidebar.css é duplicação
#   arquitetural intencional, não bug (mesmo espírito de BR1_EXEMPT_COLS).
# Limiar >=4 props: abaixo disso é colisão de idioma CSS genérico
#   (display:flex; gap; align-items) -- ruído, não duplicação a corrigir.
# Escape hatch: /* noqa: R13 */ ou /* noqa: R14 */ em qualquer linha da regra.

R13_R14_EXEMPT = {"tokens.css", "pdf.css", "offline.css"}
R13_MIN_PROPS = 4


def _r13_r14_css_files() -> list[Path]:
    return sorted(p for p in CSS_DIR.glob("*.css") if p.name not in R13_R14_EXEMPT)


def _blank_css_comments(text: str) -> str:
    # Substitui cada comentário por espaços do mesmo tamanho (preserva offsets/linhas
    # para que a detecção de `noqa` possa fatiar o texto ORIGINAL nos mesmos índices).
    return re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def _parse_decls(body: str) -> list[str]:
    out = []
    for part in body.split(";"):
        if ":" not in part or not part.strip():
            continue
        prop, _, val = part.partition(":")
        out.append(f"{' '.join(prop.split()).lower()}: {' '.join(val.split())}")
    return out


def _parse_css_rules(original: str) -> list[tuple[str, int, list[str], str]]:
    """(seletor, lineno, [decls normalizadas], texto_bruto_da_regra) por regra.
    Regras dentro de @media/@supports entram; o prelúdio da at-rule é ignorado.
    CSS vanilla, sem aninhamento de regra dentro de regra (premissa do projeto)."""
    text = _blank_css_comments(original)
    rules: list[tuple[str, int, list[str], str]] = []
    stack: list[tuple[str, int, int] | None] = []
    seg_start = 0
    for i, ch in enumerate(text):
        if ch == "{":
            seg = text[seg_start:i]
            sel = seg.strip()
            sel_start = seg_start + (len(seg) - len(seg.lstrip()))
            if sel.startswith("@"):
                stack.append(None)
            else:
                stack.append((sel, sel_start, i + 1))
            seg_start = i + 1
        elif ch == "}":
            frame = stack.pop() if stack else None
            if frame is not None:
                sel, sel_start, body_start = frame
                decls = _parse_decls(text[body_start:i])
                if decls:
                    lineno = text.count("\n", 0, sel_start) + 1
                    rules.append((sel, lineno, decls, original[sel_start : i + 1]))
            seg_start = i + 1
    return rules


def _r13_r14_rules():
    for path in _r13_r14_css_files():
        try:
            original = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for sel, lineno, decls, raw in _parse_css_rules(original):
            if len(decls) >= R13_MIN_PROPS:
                yield path, sel, lineno, decls, raw


def check_r13():
    blocks = []
    for path, sel, lineno, decls, raw in _r13_r14_rules():
        if "noqa: R13" in raw:
            continue
        blocks.append(_dup_detect.Block(path=path, name=sel, lineno=lineno, lines=tuple(sorted(decls))))
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=R13_MIN_PROPS):
        locs = " == ".join(f"{Path(m.path).name}:{m.lineno} {{{m.name}}}" for m in grp.members)
        first = grp.members[0]
        add("R13", Path(first.path), first.lineno, f"{len(first.lines)} props duplicadas entre arquivos: {locs}")


def check_r14():
    by_key: dict[tuple[str, ...], list[tuple[Path, int, str]]] = {}
    for path, sel, lineno, decls, raw in _r13_r14_rules():
        if "noqa: R14" in raw:
            continue
        by_key.setdefault(tuple(sorted(decls)), []).append((path, lineno, sel))
    for key, occ in sorted(by_key.items()):
        if len({s for _, _, s in occ}) < 2:
            continue
        locs = " == ".join(f"{p.name}:{ln} {{{s}}}" for p, ln, s in occ)
        p0, ln0, _ = occ[0]
        add_warning("R14", p0, ln0, f"{len(key)} props repetidas em {len(occ)} seletores: {locs}")


# ── Run all checks ────────────────────────────────────────────────────────────


def main():
    summary_only = "--summary" in sys.argv

    check_r1()
    check_r2()
    check_r3()
    check_r4()
    check_r5()
    check_r6()
    check_r7()
    check_r8_aria()
    check_r9()
    check_gf1()
    check_r13()
    check_r14()

    # ── Print report ──────────────────────────────────────────────────────────
    RULES = {
        "R1-root": "R1 — :root fora de tokens.css",
        "R1-hex-css": "R1 — Hex cru em CSS (não tokens.css)",
        "R1-rgb-css": "R1 — rgb()/rgba() cru em CSS",
        "R1-hex-tpl": "R1 — Hex cru em template HTML",
        "R1-rgb-tpl": "R1 — rgb()/rgba() cru em template HTML",
        "R2": "R2 — Valor rem/px cru em CSS de componente/layout",
        "R3": "R3 — <style> em template HTML",
        "R4": "R4 — Classe btn-* fora do conjunto canônico (em template)",
        "R4-css": "R4 — Seletor .btn-* fora do conjunto canônico (em CSS)",
        "R5": "R5 — <form style=display:inline> em grupo de ação",
        "R6": "R6 — style='' estático em template",
        "R7": "R7 — Ordem de botões: btn-primary primeiro no grupo",
        "R8-aria": "R8 — Botão só-ícone sem aria-label",
        "R9": "R9 — Auth standalone sem tokens.css/components.css",
        "R13": "R13 — conjunto de >=4 propriedades CSS idêntico entre 2+ arquivos .css",
        "GF1-search-input-ausente": "GF1 — input[type='search'] ausente no seletor global de forms.css",
    }

    # Avisos não-bloqueantes -- impressos à parte, fora da soma que decide o exit code.
    WARN_RULES = {
        "R14": "R14 — mesmo conjunto de >=4 propriedades CSS em 2+ seletores distintos (candidato a classe utilitária)",
        "R2-onda1": "R2 (Onda 1, aviso) — valor rem/px cru em auth/dashboard/importacao/sidebar.css",
    }

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade UI")
    print("=" * 72)
    for key, label in RULES.items():
        items = violations.get(key, [])
        count = len(items)
        total += count
        status = "OK  0" if count == 0 else f"NOK {count}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:30]:
                loc = f"{path}:{lineno}" if lineno else path
                print(f"    {loc}")
                print(f"      {snippet}")
            if len(items) > 30:
                print(f"    … +{len(items) - 30} more")

    warn_total = sum(len(warnings.get(k, [])) for k in WARN_RULES)
    print("\n" + "=" * 72)
    print("AVISOS (nao bloqueiam o build)")
    print("=" * 72)
    for key, label in WARN_RULES.items():
        items = warnings.get(key, [])
        status = "OK  0" if not items else f"-- {len(items)}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:30]:
                loc = f"{path}:{lineno}" if lineno else path
                print(f"    {loc}")
                print(f"      {snippet}")
            if len(items) > 30:
                print(f"    … +{len(items) - 30} more")

    print("\n" + "=" * 72)
    print(f"TOTAL: {total} violacao(oes) encontrada(s)  |  {warn_total} aviso(s) (nao bloqueiam)")
    print("=" * 72)

    return 1 if total > 0 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
