#!/usr/bin/env python3
"""
check_html_conformance.py -- QiON HTML/Template Conformance Checker
Detects violations of H1-H12 per docs/template_architecture.md.
Returns exit code 1 if any violations are found.

Usage: python scripts/check_html_conformance.py [--summary]
"""

import re
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _dup_detect  # noqa: E402

# Rótulos das regras usam '←'/acentos -- em terminal cp1252 (Windows standalone)
# o print quebra sem isto. Mesmo guard de check_js_conformance.py.
if sys.stdout.encoding and sys.stdout.encoding.lower() not in {"utf-8", "utf-8-sig"}:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent.parent
TEMPLATES = ROOT / "app" / "templates"
PARTIALS = TEMPLATES / "partials"

# Auth standalone pages (do NOT extend base.html -- documented exception to H1).
# Generalizado para qualquer módulo (não só identity/) — ver
# docs/template_architecture.md § H9/H10.
AUTH_STANDALONE = {
    TEMPLATES / "identity" / "login.html",
    TEMPLATES / "identity" / "setup.html",
    TEMPLATES / "identity" / "aceitar_convite.html",
    TEMPLATES / "identity" / "recuperar_senha.html",
    TEMPLATES / "identity" / "redefinir_senha.html",
    # Página de verificação pública de documentos (sem sessão) — standalone
    # porque não deve exibir a sidebar autenticada a um visitante externo.
    TEMPLATES / "documentos" / "verificar.html",
    # Página pública "Sobre" (avisos da licença, sem sessão) — standalone, sem a sidebar.
    TEMPLATES / "sobre" / "index.html",
    # Página de erro do sistema (app/erros.py) — standalone porque também é mostrada sem sessão.
    TEMPLATES / "erro.html",
    # PDF print template — standalone WeasyPrint document, not a UI page.
    # Exclusions: H1 (no base.html extends), H5 (script tag outside extra_scripts),
    #             H9 (favicon), H10 (cache-busting) -- ver WEASYPRINT_DOCS abaixo.
    # Still enforced: H6 (no raw date/number filters), H7 (lang attr, img alt),
    #                 H8 (non-canonical CSS classes form-label/form-control).
    # See docs/design_system.md § "Folha de Impressão".
    TEMPLATES / "documentos" / "pdf.html",
    TEMPLATES / "pops" / "pdf.html",
}

# Subconjunto de AUTH_STANDALONE que são documentos WeasyPrint, nunca abertos
# como aba de navegador -- únicos isentos de H9 (favicon) e H10 (cache-busting).
# Distinção explícita por identidade de arquivo, não por diretório pai: H9/H10
# se aplicam a QUALQUER página standalone renderizada em navegador, seja em
# identity/ ou em outro módulo (ex.: documentos/verificar.html).
WEASYPRINT_DOCS = {
    TEMPLATES / "documentos" / "pdf.html",
    TEMPLATES / "pops" / "pdf.html",
}

# base.html itself is not a page
BASE_HTML = TEMPLATES / "base.html"

# Partials com <tr> embutidos/somente-leitura -- sem fluxo de navegação editar->
# voltar-à-linha, então o contrato de âncora (L2, especificacao_crud_lista_
# gerenciavel.md §8) não se aplica.
L2_EXEMPT = {
    PARTIALS / "importacao" / "preview.html",
    PARTIALS / "importacao" / "resultado.html",
    PARTIALS / "importacao" / "tabela_erros.html",
    PARTIALS / "servicos" / "preview_importacao.html",
    PARTIALS / "servicos" / "resultado_importacao.html",
    PARTIALS / "pacientes" / "responsaveis.html",
    PARTIALS / "pacientes" / "anexos_paciente_tabela.html",
    PARTIALS / "atendimento" / "anexos_tabela.html",
    PARTIALS / "atendimento" / "servicos_tabela.html",
    PARTIALS / "atendimento" / "relatorio_lista.html",
    PARTIALS / "mensageria" / "audit_log_lista.html",
    PARTIALS / "mensageria" / "mensagens_recebidas_lista.html",
    PARTIALS / "mensageria" / "optin_lista.html",
    PARTIALS / "pacientes" / "perfil_clinico" / "agendamentos_lista.html",
    PARTIALS / "pacientes" / "perfil_clinico" / "arquivos_lista.html",
    PARTIALS / "pacientes" / "perfil_clinico" / "mensagens_lista.html",
    PARTIALS / "pacientes" / "perfil_clinico" / "documentos_lista.html",
    PARTIALS / "identity" / "auditoria" / "lista.html",
    PARTIALS / "implantacao" / "contagens_lote.html",
    PARTIALS / "implantacao" / "ocorrencias_agrupadas.html",
}

violations: dict[str, list[tuple]] = defaultdict(list)

# Avisos não-bloqueantes: mesmo formato de `violations`, mas impressos numa seção
# própria do relatório e EXCLUÍDOS da soma que decide o exit code (ver `main()`).
# Regime idêntico ao de J5/J6 em check_js_conformance.py. Introduzido no Prompt
# 3/7 para H16 (hx-indicator) -- ver docs/template_architecture.md § H16.
warnings: dict[str, list[tuple]] = defaultdict(list)


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def add_warning(rule: str, path: Path, lineno: int, line: str):
    warnings[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def read_lines(path: Path) -> list[str]:
    return read_text(path).splitlines()


def all_templates() -> list[Path]:
    return list(TEMPLATES.rglob("*.html"))


def page_templates() -> list[Path]:
    """Templates that are pages (not partials, not auth standalone, not base.html).
    Note: _linha.html files are HTMX row fragments outside partials/ -- flagged by H3, not H1.
    """
    return [
        p
        for p in all_templates()
        if not str(p).startswith(str(PARTIALS))
        and p not in AUTH_STANDALONE
        and p != BASE_HTML
        and not (p.name.startswith("_") and "linha" in p.name)
    ]


def partial_templates() -> list[Path]:
    return [p for p in all_templates() if str(p).startswith(str(PARTIALS))]


# ── H1: Every page extends base.html; content only in canonical blocks ─────────

CANONICAL_BLOCKS = {"title", "extra_head", "content", "extra_scripts"}
EXTENDS_RE = re.compile(r'\{%[-\s]*extends\s+"base\.html"\s*[-\s]*%\}')
BLOCK_DEF_RE = re.compile(r"\{%[-\s]*block\s+(\w+)\s*[-\s]*%\}")


def check_h1():
    for path in page_templates():
        text = read_text(path)
        if not EXTENDS_RE.search(text):
            add("H1-no-extends", path, 0, "Missing {% extends 'base.html' %}")
            continue
        # Check for non-canonical block names
        for m in BLOCK_DEF_RE.finditer(text):
            name = m.group(1)
            if name not in CANONICAL_BLOCKS:
                lineno = text[: m.start()].count("\n") + 1
                add("H1-bad-block", path, lineno, f"{{% block {name} %}}")


# ── H2: Partials must not extend base.html; no page used as HTMX fragment ──────


def check_h2():
    for path in partial_templates():
        text = read_text(path)
        if EXTENDS_RE.search(text):
            add("H2-partial-extends", path, 0, "Partial extends base.html -- must not")


# ── H3: Partial naming -- single consistent convention ──────────────────────────
# Convention: NO underscore prefix (25/26 current files); _paginacao.html is the outlier.
# Also flags _linha.html files that live OUTSIDE partials/ (wrong location).


def check_h3():
    # Underscore-prefixed files in partials/ (outlier: only _paginacao.html should not have _)
    for path in partial_templates():
        if path.name.startswith("_"):
            add(
                "H3-underscore-prefix",
                path,
                0,
                f"Partial uses _ prefix -- convention is no prefix (rename to {path.name[1:]})",
            )

    # _linha.html files outside partials/ (HTMX fragments not in canonical location)
    for path in all_templates():
        if (
            path.name.startswith("_")
            and "linha" in path.name
            and not str(path).startswith(str(PARTIALS))
            and path not in AUTH_STANDALONE
            and path != BASE_HTML
        ):
            add(
                "H3-linha-outside-partials",
                path,
                0,
                "HTMX row fragment (_linha.html) lives outside partials/<modulo>/ -- consider moving",
            )


# ── H4: Macros -- count and flag duplicated boilerplate ─────────────────────────

PAGE_HEADER_RE = re.compile(r'class="page-header"')
ATIVO_BADGE_RE = re.compile(r"badge-success.*badge-muted|badge-muted.*badge-success", re.S)
SEARCH_BAR_RE = re.compile(r'class="search-bar"')
MACRO_RE = re.compile(r"\{%[-\s]*macro\s+\w+")
IMPORT_MACRO_RE = re.compile(r'\{%[-\s]*import\s+"partials/_macros/')


def check_h4():
    macro_count = 0
    ph_count = 0
    badge_count = 0
    search_count = 0

    for path in all_templates():
        text = read_text(path)
        macro_count += len(MACRO_RE.findall(text))
        ph_count += len(PAGE_HEADER_RE.findall(text))
        badge_count += len(ATIVO_BADGE_RE.findall(text))
        search_count += len(SEARCH_BAR_RE.findall(text))

    if macro_count == 0:
        add(
            "H4-no-macros",
            BASE_HTML,
            0,
            f"0 macros Jinja2 -- {ph_count} page-headers, {badge_count} ativo-badges, "
            f"{search_count} search-bars repetidos (candidatos a macro)",
        )


# ── H5: No <style>/<script> loose in markup -- CSS via extra_head/files; JS via extra_scripts ──

STYLE_TAG_RE = re.compile(r"<style\b", re.I)
SCRIPT_TAG_RE = re.compile(r"<script\b", re.I)
ENDBLOCK_RE = re.compile(r"\{%[-\s]*endblock\b")
BLOCK_EXTRA_SCRIPTS_RE = re.compile(r"\{%[-\s]*block\s+extra_scripts\s*[-\s]*%\}")


def _in_extra_scripts_block(text: str, pos: int) -> bool:
    """Return True if byte position `pos` is inside {% block extra_scripts %}."""
    before = text[:pos]
    # Find last occurrence of block extra_scripts before pos
    last_open = -1
    for m in BLOCK_EXTRA_SCRIPTS_RE.finditer(before):
        last_open = m.start()
    if last_open == -1:
        return False
    # Count endblocks between last_open and pos
    endblocks_after = len(ENDBLOCK_RE.findall(before[last_open:]))
    return endblocks_after == 0  # still inside the block


def check_h5():
    for path in all_templates():
        if path == BASE_HTML:
            continue  # base.html owns the global scripts
        text = read_text(path)
        lines = text.splitlines()

        for i, raw in enumerate(lines, 1):
            # <style> is always wrong in templates
            if STYLE_TAG_RE.search(raw):
                add("H5-style", path, i, raw)

        # <script> must be in {% block extra_scripts %} or in auth standalone
        if path in AUTH_STANDALONE:
            continue  # auth standalone have their own scripts legitimately

        is_partial = str(path).startswith(str(PARTIALS))
        for m in SCRIPT_TAG_RE.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""

            if is_partial:
                add("H5-script-in-partial", path, lineno, line)
            elif not _in_extra_scripts_block(text, m.start()):
                add("H5-script-outside-extra-scripts", path, lineno, line)
            # else: correctly in extra_scripts ✓


# ── H6: Use Jinja2 filters -- flag raw date/number formatting in templates ───────

# Look for Python-style date/number formatting that should use filters
RAW_DATE_RE = re.compile(r"\|\s*strftime\b|\bstrftime\s*\(", re.I)
RAW_FORMAT_RE = re.compile(r'\|\s*format\s*\(\s*["\'][\d%]')


def check_h6():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for i, line in enumerate(lines, 1):
            if RAW_DATE_RE.search(line):
                add("H6-strftime", path, i, line)
            if RAW_FORMAT_RE.search(line):
                add("H6-raw-format", path, i, line)


# ── H6b: status values must use fmt_status filter ────────────────────────────
# Matches {{ expr.status }} rendered directly without fmt_status.
# (?<!-) excludes class-suffix uses like status-{{ ag.status }} (preceded by "-").
RAW_STATUS_RE = re.compile(r"(?<!-){{[^}]*\.status\s*}}")


def check_h6b():
    for path in all_templates():
        lines = read_text(path).splitlines()
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("{%") or stripped.startswith("{#"):
                continue
            if "noqa: H6b" in line:
                continue
            if RAW_STATUS_RE.search(line) and "fmt_status" not in line:
                add("H6b-raw-status", path, i, line)


# ── CR1: onclick dentro de search-bar (deve usar data-clear) ─────────────────
# ── CR2: input#busca (ou dentro de .search-bar) sem aria-label nem <label for>
# ── CR3: botão data-clear sem aria-label ────────────────────────────────────

SEARCH_BAR_BLOCK_RE = re.compile(
    r'class="[^"]*\bsearch-bar\b[^"]*".*?(?=class="[^"]*\bsearch-bar\b|$)',
    re.S,
)
ONCLICK_RE = re.compile(r"\bonclick\s*=", re.I)
DATA_CLEAR_RE = re.compile(r"\bdata-clear\b")
ARIA_LABEL_RE = re.compile(r"\baria-label\s*=", re.I)
LABEL_FOR_BUSCA_RE = re.compile(r'<label\b[^>]*\bfor\s*=\s*["\']busca["\']', re.I)
INPUT_BUSCA_RE = re.compile(r'<input\b[^>]*\bid\s*=\s*["\']busca["\']', re.I)


def check_cr1():
    """CR1: onclick dentro de bloco search-bar → deve usar data-clear."""
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        # Procura divs com classe search-bar linha a linha, rastreia abertura
        depth = 0
        in_search_bar = False
        for i, line in enumerate(lines, 1):
            if "noqa: CR1" in line:
                continue
            # detecta abertura de search-bar
            if re.search(r'class="[^"]*\bsearch-bar\b', line):
                in_search_bar = True
                depth = 0
            if in_search_bar:
                depth += line.count("<") - line.count("</")
                if ONCLICK_RE.search(line):
                    add("CR1-onclick-search-bar", path, i, line)
                if depth <= 0 and i > 1:
                    in_search_bar = False


def check_cr2():
    """CR2: input id="busca" dentro de search-bar sem aria-label nem <label for="busca">."""
    for path in all_templates():
        text = read_text(path)
        if 'id="busca"' not in text and "id='busca'" not in text:
            continue
        if "noqa: CR2" in text:
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines, 1):
            if not INPUT_BUSCA_RE.search(line):
                continue
            # Verifica se a linha do input tem aria-label
            if ARIA_LABEL_RE.search(line):
                continue
            # Verifica se em qualquer lugar do template há <label for="busca">
            if LABEL_FOR_BUSCA_RE.search(text):
                continue
            add("CR2-busca-sem-aria-label", path, i, line)


def check_cr3():
    """CR3: botão com data-clear sem aria-label."""
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for i, line in enumerate(lines, 1):
            if "noqa: CR3" in line:
                continue
            if DATA_CLEAR_RE.search(line) and not ARIA_LABEL_RE.search(line):
                add("CR3-data-clear-sem-aria-label", path, i, line)


# ── CR4: .search-bar deve conter só input#busca + indicador + Limpar ────────────
# Regra normativa (docs/design_system.md § "Barra de filtros"; especificacao_crud_lista_
# gerenciavel.md §7.1): 2+ controles de filtro exigem .filter-bar em form próprio.

SELECT_RE = re.compile(r"<select\b", re.I)
TEXTAREA_RE = re.compile(r"<textarea\b", re.I)
INPUT_DATE_RE = re.compile(r'<input\b[^>]*\btype\s*=\s*["\']date["\']', re.I)
INPUT_TAG_RE = re.compile(r"<input\b[^>]*>", re.I)
INPUT_CHECKBOX_RE = re.compile(r'\btype\s*=\s*["\']checkbox["\']', re.I)


def check_cr4():
    """CR4: dentro de .search-bar, só é permitido input#busca + indicador + Limpar."""
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        depth = 0
        in_search_bar = False
        non_checkbox_inputs = 0
        for i, line in enumerate(lines, 1):
            if "noqa: CR4" in line:
                continue
            if re.search(r'class="[^"]*\bsearch-bar\b', line):
                in_search_bar = True
                depth = 0
                non_checkbox_inputs = 0
            if in_search_bar:
                depth += line.count("<") - line.count("</")
                if SELECT_RE.search(line):
                    add("CR4-controles-extras-search-bar", path, i, line)
                if TEXTAREA_RE.search(line):
                    add("CR4-controles-extras-search-bar", path, i, line)
                if INPUT_DATE_RE.search(line):
                    add("CR4-controles-extras-search-bar", path, i, line)
                for m in INPUT_TAG_RE.finditer(line):
                    if not INPUT_CHECKBOX_RE.search(m.group(0)):
                        non_checkbox_inputs += 1
                        if non_checkbox_inputs > 1:
                            add("CR4-controles-extras-search-bar", path, i, line)
                if depth <= 0 and i > 1:
                    in_search_bar = False


# ── CR5: select dinâmico (loop Jinja) dentro de .filter-bar deve virar busca-por-digitação ─
# Regra normativa (docs/design_system.md § "Barra de filtros"): select cujas
# <option>s vêm de {% for %} sobre consulta ao banco não deve mais existir como
# <select> -- precisa ser migrado para o padrão de busca-por-digitação (typeahead).
# `data-tomselect` não é um escape hatch válido (a biblioteca TomSelect nunca
# existiu no projeto). Enum fixo definido
# em código (constante Python, não consulta ao banco) usa {# noqa: CR5 -- <motivo> #}
# como escape hatch e permanece como <select> nativo.

JINJA_FOR_RE = re.compile(r"\{%-?\s*for\b")
SELECT_CLOSE_RE = re.compile(r"</select\s*>", re.I)


def _check_cr5_select(path: Path, start_line: int, select_lines: list[str]):
    select_text = "\n".join(select_lines)
    if not JINJA_FOR_RE.search(select_text):
        return
    if "noqa: CR5" in select_text:
        return
    add("CR5-select-dinamico-sem-tomselect", path, start_line, select_lines[0])


def check_cr5():
    """CR5: select com opções via {% for %} dentro de .filter-bar vira busca-por-digitação (ou noqa: CR5)."""
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        depth = 0
        in_filter_bar = False
        in_select = False
        select_start = 0
        select_lines: list[str] = []
        for i, line in enumerate(lines, 1):
            if re.search(r'class="[^"]*\bfilter-bar\b', line):
                in_filter_bar = True
                depth = 0
            if in_filter_bar:
                depth += line.count("<") - line.count("</")
                if not in_select and SELECT_RE.search(line):
                    in_select = True
                    select_start = i
                    select_lines = []
                if in_select:
                    select_lines.append(line)
                    if SELECT_CLOSE_RE.search(line):
                        _check_cr5_select(path, select_start, select_lines)
                        in_select = False
                if depth <= 0 and i > 1:
                    in_filter_bar = False


# ── CR6: lista com paginação configurável — gatilho de filtro/busca/auto-refresh sem
# [name='page_size'] no hx-include ────────────────────────────────────────────────
# Toda lista com tamanho de página configurável (inclui partials/paginacao.html, direta
# ou via um nível de {% include %}) precisa que TODO gatilho de refazer a busca (campo de
# filtro/busca com hx-trigger="input changed..."/"change", ou <div> de auto-refresh
# hx-trigger="every ...") inclua [name='page_size'] no seu hx-include -- senão o valor de
# page_size escolhido pelo usuário é descartado silenciosamente a cada busca/filtro/
# refresh automático (volta ao padrão). Padrão canônico de correção:
# hx-include="{o que já tinha}, [name='page_size']" (ou, se o campo não tinha hx-include
# nenhum, hx-include="[name='page_size']"). Adicionar noqa: CR6 na linha para exceções
# legítimas (gatilho que comprovadamente não pode perder o page_size por outro motivo).

CR6_INCLUDE_RE = re.compile(r'\{%-?\s*include\s+"([^"]+)"\s*-?%\}')
CR6_TRIGGER_ELEMENT_RE = re.compile(r'<(?:input|select|div)\b[^>]*?hx-get="[^"]*"[^>]*?>', re.S)
CR6_TRIGGER_VAL_RE = re.compile(r'hx-trigger="(?:change|input changed[^"]*|every [^"]*)"')


def _cr6_inclui_paginacao_configuravel(path: Path) -> bool:
    texto = read_text(path)
    if 'include "partials/paginacao.html"' in texto:
        return True
    for incluido in CR6_INCLUDE_RE.findall(texto):
        sub = TEMPLATES / incluido
        if sub.exists() and 'include "partials/paginacao.html"' in read_text(sub):
            return True
    return False


def check_cr6():
    for path in all_templates():
        if not _cr6_inclui_paginacao_configuravel(path):
            continue
        texto = read_text(path)
        for m in CR6_TRIGGER_ELEMENT_RE.finditer(texto):
            bloco = m.group(0)
            if not CR6_TRIGGER_VAL_RE.search(bloco):
                continue
            if "noqa: CR6" in bloco:
                continue
            if "page_size" in bloco:
                continue
            lineno = texto[: m.start()].count("\n") + 1
            add("CR6-filtro-busca-sem-page-size-no-include", path, lineno, bloco.strip()[:120])


# ── CR7: hx-include (ou _pag_include) aponta para contêiner com 2+ campos do mesmo
# name (colisão) ──────────────────────────────────────────────────────────────────
# Quando hx-include (ou o `_pag_include` usado por partials/paginacao.html) referencia
# um seletor de ID cujo elemento contém 2+ campos com o MESMO atributo name=, o HTMX
# serializa AMBOS os valores na mesma query string; Starlette/FastAPI resolve parâmetros
# de query duplicados pegando o ÚLTIMO valor (não o primeiro), silenciosamente
# descartando/sobrescrevendo o campo real com o de um campo não relacionado que só
# reaproveita o mesmo name (ex.: sugestão de busca isolada com hx-include="this" e
# name="q", dentro do mesmo contêiner que o campo de busca real, também name="q").
# Regra normativa: docs/design_system.md § "colisão de name dentro de .filter-bar".
# Padrão de correção: enumerar explicitamente os seletores dos campos reais no lugar
# do seletor de contêiner (ver POPs, commit 2d74409, e financeiro/transacoes, commit
# 2c2720a). Escape hatch: {# noqa: CR7 -- <motivo> #} na mesma linha do hx-include/
# _pag_include.

HX_INCLUDE_ATTR_RE = re.compile(r'hx-include\s*=\s*"([^"]*)"')
PAG_INCLUDE_SET_RE = re.compile(r'\{%-?\s*set\s+_pag_include\s*=\s*"([^"]*)"\s*-?%\}')
# name= real de atributo HTML: não pode ser precedido por '[' nem por outro caractere
# de palavra -- exclui a sintaxe de seletor CSS [name='...'] usada dentro do PRÓPRIO
# valor de hx-include/data-clear (ela não é um atributo name= de elemento nenhum).
CR7_NAME_ATTR_RE = re.compile(r'(?<![\[\w])name\s*=\s*["\']([^"\']+)["\']')
CR7_CSS_NAME_SELECTOR_RE = re.compile(r'\[name\s*=\s*["\'][^"\']+["\']\]')
CR7_VOID_TAGS = {"input", "img", "br", "hr", "meta", "link"}


def _cr7_extract_block_by_id(text: str, elem_id: str) -> str | None:
    """Bloco HTML completo do elemento com o id dado (da tag de abertura até a tag
    de fechamento correspondente, balanceando profundidade -- mesmo princípio de
    _enclosing_block/H7). Elementos vazios (input etc.) retornam só a própria tag."""
    m = re.search(
        r'<([a-zA-Z][\w-]*)\b[^>]*\bid\s*=\s*["\']' + re.escape(elem_id) + r'["\'][^>]*>',
        text,
    )
    if not m:
        return None
    tag = m.group(1).lower()
    if tag in CR7_VOID_TAGS:
        return m.group(0)
    depth = 1
    combo_re = re.compile(r"<" + re.escape(tag) + r"\b|</" + re.escape(tag) + r"\s*>", re.I)
    for cm in combo_re.finditer(text, m.end()):
        if cm.group(0).startswith("</"):
            depth -= 1
            if depth == 0:
                return text[m.start() : cm.end()]
        else:
            depth += 1
    return text[m.start() :]


def _cr7_dupe_names(block: str) -> list[str]:
    cleaned = CR7_CSS_NAME_SELECTOR_RE.sub("", block)
    names = CR7_NAME_ATTR_RE.findall(cleaned)
    return sorted({n for n in names if names.count(n) > 1})


def check_cr7():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        candidatos = []
        for m in HX_INCLUDE_ATTR_RE.finditer(text):
            candidatos.append((m.start(), m.group(1)))
        for m in PAG_INCLUDE_SET_RE.finditer(text):
            candidatos.append((m.start(), m.group(1)))
        vistos = set()
        for start, valor in candidatos:
            lineno = text[:start].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "noqa: CR7" in line:
                continue
            for sel in (s.strip() for s in valor.split(",")):
                if not sel.startswith("#"):
                    continue
                elem_id = sel[1:]
                key = (str(path), elem_id)
                if key in vistos:
                    continue
                bloco = _cr7_extract_block_by_id(text, elem_id)
                if not bloco:
                    continue
                dupes = _cr7_dupe_names(bloco)
                if dupes:
                    vistos.add(key)
                    add(
                        "CR7-hx-include-colisao-name",
                        path,
                        lineno,
                        f"hx-include aponta para #{elem_id} com name= duplicado: {dupes}",
                    )


# ── CR8: data-clear com 2+ campos resolvidos, todos com guarda changed (sem fallback
# seguro) ───────────────────────────────────────────────────────────────────────────
# O hook compartilhado data-clear (app/static/js/modules/forms.js) redispara o HTMX a
# partir do primeiro campo (varrendo de trás para frente) cujo hx-trigger NÃO contenha
# "changed"; só cai no último campo se TODOS os campos do escopo tiverem a guarda. Nesse
# caso residual, a guarda interna do HTMX (compara valor atual x anterior) ainda pode
# descartar o disparo se o campo escolhido já estava no mesmo valor antes do clique --
# mesma classe de falha corrigida em POPs (commit c4b73ec), mas na causa raiz do
# ALGORITMO; esta regra cobre o caso em que a CONFIGURAÇÃO DO TEMPLATE não deixa
# nenhum campo sem guarda para o algoritmo escolher. Não se aplica a escopos de 1
# campo só (busca isolada): ali, se o campo já está vazio, não há nada para limpar --
# clique idempotente, não é bug. Regra normativa: especificacao_crud_lista_gerenciavel.md
# §10.1. Escape hatch: {# noqa: CR8 -- <motivo> #} na mesma linha do data-clear.

DATA_CLEAR_ATTR_RE = re.compile(r'data-clear\s*=\s*"([^"]*)"')
CR8_HX_TRIGGER_RE = re.compile(r'\bhx-trigger\s*=\s*["\']([^"\']*)["\']')
CR8_SELECTOR_NAME_RE = re.compile(r"input\[name=['\"]([^'\"]+)['\"]\]")


def _cr8_find_tag_by_id(text: str, elem_id: str) -> str | None:
    m = re.search(
        r'<[a-zA-Z][\w-]*\b[^>]*?\bid\s*=\s*["\']' + re.escape(elem_id) + r'["\'][^>]*?>',
        text,
        re.S,
    )
    return m.group(0) if m else None


def _cr8_find_tag_by_name(text: str, elem_name: str) -> str | None:
    m = re.search(
        r'<input\b[^>]*?\bname\s*=\s*["\']' + re.escape(elem_name) + r'["\'][^>]*?>',
        text,
        re.S,
    )
    return m.group(0) if m else None


def check_cr8():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in DATA_CLEAR_ATTR_RE.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "noqa: CR8" in line:
                continue
            seletores = [s.strip() for s in m.group(1).split(",") if s.strip()]
            resolvidos = []
            for sel in seletores:
                tag = None
                if sel.startswith("#"):
                    tag = _cr8_find_tag_by_id(text, sel[1:])
                else:
                    nm = CR8_SELECTOR_NAME_RE.match(sel)
                    if nm:
                        tag = _cr8_find_tag_by_name(text, nm.group(1))
                if tag is None:
                    continue
                trig_m = CR8_HX_TRIGGER_RE.search(tag)
                trig = trig_m.group(1) if trig_m else ""
                resolvidos.append(bool(re.search(r"\bchanged\b", trig)))
            if len(resolvidos) >= 2 and all(resolvidos):
                add("CR8-data-clear-todos-changed-guard", path, lineno, line.strip()[:120])


# ── CR9: ação de lista (busca/paginação/filtro) com hx-get sem hx-target ────────
# Todo elemento com hx-get= deve declarar hx-target= na mesma tag -- senão a
# resposta da busca/filtro/paginação é trocada no alvo implícito do HTMX (o
# próprio elemento que disparou, ou o innerHTML dele), quase nunca o container de
# resultados pretendido. Exceção: widgets que se autocarregam, cujo alvo implícito
# (o próprio elemento, via hx-swap sobre si) É o correto -- hx-trigger começando
# com `load`/`revealed`/`every` (carga lazy / polling) ou contendo `from:` (a
# carga é reativa a outro elemento, não uma ação de lista). Elemento com hx-get e
# SEM hx-trigger nenhum ainda exige hx-target: o gatilho implícito do HTMX é uma
# ação do próprio elemento (click/submit), não um autocarregamento. Regra
# normativa: especificacao_crud_lista_gerenciavel.md § 12. `noqa: CR9` na linha
# da tag (abertura, fechamento ou interior) suprime.

CR9_HX_GET_ELEMENT_RE = re.compile(r"<[a-zA-Z][\w-]*\b(?=[^>]*\bhx-get\s*=)(?![^>]*\bhx-target\s*=)[^>]*>", re.I)
CR9_TRIGGER_RE = re.compile(r'\bhx-trigger\s*=\s*"([^"]*)"', re.I)
CR9_AUTOLOAD_PREFIXES = ("load", "revealed", "every")


def check_cr9():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in CR9_HX_GET_ELEMENT_RE.finditer(text):
            tag = m.group(0)
            lineno = text[: m.start()].count("\n") + 1
            end_lineno = text[: m.end()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            end_line = lines[end_lineno - 1] if end_lineno <= len(lines) else ""
            if "noqa: CR9" in tag or "noqa: CR9" in line or "noqa: CR9" in end_line:
                continue
            trig_m = CR9_TRIGGER_RE.search(tag)
            if trig_m:
                trig = trig_m.group(1).strip()
                if "from:" in trig or trig.startswith(CR9_AUTOLOAD_PREFIXES):
                    continue
            add("CR9-hx-get-sem-target", path, lineno, line)


# ── H7: Structural accessibility ────────────────────────────────────────────────

LANG_ATTR_RE = re.compile(r"<html\b[^>]*\blang\s*=", re.I)
MULTI_H1_RE = re.compile(r"<h1\b", re.I)
IMG_NO_ALT_RE = re.compile(r"<img\b(?![^>]*\balt\s*=)[^>]*>", re.I | re.S)
LABEL_RE = re.compile(r"<label\b([^>]*)>", re.I)
FOR_ATTR_RE = re.compile(r"\bfor\s*=", re.I)
FORM_CTRL_RE = re.compile(r"<(input|select|textarea)\b([^>]*)>", re.I | re.S)
CTRL_ID_RE = re.compile(r'\bid\s*=\s*["\']([^"\']+)["\']', re.I)
CTRL_TYPE_RE = re.compile(r'\btype\s*=\s*["\']([^"\']+)["\']', re.I)
CTRL_ACCESSIBLE_NAME_RE = re.compile(r"\baria-label\s*=|\baria-labelledby\s*=|\btitle\s*=", re.I)
CTRL_PLACEHOLDER_RE = re.compile(r"\bplaceholder\s*=", re.I)
DIV_TAG_RE = re.compile(r"<div\b|</div>")


def _enclosing_block(text: str, start: int, max_len: int = 4000, start_depth: int = 1) -> str:
    """A partir de `start` (logo após o </label>), retorna o texto até o fechamento
    do <div> ancestral mais próximo (padrão <div class="form-group">...</div> usado
    em todo o projeto). Usado pela regra H7-label-no-for para localizar o campo de
    formulário real ao qual um <label> deveria estar associado.
    `start_depth` permite pedir o fechamento do div N níveis acima (ver H12:
    quando `start` está dentro de um <div class="field-clear-wrap"> que só
    envolve a própria tag <input>, start_depth=2 pula esse wrapper e alcança o
    <div class="form-group"> real, onde vivem o hidden companion e o botão)."""
    depth = start_depth
    limit = min(len(text), start + max_len)
    for m in DIV_TAG_RE.finditer(text, start, limit):
        if m.group(0) == "</div>":
            depth -= 1
            if depth == 0:
                return text[start : m.start()]
        else:
            depth += 1
    return text[start:limit]


def check_h7():
    # Check standalone pages for lang= attribute (pages that declare <!DOCTYPE html>)
    for path in all_templates():
        text = read_text(path)
        if "<!DOCTYPE html>" not in text and "<!doctype html>" not in text.lower():
            continue
        if not LANG_ATTR_RE.search(text):
            add("H7-no-lang", path, 0, "<html> missing lang attribute")

    # Multiple <h1> in a single page
    for path in page_templates():
        text = read_text(path)
        h1_matches = MULTI_H1_RE.findall(text)
        if len(h1_matches) > 1:
            add("H7-multi-h1", path, 0, f"{len(h1_matches)} <h1> elements found -- maximum 1 per page")

    # <img> without alt
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in IMG_NO_ALT_RE.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            add("H7-img-no-alt", path, lineno, line)

    # <label> sem for= associado a um campo de formulário real e endereçável.
    # Verifica o primeiro <input>/<select>/<textarea> dentro do bloco <div> mais
    # próximo que envolve o label (padrão <div class="form-group">...</div> usado
    # em todo o projeto). Ignora: hidden (não focável), radio/checkbox (padrão de
    # wrapper próprio -- cada item tem <label for=> individual, ou <label
    # class="radio-label"> que envolve o próprio input), campos com aria-label/
    # aria-labelledby/title já presentes, campos cujo id já tem um <label for="...">
    # em outro lugar do arquivo, e labels sem nenhum campo de formulário próximo
    # (labels de agrupamento visual puro).
    # Skip: chip-label (wraps its input), radio-label/form-check (radio/checkbox
    #        wrappers that contain their input), btn labels (file upload wrappers).
    # filter-label NAO esta na lista: axe/forms aceita placeholder como nome
    # acessivel de <input>, entao a checagem abaixo espelha isso via CTRL_PLACEHOLDER_RE.
    SKIP_LABEL_CLASSES = {"chip-label", "status-filtro-chip", "form-check", "radio-label"}
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in LABEL_RE.finditer(text):
            attrs = m.group(1)
            if FOR_ATTR_RE.search(attrs):
                continue
            # Skip btn wrappers (file upload pattern)
            if "btn" in attrs:
                continue
            classes = set(attrs.replace('"', "").replace("class=", "").split())
            if classes & SKIP_LABEL_CLASSES:
                continue
            block = _enclosing_block(text, m.end())
            ctrl = FORM_CTRL_RE.search(block)
            if not ctrl:
                continue  # nenhum campo de formulário no bloco -- label de agrupamento visual
            ctrl_tag, ctrl_attrs = ctrl.group(1).lower(), ctrl.group(2)
            type_m = CTRL_TYPE_RE.search(ctrl_attrs)
            ctrl_type = type_m.group(1).lower() if type_m else ("text" if ctrl_tag == "input" else ctrl_tag)
            if ctrl_type in ("hidden", "radio", "checkbox"):
                continue
            if CTRL_ACCESSIBLE_NAME_RE.search(ctrl_attrs):
                continue
            if ctrl_tag == "input" and CTRL_PLACEHOLDER_RE.search(ctrl_attrs):
                continue
            id_m = CTRL_ID_RE.search(ctrl_attrs)
            if id_m and re.search(r'<label\b[^>]*\bfor\s*=\s*["\']' + re.escape(id_m.group(1)) + r'["\']', text):
                continue
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            add("H7-label-no-for", path, lineno, line)


# ── H9: Favicon presence in standalone identity pages ───────────────────────────

FAVICON_RE = re.compile(r'<link\b[^>]*\brel\s*=\s*["\']icon["\']', re.I)


def check_h9():
    for path in AUTH_STANDALONE:
        if path in WEASYPRINT_DOCS:
            continue  # documentos WeasyPrint, nunca abertos como aba de navegador
        text = read_text(path)
        if not FAVICON_RE.search(text):
            add(
                "H9-no-favicon",
                path,
                0,
                '<head> sem <link rel="icon"> (ver docs/prompt_identidade_visual_qion.md)',
            )


# ── H10: Cache-busting on static CSS/JS references in self-contained <head> blocks ──

STATIC_ASSET_RE = re.compile(
    r'<(?:link\b[^>]*\bhref|script\b[^>]*\bsrc)\s*=\s*"(/static/(?:css|js)/[^"?]+\.(?:css|js))"',
    re.I,
)


def check_h10():
    # Any template can carry its own <link>/<script> -- not just base.html/auth
    # standalone, but also ordinary pages via {% block extra_head %}/{% block
    # extra_scripts %} (see docs/template_architecture.md § H10).
    # WeasyPrint documents are the only real exception (never opened as a browser tab).
    candidates = [p for p in all_templates() if p not in WEASYPRINT_DOCS]
    for path in candidates:
        text = read_text(path)
        lines = text.splitlines()
        for m in STATIC_ASSET_RE.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            add("H10-no-cache-bust", path, lineno, line)


# ── H11: Prevenção de duplo clique/duplo envio ──────────────────────────────────
# <button>/<form>/<select> com hx-post=/hx-put= na própria tag deve ter
# hx-disabled-elt= na mesma tag. Molde: IMG_NO_ALT_RE (H7) -- tag cujos atributos
# podem estar espalhados por várias linhas, testando ausência de um atributo dentro da tag.

HX_MUTATE_ELEMENT_RE = re.compile(
    r"<(?:button|form|select)\b(?=[^>]*\bhx-(?:post|put)\s*=)(?![^>]*\bhx-disabled-elt\s*=)[^>]*>",
    re.I,
)


def check_h11():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in HX_MUTATE_ELEMENT_RE.finditer(text):
            end_lineno = text[: m.end()].count("\n") + 1
            end_line = lines[end_lineno - 1] if end_lineno <= len(lines) else ""
            if "noqa: H11" in m.group(0) or "noqa: H11" in end_line:
                continue
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            add("H11-no-disabled-elt", path, lineno, line)


# ── H12: Campo de busca/autocomplete de seleção única deve ter botão de
# limpar embutido (ícone canônico fa-eraser) ──────────────────────────────
# Detecta <input type="text"|"search"> com id terminado em -busca ou em
# -busca-{{ ... }} (laço Jinja) cujo bloco envolvente (mesmo
# algoritmo de _enclosing_block/H7) contém um <input type="hidden"> --
# companion que representa uma seleção persistida (id de paciente/
# profissional/pessoa/operadora/categoria/serviço/usuário/órgão etc.).
# Campos de busca "de ação" sem hidden companion no próprio bloco (ex.:
# "Carregar modelo" em documentos/editor.html e prontuarios/editor.html, que só
# disparam uma ação; o modelo-id-selecionado de documentos/editor.html fica
# fora do bloco do campo) ficam fora de escopo -- não há nada para
# "limpar" além de reescrever a busca.
# Ver docs/design_system.md § "Campo de busca/autocomplete (seleção única)".
# Exceção: {# noqa: H12 -- <motivo> #} na mesma linha em que a tag <input>
# ABRE ou na mesma linha em que ela FECHA (>) -- cobre tanto tags de uma
# linha só quanto tags com atributos quebrados em várias linhas, sem exigir
# reformatar a tag só para caber o comentário numa linha específica.

BUSCA_INPUT_RE = re.compile(
    r'<input\b(?=[^>]*\btype\s*=\s*["\'](?:text|search)["\'])'
    r'(?=[^>]*\bid\s*=\s*["\'][^"\']*-busca(?:-\{\{[^}"\']*\}\})?["\'])[^>]*>',
    re.I,
)
H12_HIDDEN_INPUT_RE = re.compile(r'<input\b[^>]*\btype\s*=\s*["\']hidden["\'][^>]*>', re.I)
# Detecta se a tag <input>-busca está imediatamente dentro de um
# <div class="field-clear-wrap"> (só espaço em branco entre a abertura do
# wrapper e o <input>) -- nesse caso, o hidden companion e o botão de limpar
# (quando existe) vivem FORA do wrapper, um nível de <div> acima (ver
# docs/design_system.md § "Campo de busca/autocomplete (seleção única)").
H12_FIELD_CLEAR_WRAP_BEFORE_RE = re.compile(
    r'<div\b[^>]*\bclass\s*=\s*["\'][^"\']*\bfield-clear-wrap\b[^"\']*["\'][^>]*>\s*$'
)
H12_DATA_CLEAR_BTN_RE = re.compile(r'<button\b[^>]*\bdata-clear\s*=\s*"([^"]*)"[^>]*>(.*?)</button>', re.I | re.S)
H12_FA_ERASER_RE = re.compile(r'<i\b[^>]*\bclass\s*=\s*"[^"]*\bfa-eraser\b[^"]*"[^>]*>', re.I)


def check_h12():
    for path in all_templates():
        text = read_text(path)
        lines = text.splitlines()
        for m in BUSCA_INPUT_RE.finditer(text):
            attrs = m.group(0)
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            end_lineno = text[: m.end()].count("\n") + 1
            end_line = lines[end_lineno - 1] if end_lineno <= len(lines) else ""
            if "noqa: H12" in attrs or "noqa: H12" in line or "noqa: H12" in end_line:
                continue
            id_m = CTRL_ID_RE.search(attrs)
            busca_id = id_m.group(1) if id_m else None
            wrapped = bool(H12_FIELD_CLEAR_WRAP_BEFORE_RE.search(text[: m.start()]))
            block = _enclosing_block(text, m.end(), start_depth=2 if wrapped else 1)
            if not H12_HIDDEN_INPUT_RE.search(block):
                continue  # sem companion de seleção persistida -- fora de escopo
            clear_btn = None
            for bm in H12_DATA_CLEAR_BTN_RE.finditer(block):
                if busca_id and f"#{busca_id}" in bm.group(1):
                    clear_btn = bm
                    break
            if not clear_btn:
                add("H12-busca-sem-botao-limpar", path, lineno, line)
            elif not H12_FA_ERASER_RE.search(clear_btn.group(2)):
                add("H12-busca-icone-nao-canonico", path, lineno, line)


# ── H14: Comentário HTML nunca guarda código desativado ────────────────────────
# Dentro de <!-- ... -->, só prosa é permitida. Sinais de que o conteúdo é markup
# real comentado (não explicação): uma tag (</?\w+[\s>/]), um atributo hx-*/onclick,
# ou uma diretiva Jinja ({% ou {{). Qualquer um → violação. `noqa: H14` dentro do
# próprio comentário suprime.

HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
H14_MARKUP_SIGNAL_RE = re.compile(r"</?\w+[\s>/]|hx-\w+\s*=|onclick\s*=|\{%|\{\{")


def check_h14():
    for path in all_templates():
        text = read_text(path)
        for m in HTML_COMMENT_RE.finditer(text):
            body = m.group(1)
            if "noqa: H14" in body:
                continue
            if H14_MARKUP_SIGNAL_RE.search(body):
                lineno = text[: m.start()].count("\n") + 1
                add("H14-comentario-codigo-morto", path, lineno, body.strip()[:120])


# ── H16: hx-indicator em <button>/<form>/<select> com hx-post/hx-put (AVISO) ────
# Mesmo molde de HX_MUTATE_ELEMENT_RE/check_h11(), trocando o atributo exigido de
# hx-disabled-elt para hx-indicator. AVISO NÃO-BLOQUEANTE: grava em `warnings`,
# não em `violations` -- a proteção crítica de duplo-envio já é garantida por H11
# (hx-disabled-elt, 100% de cobertura hoje); hx-indicator é UX (spinner), e
# corrigir cada caso exige criar/apontar um elemento indicador real -- trabalho de
# UX espalhado por ~20 arquivos, fora do risco de um lote deste roteiro. Ver
# Diagnóstico do Prompt 3/7. `noqa: H16` na linha suprime.

HX_INDICATOR_ELEMENT_RE = re.compile(
    r"<(?:button|form|select)\b(?=[^>]*\bhx-(?:post|put)\s*=)(?![^>]*\bhx-indicator\s*=)[^>]*>",
    re.I,
)


def check_h16():
    for path in all_templates():
        if path in WEASYPRINT_DOCS:
            continue  # documentos WeasyPrint -- sem interatividade HTMX
        text = read_text(path)
        lines = text.splitlines()
        for m in HX_INDICATOR_ELEMENT_RE.finditer(text):
            end_lineno = text[: m.end()].count("\n") + 1
            end_line = lines[end_lineno - 1] if end_lineno <= len(lines) else ""
            if "noqa: H16" in m.group(0) or "noqa: H16" in end_line:
                continue
            lineno = text[: m.start()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            add_warning("H16-no-indicator", path, lineno, line)


# ── H17: cache-busting em <img src="/static/..."> ─────────────────────────────
# Extensão real de H10 para <img> -- STATIC_ASSET_RE (H10) só casa <link>/<script>.
# Todo <img> apontando para /static/ deve terminar o src com ?v={{ _sv }} (mesmo
# global usado em <link>/<script>), senão o cache de longa duração do nginx em
# produção pode servir uma versão antiga da imagem indefinidamente após um deploy.
# `[^"?]+` no grupo garante que só casa src SEM query string -- src com ?v=... não
# casa. Documentos WeasyPrint ficam fora (mesma razão de H10). `noqa: H17` suprime.

IMG_STATIC_NO_CACHE_RE = re.compile(r'<img\b[^>]*\bsrc\s*=\s*"(/static/[^"?]+)"', re.I | re.S)


def check_h17():
    for path in all_templates():
        if path in WEASYPRINT_DOCS:
            continue
        text = read_text(path)
        lines = text.splitlines()
        for m in IMG_STATIC_NO_CACHE_RE.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            end_lineno = text[: m.end()].count("\n") + 1
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            end_line = lines[end_lineno - 1] if end_lineno <= len(lines) else ""
            if "noqa: H17" in line or "noqa: H17" in end_line:
                continue
            add("H17-img-no-cache-bust", path, lineno, line)


# ── H8: Template hygiene -- non-canonical CSS classes ────────────────────────────

NON_CANONICAL_CLASSES = {
    # Only flag classes with no canonical equivalent AND that affect core component semantics
    "form-label": "(sem classe -- labels nao precisam de classe extra no QiON)",
    "form-control": "(sem classe -- inputs nao precisam de classe extra no QiON)",
}

CLASS_RE = re.compile(r'\bclass="([^"]*)"')


def check_h8():
    for path in all_templates():
        lines = read_lines(path)
        in_script = False
        for i, raw in enumerate(lines, 1):
            if re.search(r"<script\b", raw, re.I):
                in_script = True
            if re.search(r"</script>", raw, re.I):
                in_script = False
            if in_script:
                continue
            for m in CLASS_RE.finditer(raw):
                classes_str = m.group(1)
                classes = classes_str.split()
                for cls in classes:
                    if cls in NON_CANONICAL_CLASSES:
                        canonical = NON_CANONICAL_CLASSES[cls]
                        add(
                            "H8-non-canonical-class",
                            path,
                            i,
                            f"class '{cls}' -> use '{canonical}' instead  |  {raw.strip()[:80]}",
                        )
                        break  # one per line is enough


# ── L1: container que envolve include de partial de lista sem aria-live ────
# CRUD spec §10 / design_system.md § Navegação por âncora.

DIV_ID_OPEN_RE = re.compile(r"<div\b[^>]*\bid=\"[^\"]+\"[^>]*>", re.S)
LIST_INCLUDE_RE = re.compile(r'\{%[-\s]*include\s+"partials/[^"]*lista[^"]*\.html"[-\s]*%\}')
ARIA_LIVE_RE = re.compile(r"\baria-live\s*=", re.I)


def check_l1():
    for path in all_templates():
        text = read_text(path)
        for m in DIV_ID_OPEN_RE.finditer(text):
            tag = m.group(0)
            if "noqa: L1" in tag:
                continue
            end = m.end()
            next_div = text.find("<div", end)
            window_end = next_div if 0 <= next_div - end <= 600 else end + 600
            window = text[end:window_end]
            if not LIST_INCLUDE_RE.search(window):
                continue  # este div não envolve uma lista gerenciável
            if ARIA_LIVE_RE.search(tag):
                continue
            lineno = text[: m.start()].count("\n") + 1
            add("L1-lista-sem-aria-live", path, lineno, tag.strip()[:120])


# ── L2: <tr> de linha de lista sem id="{slug}-row-{id}" ─────────────────────
# CRUD spec §8; design_system.md § Navegação por âncora e destaque de linha.

FOR_OPEN_RE = re.compile(r"\{%[-\s]*for\b")
FOR_CLOSE_RE = re.compile(r"\{%[-\s]*endfor\b")
TR_OPEN_RE = re.compile(r"<tr\b([^>]*)>")
ROW_ID_RE = re.compile(r'\bid="[\w-]+-row-')


def _is_row_partial(path: Path) -> bool:
    name = path.name
    return name == "linha.html" or name.endswith("_linha.html")


def check_l2():
    for path in partial_templates():
        if path in L2_EXEMPT:
            continue
        lines = read_lines(path)
        is_row_file = _is_row_partial(path)
        for_depth = 0
        for i, line in enumerate(lines, 1):
            if FOR_OPEN_RE.search(line):
                for_depth += 1
            if FOR_CLOSE_RE.search(line):
                for_depth = max(0, for_depth - 1)
            if "noqa: L2" in line:
                continue
            m = TR_OPEN_RE.search(line)
            if not m:
                continue
            if not (for_depth > 0 or is_row_file):
                continue  # header row or static row, não repetido por {% for %}
            if not ROW_ID_RE.search(m.group(0)):
                add("L2-row-no-id", path, i, line)


# ── L3: botão "Limpar" de busca/filtro via onclick (deve usar data-clear) ───
# CRUD spec §10.1. Complementa CR1 (que só olha dentro de .search-bar).

ONCLICK_LIMPAR_RE = re.compile(r'onclick\s*=\s*"[^"]*limpar', re.I)


def check_l3():
    for path in all_templates():
        lines = read_lines(path)
        for i, line in enumerate(lines, 1):
            if "noqa: L3" in line:
                continue
            if ONCLICK_LIMPAR_RE.search(line):
                add("L3-onclick-limpar-filtros", path, i, line)


# ── L4: "← Voltar" (href literal) para lista com contrato de âncora sem _anchor= ──
# CRUD spec §8. Escopo: apenas hrefs literais -- cancel_url/_back_url injetados
# pelo router (§4.5) não são visíveis a um verificador de templates; ficam de
# fora deste checagem (o contrato é auditado manualmente/pelos testes de router).

VOLTAR_RE = re.compile(r'<a\s+href="([^"]*)"[^>]*>\s*←\s*Voltar')

L4_ANCHOR_ROOTS = (
    re.compile(r"^/documentos/(?:\?|$)"),
    re.compile(r"^/mensageria/fila(?:\?|/?$)"),
    re.compile(r"^/financeiro/operadoras/(?:\?|$)"),
    re.compile(r"^/financeiro/categorias/(?:\?|$)"),
    re.compile(r"^/financeiro/transacoes/(?:\?|$)"),
    re.compile(r"^/pops/(?:\?|$)"),
    re.compile(r"^/identity/usuarios/(?:\?|$)"),
)


# Só faz sentido cobrar _anchor= em páginas de registro específico (detalhe/
# form/ver de UM objeto). Links "← Voltar" em páginas de listagem/menu (ex.:
# mensageria/optin/index.html apontando para /mensageria/fila) são navegação
# genérica entre telas, não retorno de uma linha específica -- fora de escopo.
RECORD_PAGE_NAMES = {
    "detalhe.html",
    "detalhes.html",
    "form.html",
    "ver.html",
    "editor.html",
    "visualizar.html",
    "imprimir.html",
}


def check_l4():
    for path in page_templates():
        if path.name not in RECORD_PAGE_NAMES:
            continue
        lines = read_lines(path)
        for i, line in enumerate(lines, 1):
            if "noqa: L4" in line:
                continue
            m = VOLTAR_RE.search(line)
            if not m:
                continue
            href = m.group(1)
            if any(rx.match(href) for rx in L4_ANCHOR_ROOTS) and "_anchor=" not in href:
                add("L4-voltar-sem-anchor", path, i, line)


# ── L5: link de navegação de registro (Ver/Editar/Imprimir/...) em partial de
# lista sem contexto de retorno (ret_*) -- CRUD spec §8.1. Dois escopos:
#   1. lista paginada: partial com o nome canônico de lista gerenciável
#      (lista.html/linha.html, spec §7.2/§7.3) ou que inclui partials/paginacao.html
#      (item 17.42): todo link literal de registro propaga ret_*, mesmo que nenhum
#      outro link do arquivo propague (item 17.10: um partial novo de lista que
#      nunca adotou o padrão já é violação);
#   2. outro partial: só quando um link irmão no MESMO arquivo já propaga ret_*
#      (pelo menos 1 href com "ret_"); um arquivo que nunca adotou o padrão
#      (aviso, resultado de busca, tabela de anexos) fica fora.
# Link de registro: href literal que começa por /rota e tem {{ ... }} no caminho
# ou na querystring (/x/{{ id }} ou /x/novo?campo={{ id }}). Link que abre em
# nova aba (target="_blank" na mesma linha da tag) fica fora: não há tela de
# volta. Não é um auditor completo do §8.1 (não cruza router x template). Escopo:
# hrefs literais dentro de partials/; _back_url/cancel_url dinâmicos ficam fora
# (mesma limitação documentada em L4 acima). Download ou ação sem tela de
# volta: {# noqa: L5 #} na linha.

RECORD_LINK_RE = re.compile(r'<a\s+href="(/[a-z][\w/-]*(?:\?[^"{]*)?\{\{[^"]*)"([^>]*)')
L5_NOMES_LISTA = {"lista.html", "linha.html"}
L5_INCLUDE_PAGINACAO = '"partials/paginacao.html"'


def check_l5():
    for path in partial_templates():
        lines = read_lines(path)
        lista_paginada = path.name in L5_NOMES_LISTA or any(L5_INCLUDE_PAGINACAO in line for line in lines)
        hrefs = []
        for i, line in enumerate(lines, 1):
            if "noqa: L5" in line:
                continue
            for m in RECORD_LINK_RE.finditer(line):
                if 'target="_blank"' in m.group(2):
                    continue
                hrefs.append((i, line, "ret_" in m.group(1)))
        if not lista_paginada and not any(has_ret for _, _, has_ret in hrefs):
            continue  # partial de outro tipo que nunca adotou o padrão -- fora de escopo (ver nota acima)
        for i, line, has_ret in hrefs:
            if not has_ret:
                add("L5-link-sem-ret-context", path, i, line)


# ── H18: bloco de HTML (>=10 linhas) duplicado entre 2+ templates ───────────
# Detector de janela deslizante (scripts/_dup_detect.py): sequências de >=10
# linhas consecutivas idênticas (normalizadas por whitespace) entre pares de
# templates distintos, janelas sobrepostas mescladas num span único, janelas
# majoritariamente em branco ignoradas. Vinculante.
# FRONTEIRA COM H19/CR13/CR14 (regras propostas, sem verificador): um span só é
# CORRIGIDO (extraído para {% include %}) se for 100% estático -- sem nenhuma
# parte que precise de parâmetro (URL de hx-get, id, texto, classe opcional).
# Casos vivos:
#   - modal "Cadastrar Nova Pessoa" -> partials/modal_nova_pessoa.html
#   - botões prev/next de paginação -> partials/paginacao_prev_next.html
# Spans que dependem de parametrização NÃO são forçados para dentro de um include
# nem silenciados: ou recebem {# noqa: H18 #} numa linha própria logo acima do
# bloco (em qualquer um dos 2 lados -- ver janela de detecção abaixo), ou entram
# em H18_ACK abaixo quando a exceção é um par de arquivos inteiro (mesmo idioma
# de L2_EXEMPT/WEASYPRINT_DOCS). Cada entrada de H18_ACK aponta a regra futura
# (H19 = .filter-bar macro; CR13 = <tr> de linha por domínio; CR14 = lógica de
# filtro entre rotas) que fará a extração parametrizada de verdade.

# Pares (relativos a TEMPLATES, POSIX, ordenados) de duplicação PARAMETRIZADA
# reconhecida -- não é fix de H18 (extração estática), é backlog de H19/CR13/CR14.
H18_ACK = {
    # --- .filter-bar / chips de status (H19): FECHADO na Onda 6
    # (prompt_onda6_backlog_h19_filterbar_lote13). Os 6 templates do "Bloco A"
    # (agendamentos/index, documentos/index, documentos/lista_pessoa,
    # mensageria/fila/index, partials/pacientes/perfil_clinico/{agendamentos,documentos})
    # agora usam a macro canônica ui.filter_bar(...) de partials/_macros/ui.html;
    # os 15 pares (C(6,2)) saíram daqui. Bloco B (12 templates com select/2º
    # intervalo de data/paginação) fica para uma Onda futura. ---
    # --- Onda 7 (prompt_onda7_backlog_h18ack_5familias_lote14): FECHADAS 6
    # famílias independentes (11 pares) via {% include %}/{% call %}:
    #   chat -> partials/mensageria/chat_painel_shell.html;
    #   anexos/serviços + anexos-de-paciente -> macro ui.tabela_ou_vazio;
    #   documentos lista -> partials/documentos/lista_celulas_comuns.html;
    #   importação -> partials/importacao/tabela_erros.html;
    #   modal de finalizar (4 arquivos, 6 pares) ->
    #   partials/prontuarios/modal_finalizar_atendimento.html (guard fora). ---
    # --- editor de "modelo" (Quill + ações) e formulário de "categoria"/PJ:
    # FECHADOS na Onda 8 (prompt_onda8_backlog_h18ack_3clusters_lote15) via
    # {% include %}/{% call %}:
    #   radio-group "Dados Variáveis" -> partials/campo_dados_variaveis_pj.html;
    #   moldura do form de modelo -> partials/modelo_form_preambulo.html +
    #     partials/modelo_form_conteudo_acoes.html ({% set %} de prefixo/contexto);
    #   barra de busca dos índices de modelo -> partials/modelo_index_busca.html;
    #   moldura de form simples -> macro ui.form_shell; corpo do form de categoria
    #     -> partials/categoria_form_body.html ({% set _categoria_dominio %}). ---
    # --- shell de página auth standalone (setup/aceitar_convite) ---
    # Onda 5 (prompt_onda5_backlog_h18ack_4pares_lote12): a máscara de digitação
    # de CPF/telefone foi extraída para QiON.Validation.mascara* em validation.js.
    # O residuo duplicado restante é o scaffold de exibição de erro de blur
    # (_err() local + <span class="hint-error" id="*-err"> + style.borderColor) --
    # mantido por pagina de proposito (convencao de HTML propria, diferente da de
    # validation.js). O shell de <head> compartilhado NAO foi extraido: um
    # {% include %} exigiria que H5/H9 (aqui) e R9 (check_ui_conformance.py)
    # resolvessem includes -- candidato a prompt proprio de coevolucao de
    # verificador. Tupla mantida ate la.
    ("identity/aceitar_convite.html", "identity/setup.html"),
    # --- formulário de profissional (form completo x editar): FECHADO na Onda 8
    # (prompt_onda8_backlog_h18ack_3clusters_lote15) via macro
    # ui.profissional_identificacao (bloco "Identificação Profissional"; o campo
    # de comissão, que diverge admin/autoatendimento, fica no {% call %}). ---
    # --- formulário/lista de pessoa x paciente: campos compartilhados, slug/rota por dominio (CR13) ---
    ("pacientes/form.html", "pessoas/form.html"),
    ("pacientes/index.html", "pessoas/index.html"),
    ("partials/pacientes/lista.html", "partials/pessoas/lista.html"),
}


def check_h18():
    spans = _dup_detect.find_sliding_window_duplicates(all_templates(), min_lines=10)
    for sp in spans:
        par = tuple(
            sorted((sp.files[0].relative_to(TEMPLATES).as_posix(), sp.files[1].relative_to(TEMPLATES).as_posix()))
        )
        if par in H18_ACK:
            continue
        la = read_text(sp.files[0]).splitlines()
        lb = read_text(sp.files[1]).splitlines()
        # `noqa: H18` vale se aparecer no span OU numa pequena margem em volta dele
        # (em qualquer um dos 2 lados) -- assim um {# noqa: H18 #} numa linha própria
        # logo acima do bloco funciona sem alterar o bloco (que, alterado, voltaria a
        # ser sinalizado). Margem de 6 linhas: blocos near-idênticos adjacentes que o
        # merge dividiu em sub-spans compartilham um único comentário.
        janela_a = la[max(0, sp.starts[0] - 7) : sp.starts[0] - 1 + sp.length + 6]
        janela_b = lb[max(0, sp.starts[1] - 7) : sp.starts[1] - 1 + sp.length + 6]
        if any("noqa: H18" in ln for ln in (*janela_a, *janela_b)):
            continue
        rel_b = sp.files[1].relative_to(ROOT).as_posix()
        add("H18", sp.files[0], sp.starts[0], f"{sp.length} linhas iguais a {rel_b}:{sp.starts[1]}")


# ── H20/H21/H22: elemento dentro do mesmo elemento (direto, por include ou por macro) ──
# O navegador fecha o elemento externo ao abrir o interno: no <form> (H20) os campos vão
# para o externo e o botão do interno deixa de enviar; no <a> (H21) e no <button> (H22) o
# clique cai no elemento errado. H20 veio do item 3.14 do painel WhatsApp (optin_widget.html
# dentro de form#form-msg; regra do item 3.17); H21 e H22, do item 3.33. Expande includes
# literais (recursivo, com guarda de ciclo), trata ramos de if/elif/else e for/else e macros
# de partials/_macros/ que contêm o elemento. Fora do alcance: include por variável e HTML
# inserido por JS (htmx.ajax). Escape hatch: `noqa: H20`, `noqa: H21` ou `noqa: H22`.

TEMPLATE_STRIP_RE = re.compile(r"\{#.*?#\}|<!--.*?-->|<script\b.*?</script\s*>", re.S | re.I)
ANINHADO_TOKEN_RESTO = (
    r"|\{%-?\s*include\s+[\"'](?P<inc>[^\"']+)[\"'][^%]*%\}"
    r"|\{%-?\s*(?P<ctl>if|elif|else|endif|for|endfor|endcall)\b[^%]*%\}"
    r"|\{%-?\s*call\s+(?:\w+\.)?(?P<call>\w+)\s*\("
    r"|\b\w+\.(?P<macro>\w+)\s*\("
)
ANINHADO_TOKEN_RE = {
    tag: re.compile(rf"(?P<abre><{tag}\b)|(?P<fecha></{tag}\s*>)" + ANINHADO_TOKEN_RESTO, re.I)
    for tag in ("form", "a", "button")
}
MACRO_DEF_RE = re.compile(r"\{%-?\s*macro\s+(\w+)\s*\((.*?)\{%-?\s*endmacro\s*-?%\}", re.S)
INCLUDE_MAX_PROFUNDIDADE = 10


def _template_texto(path: Path) -> str:
    return TEMPLATE_STRIP_RE.sub(lambda m: "\n" * m.group(0).count("\n"), read_text(path))


def _macros_com_tag(tag: str) -> set[str]:
    nomes = set()
    for path in sorted((TEMPLATES / "partials" / "_macros").glob("*.html")):
        for m in MACRO_DEF_RE.finditer(_template_texto(path)):
            if re.search(rf"<{tag}\b", m.group(2), re.I):
                nomes.add(m.group(1))
    return nomes


def _aninhado_tokens(path: Path, pilha: tuple[Path, ...], macros: set[str], token_re: re.Pattern):
    text = _template_texto(path)
    for m in token_re.finditer(text):
        lineno = text[: m.start()].count("\n") + 1
        if m.group("inc"):
            alvo = TEMPLATES / m.group("inc")
            yield ("inc", path, lineno, None)
            if alvo.is_file() and alvo not in pilha and len(pilha) < INCLUDE_MAX_PROFUNDIDADE:
                yield from _aninhado_tokens(alvo, (*pilha, alvo), macros, token_re)
            yield ("fim_inc", path, lineno, None)
        elif m.group("abre"):
            yield ("abre", path, lineno, None)
        elif m.group("fecha"):
            yield ("fecha", path, lineno, None)
        elif m.group("ctl"):
            yield (m.group("ctl").lower(), path, lineno, None)
        elif m.group("call"):
            yield ("call", path, lineno, m.group("call"))
        elif m.group("macro") in macros:
            yield ("macro", path, lineno, m.group("macro"))


def _aninhado_achados(path: Path, macros: set[str], tag: str) -> list[tuple[Path, int, str]]:
    achados = []
    depth = 0
    ramos: list[list] = []
    calls: list[bool] = []
    includes: list[list] = []
    for tipo, origem, lineno, nome in _aninhado_tokens(path, (path,), macros, ANINHADO_TOKEN_RE[tag]):
        if tipo in ("if", "for"):
            ramos.append([depth, []])
        elif tipo in ("elif", "else") and ramos:
            ramos[-1][1].append(depth)
            depth = ramos[-1][0]
        elif tipo in ("endif", "endfor") and ramos:
            _, fins = ramos.pop()
            depth = max([*fins, depth])
        elif tipo == "inc":
            includes.append([origem, lineno, depth, False])
        elif tipo == "fim_inc":
            includes.pop()
        elif tipo == "abre":
            if depth >= 1:
                externo = next((inc for inc in includes if inc[2] >= 1), None)
                if externo is None:
                    achados.append((origem, lineno, f"<{tag}> dentro de <{tag}>"))
                elif not externo[3]:
                    externo[3] = True
                    rel = origem.relative_to(TEMPLATES).as_posix()
                    achados.append((externo[0], externo[1], f"include com <{tag}> dentro de <{tag}> ({rel}:{lineno})"))
            depth += 1
        elif tipo == "fecha":
            depth = max(0, depth - 1)
        elif tipo == "call":
            eh_tag = nome in macros
            if eh_tag and depth >= 1:
                achados.append((origem, lineno, f"macro {nome}() com <{tag}> dentro de <{tag}>"))
            calls.append(eh_tag)
            if eh_tag:
                depth += 1
        elif tipo == "endcall" and calls:
            if calls.pop():
                depth = max(0, depth - 1)
        elif tipo == "macro" and depth >= 1:
            achados.append((origem, lineno, f"macro {nome}() com <{tag}> dentro de <{tag}>"))
    return achados


def _check_aninhado(tag: str, regra: str, codigo: str):
    macros = _macros_com_tag(tag)
    vistos = set()
    for path in sorted(all_templates()):
        for origem, lineno, msg in _aninhado_achados(path, macros, tag):
            if (origem, lineno) in vistos:
                continue
            vistos.add((origem, lineno))
            lines = read_lines(origem)
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if f"noqa: {codigo}" in line:
                continue
            add(regra, origem, lineno, f"{msg}  |  {line.strip()[:80]}")


def check_h20():
    _check_aninhado("form", "H20-form-aninhado", "H20")


def check_h21():
    _check_aninhado("a", "H21-link-aninhado", "H21")


def check_h22():
    _check_aninhado("button", "H22-botao-aninhado", "H22")


# ── H23: id fixo repetido na página montada por include ───────────────────────
# Com dois elementos de mesmo id, getElementById, hx-target="#x" e label for= acham só o
# primeiro. Item 3.33 do painel WhatsApp. Junta os id="..." literais (sem {{ }}) da página
# e dos includes literais (mesma expansão da H20); ids em ramos diferentes do mesmo
# if/elif/else ou for/else não colidem; id fixo no corpo de um for repete a cada volta.
# Ignora o corpo de {% macro %}. Fora do alcance: base.html por extends, include por
# variável, id gerado por macro e HTML inserido por JS. Escape hatch: `noqa: H23`.

H23_TOKEN_RE = re.compile(
    r"(?<![\w-])id\s*=\s*(?P<q>[\"'])(?P<id>[^\"'{}]+)(?P=q)"
    r"|\{%-?\s*include\s+[\"'](?P<inc>[^\"']+)[\"'][^%]*%\}"
    r"|\{%-?\s*(?P<ctl>if|elif|else|endif|for|endfor|macro|endmacro)\b[^%]*%\}",
    re.I,
)


def _h23_tokens(path: Path, pilha: tuple[Path, ...]):
    text = _template_texto(path)
    for m in H23_TOKEN_RE.finditer(text):
        lineno = text[: m.start()].count("\n") + 1
        if m.group("inc"):
            alvo = TEMPLATES / m.group("inc")
            if alvo.is_file() and alvo not in pilha and len(pilha) < INCLUDE_MAX_PROFUNDIDADE:
                yield from _h23_tokens(alvo, (*pilha, alvo))
        elif m.group("ctl"):
            yield (m.group("ctl").lower(), path, lineno, None)
        elif m.group("id").strip():
            yield ("id", path, lineno, m.group("id").strip())


def _h23_achados(path: Path) -> list[tuple[Path, int, str]]:
    achados = []
    blocos: list[list] = []
    anteriores: dict[str, list] = defaultdict(list)
    uid = 0
    em_macro = 0
    for tipo, origem, lineno, valor in _h23_tokens(path, (path,)):
        if tipo == "macro":
            em_macro += 1
        elif tipo == "endmacro":
            em_macro = max(0, em_macro - 1)
        elif tipo in ("if", "for"):
            uid += 1
            blocos.append([uid, tipo, 0])
        elif tipo in ("elif", "else") and blocos:
            blocos[-1][2] += 1
        elif tipo in ("endif", "endfor") and blocos:
            blocos.pop()
        elif tipo == "id" and not em_macro:
            ramos = {b[0]: b[2] for b in blocos}
            if any(b[1] == "for" and b[2] == 0 for b in blocos):
                achados.append((origem, lineno, f'id "{valor}" fixo dentro de {{% for %}}'))
            for o_path, o_lineno, o_ramos in anteriores[valor]:
                if not any(k in ramos and ramos[k] != v for k, v in o_ramos.items()):
                    rel = o_path.relative_to(TEMPLATES).as_posix()
                    achados.append((origem, lineno, f'id "{valor}" repetido na página (1º em {rel}:{o_lineno})'))
                    break
            anteriores[valor].append((origem, lineno, ramos))
    return achados


def check_h23():
    vistos = set()
    for path in sorted(all_templates()):
        for origem, lineno, msg in _h23_achados(path):
            if (origem, lineno) in vistos:
                continue
            vistos.add((origem, lineno))
            lines = read_lines(origem)
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "noqa: H23" in line:
                continue
            add("H23-id-repetido", origem, lineno, f"{msg}  |  {line.strip()[:80]}")


# ── H24: lista de sugestões (.dropdown-results) com pai posicionado ───────────
# .dropdown-results é position: absolute (components.css); sem `relative` no pai direto, a lista se posiciona
# por um bloco maior e sai da área visível (item 24.21, DE-PARA da implantação). Escape hatch: `noqa: H24`.

_H24_VAZIOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_H24_JINJA_RE = re.compile(r"\{%.*?%\}|\{#.*?#\}", re.S)


class _H24Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pilha: list[tuple[str, list[str]]] = []
        self.achados: list[int] = []

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if "dropdown-results" in classes:
            pai = self.pilha[-1][1] if self.pilha else []
            if "relative" not in pai:
                self.achados.append(self.getpos()[0])
        if tag not in _H24_VAZIOS:
            self.pilha.append((tag, classes))

    def handle_endtag(self, tag):
        for i in range(len(self.pilha) - 1, -1, -1):
            if self.pilha[i][0] == tag:
                del self.pilha[i:]
                break


def check_h24():
    for path in all_templates():
        text = read_text(path)
        if "dropdown-results" not in text:
            continue
        parser = _H24Parser()
        parser.feed(_H24_JINJA_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text))
        lines = text.splitlines()
        for lineno in parser.achados:
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "noqa: H24" in line:
                continue
            add("H24-dropdown-sem-pai-relative", path, lineno, line)


# ── H25: informação extra dentro do <h1> do page header ───────────────────────
# Nome, selo ou "Título — nome" no <h1> aperta o título quando há várias ações (itens 1.57 e 1.63 do painel
# Achados de Uso). A segunda informação vai em subtítulo (ui.page_header(..., subtitulo=...) ou
# .page-header-quebra). Escape hatch: `noqa: H25`.

_H25_H1_RE = re.compile(
    r'<div class="page-header[^"]*">\s*(?:<div class="page-header-titulo">\s*)?<h1[^>]*>(.*?)</h1>', re.S
)
_H25_JINJA_RE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
_H25_MACRO_RE = re.compile(r"ui\.page_header\(")


def _h25_primeiro_argumento(texto, inicio):
    nivel, aspas, i = 0, "", inicio
    while i < len(texto):
        c = texto[i]
        if aspas:
            if c == aspas:
                aspas = ""
        elif c in "'\"":
            aspas = c
        elif c in "([{":
            nivel += 1
        elif c in ")]}":
            if nivel == 0:
                return texto[inicio:i]
            nivel -= 1
        elif c == "," and nivel == 0:
            return texto[inicio:i]
        i += 1
    return texto[inicio:]


def check_h25():
    for path in sorted(all_templates()):
        text = read_text(path)
        if "page-header" not in text and "page_header(" not in text:
            continue
        lines = text.splitlines()
        achados = []
        for m in _H25_H1_RE.finditer(text):
            interno = m.group(1)
            if "—" in interno or "<" in _H25_JINJA_RE.sub("", interno):
                achados.append(text.count("\n", 0, m.start(1)) + 1)
        for m in _H25_MACRO_RE.finditer(text):
            arg = _h25_primeiro_argumento(text, m.end())
            if "—" in arg or "<" in arg or "ui." in arg:
                achados.append(text.count("\n", 0, m.start()) + 1)
        for lineno in sorted(set(achados)):
            line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "noqa: H25" in line:
                continue
            add("H25-texto-extra-no-h1", path, lineno, line)


# ── H26: template que começa com BOM UTF-8 ────────────────────────────────────
# O BOM (bytes EF BB BF) no início de um template vai para o HTML montado: na resposta HTMX de uma lista,
# o conteúdo começa com U+FEFF (item 17.43 do Backlog QiON). Só o início do arquivo conta. Sem escape
# hatch: o BOM vem antes de qualquer comentário. Correção: salvar o arquivo como UTF-8 sem BOM.

_H26_BOM = b"\xef\xbb\xbf"


def check_h26():
    for path in sorted(all_templates()):
        try:
            inicio = path.read_bytes()[:3]
        except OSError:
            continue
        if inicio == _H26_BOM:
            add("H26-bom-no-inicio", path, 1, "BOM UTF-8 no início do arquivo")


# ── Run all checks ─────────────────────────────────────────────────────────────


def main():
    summary_only = "--summary" in sys.argv

    check_h1()
    check_h2()
    check_h3()
    check_h4()
    check_h5()
    check_h6()
    check_h6b()
    check_cr1()
    check_cr2()
    check_cr3()
    check_cr4()
    check_cr5()
    check_cr6()
    check_cr7()
    check_cr8()
    check_cr9()
    check_h7()
    check_h8()
    check_h9()
    check_h10()
    check_h11()
    check_h12()
    check_h14()
    check_h16()
    check_h17()
    check_l1()
    check_l2()
    check_l3()
    check_l4()
    check_l5()
    check_h18()
    check_h20()
    check_h21()
    check_h22()
    check_h23()
    check_h24()
    check_h25()
    check_h26()

    RULES = {
        "H1-no-extends": "H1 -- Página sem {% extends 'base.html' %}",
        "H1-bad-block": "H1 -- Bloco não canônico (fora de title/extra_head/content/extra_scripts)",
        "H2-partial-extends": "H2 -- Partial extends base.html (não permitido)",
        "H3-underscore-prefix": "H3 -- Partial com prefixo _ (convenção: sem prefixo)",
        "H3-linha-outside-partials": "H3 -- Fragmento _linha.html fora de partials/<modulo>/",
        "H4-no-macros": "H4 -- Zero macros Jinja2 (boilerplate sem componentização)",
        "H5-style": "H5 -- <style> em template (proibido -- usar extra_head/arquivo CSS)",
        "H5-script-in-partial": "H5 -- <script> em partial (partials não devem ter scripts)",
        "H5-script-outside-extra-scripts": "H5 -- <script> fora de {% block extra_scripts %}",
        "H6-strftime": "H6 -- strftime() direto no template (usar filtro fmt_data/fmt_dt)",
        "H6-raw-format": "H6 -- format() numérico no template (usar filtro fmt_brl)",
        "H6b-raw-status": "H6b -- {{ *.status }} sem fmt_status (usar filtro ou macro status_badge)",
        "H7-no-lang": "H7 -- <html> sem atributo lang",
        "H7-multi-h1": "H7 -- Múltiplos <h1> em uma página (máximo 1)",
        "H7-img-no-alt": "H7 -- <img> sem alt",
        "H7-label-no-for": "H7 -- <label> sem atributo for (dissociado do input)",
        "H8-non-canonical-class": "H8 -- Classe CSS não canônica (fora do design_system.md)",
        "H9-no-favicon": 'H9 -- <head> sem <link rel="icon"> em página standalone',
        "H10-no-cache-bust": "H10 -- Link/script estático sem ?v={{ _sv }} (risco de cache desatualizado)",
        "H11-no-disabled-elt": "H11 -- hx-post/hx-put sem hx-disabled-elt (risco de duplo envio)",
        "H12-busca-sem-botao-limpar": (
            "H12 -- Campo de busca/autocomplete de seleção única sem botão de limpar embutido"
        ),
        "H12-busca-icone-nao-canonico": "H12 -- Botão de limpar de campo de busca sem ícone fa-eraser canônico",
        "H14-comentario-codigo-morto": "H14 -- comentário HTML parece código desativado (só prosa é permitida)",
        "H17-img-no-cache-bust": "H17 -- <img src=/static/...> sem ?v={{ _sv }} (risco de cache desatualizado)",
        "CR1-onclick-search-bar": "CR1 -- onclick em search-bar (usar data-clear canônico)",
        "CR2-busca-sem-aria-label": "CR2 -- input#busca sem aria-label nem <label for='busca'>",
        "CR3-data-clear-sem-aria-label": "CR3 -- botão data-clear sem aria-label",
        "CR4-controles-extras-search-bar": "CR4 -- controle extra dentro de search-bar (usar .filter-bar)",
        "CR5-select-dinamico-sem-tomselect": (
            "CR5 -- select dinâmico (loop Jinja) em .filter-bar não migrado para o padrão de busca-por-digitação"
        ),
        "CR6-filtro-busca-sem-page-size-no-include": (
            "CR6 -- gatilho de filtro/busca/auto-refresh em lista paginada sem [name='page_size'] no hx-include"
        ),
        "CR7-hx-include-colisao-name": (
            "CR7 -- hx-include/_pag_include aponta para contêiner com 2+ campos do mesmo name "
            "(risco de colisão de query param)"
        ),
        "CR8-data-clear-todos-changed-guard": (
            "CR8 -- data-clear com 2+ campos, todos com guarda changed no hx-trigger (sem campo de fallback seguro)"
        ),
        "CR9-hx-get-sem-target": "CR9 -- ação de lista (busca/paginação/filtro) com hx-get sem hx-target",
        "L1-lista-sem-aria-live": "L1 -- container de lista gerenciável sem aria-live",
        "L2-row-no-id": "L2 -- <tr> de linha sem id={slug}-row-{id}",
        "L3-onclick-limpar-filtros": "L3 -- botão Limpar via onclick (usar data-clear canônico)",
        "L4-voltar-sem-anchor": "L4 -- '← Voltar' para lista com âncora (L2) sem _anchor=",
        "L5-link-sem-ret-context": (
            "L5 -- link de navegação de registro (Ver/Editar/...) sem ret_* em lista paginada "
            "(lista.html/linha.html ou partial com paginação), ou em outro partial quando um link irmão "
            "no mesmo arquivo já propaga (§8.1)"
        ),
        "H18": "H18 -- bloco de >=10 linhas de HTML duplicado entre 2+ templates",
        "H20-form-aninhado": "H20 -- <form> dentro de <form> (direto, por include ou por macro)",
        "H21-link-aninhado": "H21 -- <a> dentro de <a> (direto, por include ou por macro)",
        "H22-botao-aninhado": "H22 -- <button> dentro de <button> (direto, por include ou por macro)",
        "H23-id-repetido": "H23 -- id fixo repetido na página montada por include, ou fixo dentro de for",
        "H24-dropdown-sem-pai-relative": (
            "H24 -- .dropdown-results sem a classe relative no pai direto (lista sai da área visível)"
        ),
        "H25-texto-extra-no-h1": (
            "H25 -- nome, selo ou '— texto' dentro do <h1> do page header (usar subtitulo / .page-header-quebra)"
        ),
        "H26-bom-no-inicio": "H26 -- template começa com BOM UTF-8 (salvar como UTF-8 sem BOM)",
    }

    # Avisos não-bloqueantes -- impressos à parte, fora da soma que decide o exit code.
    WARN_RULES = {
        "H16-no-indicator": "H16 -- hx-post/hx-put sem hx-indicator (UX: sem spinner durante a requisição)",
    }

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade HTML/Templates")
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

    warn_total = sum(len(warnings.get(k, [])) for k in WARN_RULES)
    print("\n" + "=" * 72)
    print("AVISOS (nao bloqueiam o build)")
    print("=" * 72)
    for key, label in WARN_RULES.items():
        items = warnings.get(key, [])
        status = "OK  0" if not items else f"-- {len(items)}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:20]:
                loc = f"{path}:{lineno}" if lineno else path
                print(f"    {loc}")
                print(f"      {snippet}")
            if len(items) > 20:
                print(f"    … +{len(items) - 20} more")

    print("\n" + "=" * 72)
    print(f"TOTAL: {total} violacao(oes) encontrada(s)  |  {warn_total} aviso(s) (nao bloqueiam)")
    print("=" * 72)

    return 1 if total > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
