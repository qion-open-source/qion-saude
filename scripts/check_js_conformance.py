#!/usr/bin/env python3
"""
Verificador de conformidade JavaScript — QiON.

Exit 0 = sem violações.  Exit 1 = violações encontradas.

Cheques realizados:
  A  `var` em app/static/js/*.js  (exceto sw.js e literais var() CSS) — check_j1()
  B  blocos <script> com código nos templates (sem src= e sem type="application/json"),
     sem exceção (item 24.120: a CSP bloqueia código escrito no HTML) — check_j2()
  C  contagem informativa de data-acao= e de data-ao-mudar= — contar_acoes_por_data()
  D  candidatos a código morto (AVISO não-bloqueante): funções de topo em static/js
     não referenciadas em nenhum .html nem em outro .js — check_j5()
  E  encapsulamento IIFE (J3): todo .js de static/js (exceto qion.js/sw.js)
     encapsula o escopo de topo numa IIFE
  F  ações das telas por data-* (J4): nenhum on<evento>=, hx-on nem filtro [..] no
     hx-trigger nos templates, e toda função em data-acao=/data-ao-mudar= tem alias
     window.<nome> em .js de static/js
  G  precache PWA (J7): todo path /static/ de SHELL_ASSETS em sw.js existe em disco
  H  idempotência HTMX (J6, AVISO): reinicializador chamado em afterSwap/afterSettle
     com .addEventListener sem guarda de idempotência conhecida
  K  erro de fetch sem tratar (J15): alert() em vez de QiON.UI.showToast, navegação
     para a URL da resposta de um fetch() sem olhar resp.ok, .json() lido sem olhar
     resp.ok, .catch(() => {}) vazio e .text() da resposta posto na tela sem olhar
     resp.ok e resp.redirected
  W  avisos de compatibilidade (não falham o build)

Uso:
  python scripts/check_js_conformance.py           # relatório completo
  python scripts/check_js_conformance.py --quiet   # só o resumo e erros
"""

import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _dup_detect  # noqa: E402

if sys.stdout.encoding and sys.stdout.encoding.lower() not in {"utf-8", "utf-8-sig"}:
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).parent.parent
JS_DIR = ROOT / "app" / "static" / "js"
TMPL_DIR = ROOT / "app" / "templates"
QUIET = "--quiet" in sys.argv


# Item 3.37 do painel WhatsApp: caminho com "/" na saída, igual no Windows e na VPS.
def _relativo(caminho: Path) -> str:
    return caminho.relative_to(ROOT).as_posix()


# ─── A. `var` em app/static/js/*.js (exceto sw.js) — J1 ─────────────────────
# Captura `var` como palavra isolada mas não como função CSS `var(`.
VAR_WORD = re.compile(r"\bvar\b")
CSS_VAR = re.compile(r"var\s*\(")

_SW = {"sw.js"}


def check_j1() -> list[str]:
    viols: list[str] = []
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _SW:
            continue
        for lineno, raw in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            stripped = raw.strip()
            if stripped.startswith("//") or not VAR_WORD.search(stripped):
                continue
            # Remove todas ocorrências de `var(...)` e verifica o restante
            cleaned = CSS_VAR.sub("__CSSVAR__", stripped)
            if VAR_WORD.search(cleaned):
                viols.append(f"  {_relativo(f)}:{lineno}: `var` detectado → {stripped[:90]} (J1)")
    return viols


# ─── B. Blocos <script> com código em templates — J2 ─────────────────────────
# Item 24.120: sem exceção. Valor do servidor para o JS vai num
# <script type="application/json" id="dados-…">, que não é código.
# Item 24.133: a busca é no texto inteiro, porque o navegador aceita a tag em várias linhas e aspas simples.
SCRIPT_OPEN = re.compile(r"""<script(?=[\s/>])((?:"[^"]*"|'[^']*'|[^"'>])*)""", re.IGNORECASE)
# Item 24.154: src e type contam só como nome de atributo; dentro do valor de outro atributo, não.
ATRIBUTO = re.compile(r"""([^\s"'>/=]+)\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+)""")


def _linha(texto: str, posicao: int) -> int:
    return texto.count("\n", 0, posicao) + 1


def _script_sem_codigo(atributos: str) -> bool:
    valores = {nome.lower(): valor.strip("\"'").strip().lower() for nome, valor in ATRIBUTO.findall(atributos)}
    return "src" in valores or valores.get("type") == "application/json"


def scripts_com_codigo(texto: str) -> list[int]:
    return [_linha(texto, m.start()) for m in SCRIPT_OPEN.finditer(texto) if not _script_sem_codigo(m.group(1))]


def check_j2() -> list[str]:
    return [
        f"  {_relativo(f)}:{lineno}: <script> com código no template (sem src=) (J2)"
        for f in sorted(TMPL_DIR.rglob("*.html"))
        for lineno in scripts_com_codigo(f.read_text(encoding="utf-8"))
    ]


# ─── C. Contagem de ações por data-* (informativo) ───────────────────────────
# Não é regra J-numerada: não gera violação nem aviso, só visibilidade de escala
# no resumo (quantos data-acao=/data-ao-mudar= existem no sistema).
DATA_ACAO_COUNT_RE = re.compile(r"\bdata-acao\s*=", re.IGNORECASE)
DATA_AO_MUDAR_COUNT_RE = re.compile(r"\bdata-ao-mudar\s*=", re.IGNORECASE)


def contar_acoes_por_data() -> tuple[int, int]:
    acao_count = 0
    ao_mudar_count = 0
    for f in TMPL_DIR.rglob("*.html"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if DATA_ACAO_COUNT_RE.search(line):
                acao_count += 1
            if DATA_AO_MUDAR_COUNT_RE.search(line):
                ao_mudar_count += 1
    return acao_count, ao_mudar_count


# ─── D. Candidatos a código morto em static/js (J5) — AVISO não-bloqueante ───
# Detecta apenas funções no início de linha (não indentadas), portanto top-level.
TOP_FUNC = re.compile(r"^function\s+(\w+)\s*\(", re.MULTILINE)
WIN_FUNC = re.compile(r"^(?:window|self)\.(\w+)\s*=", re.MULTILINE)


def check_j5() -> list[str]:
    defined: dict[str, tuple[str, int]] = {}
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _SW:
            continue
        text = f.read_text(encoding="utf-8")
        for m in TOP_FUNC.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            defined[m.group(1)] = (_relativo(f), lineno)
        for m in WIN_FUNC.finditer(text):
            lineno = text[: m.start()].count("\n") + 1
            defined[m.group(1)] = (_relativo(f), lineno)

    # Coleta referências nos templates e nos próprios arquivos JS
    referenced: set[str] = set()
    for f in TMPL_DIR.rglob("*.html"):
        content = f.read_text(encoding="utf-8")
        for name in defined:
            if re.search(r"\b" + re.escape(name) + r"\b", content):
                referenced.add(name)

    for f in JS_DIR.rglob("*.js"):
        content = f.read_text(encoding="utf-8")
        # Remove o texto das próprias declarações antes de buscar referências
        # neste arquivo: sem isso, toda função "encontra a si mesma" na sua
        # linha de definição e nunca é sinalizada como código morto (bug
        # pré-existente, corrigido aqui).
        content_sem_declaracoes = TOP_FUNC.sub("", content)
        content_sem_declaracoes = WIN_FUNC.sub("", content_sem_declaracoes)
        for name in defined:
            if re.search(r"\b" + re.escape(name) + r"\b", content_sem_declaracoes):
                referenced.add(name)

    dead = {n: loc for n, loc in defined.items() if n not in referenced}
    warns: list[str] = []
    for name, (path, lineno) in sorted(dead.items()):
        warns.append(f"  {path}:{lineno}: possível código morto → `{name}` sem referência em .html/.js (J5)")
    return warns


# ─── E. Encapsulamento IIFE (J3) ─────────────────────────────────────────────
# Todo .js de app/static/js/ carrega como script clássico e DEVE encapsular seu
# conteúdo de topo numa IIFE — senão `function`/`const`/`let` no escopo de topo
# do arquivo viram globais reais. Exceções por nome: `qion.js` (declara a raiz do
# namespace numa linha só — não há como uma linha auto-encapsular) e `sw.js`
# (roda em ServiceWorkerGlobalScope separado, já isento do check A pelo mesmo
# motivo). `QiON.<Modulo>` é para API pública reutilizável entre módulos, não é
# exigência universal de toda função (essa parte de J3 não é verificável).
IIFE_HEAD = re.compile(r"^\(function\b")
IIFE_NS_HEAD = re.compile(r"^QiON\.\w+\s*=\s*\(function\b")
_J3_EXCEPT = {"qion.js", "sw.js"}


def _strip_leading_comments(text: str) -> str:
    # Remove `//`, blocos `/* … */` e espaços em branco do início do arquivo,
    # devolvendo o texto a partir do primeiro token real (a abertura da IIFE).
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if text.startswith("//", i):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
        elif text.startswith("/*", i):
            end = text.find("*/", i)
            i = n if end == -1 else end + 2
        else:
            break
    return text[i:]


def check_j3() -> list[str]:
    viols: list[str] = []
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _J3_EXCEPT:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if "noqa: J3" in text:
            continue
        head = _strip_leading_comments(text)
        if IIFE_HEAD.match(head) or IIFE_NS_HEAD.match(head):
            continue
        viols.append(
            f"  {_relativo(f)}:1: arquivo carrega como script clássico sem encapsular "
            f"em IIFE — declarações no escopo de topo tornam-se globais reais (J3)"
        )
    return viols


# ─── F. Ações das telas por data-* (J4) ──────────────────────────────────────
# Item 24.120: a CSP bloqueia código escrito no HTML, então on<evento>=, hx-on e
# filtro [..] no hx-trigger (que o htmx roda por eval) são proibidos nos templates.
# Item 24.154: também javascript: num endereço e srcdoc=. O on<evento>= pode vir colado no fim de um {{ }} ou {% %},
# e o valor é lido como o navegador o lê: com as entidades HTML trocadas e, no endereço, sem espaço nem quebra.
# Item 24.155: e javascript: em values=, to=, from= e by= (a animação de SVG troca o href do link por esse valor).
# As ações vão em data-acao=/data-ao-mudar= (app/static/js/modules/acoes.js), e a
# função citada precisa de `window.<nome> =` num .js de app/static/js/.
# `print` é nativo do navegador (window.print) — única exceção conhecida.
WIN_ALIAS_RE = re.compile(r"\b(?:window|self)\.(\w+)\s*=")
FUNC_DECL_RE = re.compile(r"\bfunction\s+(\w+)\s*\(")
CODIGO_EM_ATRIBUTO = {
    "atributo on<evento>=": re.compile(r"""(?<=[\s"'/}])on[a-z]+\s*=""", re.IGNORECASE),
    "hx-on": re.compile(r"\b(?:data-)?hx-on", re.IGNORECASE),
    "srcdoc=": re.compile(r"(?<![\w-])srcdoc\s*=", re.IGNORECASE),
}
_VALOR = r"""\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+)"""
HX_TRIGGER = re.compile(r"hx-trigger" + _VALOR, re.IGNORECASE)
ENDERECO = re.compile(r"(?<![\w-])(?:href|src|action|formaction|data)" + _VALOR, re.IGNORECASE)
ANIMACAO = re.compile(r"(?<![\w-])(?:values|to|from|by)" + _VALOR, re.IGNORECASE)
DATA_ACAO_RE = re.compile(r"""\bdata-(?:acao|ao-mudar)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.IGNORECASE)
_J4_NATIVOS = {"print"}


def codigo_em_atributo(texto: str) -> list[tuple[str, int]]:
    achados = [
        (tipo, _linha(texto, m.start())) for tipo, regex in CODIGO_EM_ATRIBUTO.items() for m in regex.finditer(texto)
    ]
    for m in HX_TRIGGER.finditer(texto):
        if "[" in html.unescape(m.group(1)):
            achados.append(("filtro [..] no hx-trigger", _linha(texto, m.start())))
    for m in ENDERECO.finditer(texto):
        endereco = re.sub(r"[\x00-\x20]", "", html.unescape(m.group(1).strip("\"'")))
        if endereco.lower().startswith("javascript:"):
            achados.append(("javascript: no endereço", _linha(texto, m.start())))
    for m in ANIMACAO.finditer(texto):
        valores = html.unescape(m.group(1).strip("\"'")).split(";")
        if any(re.sub(r"[\x00-\x20]", "", valor).lower().startswith("javascript:") for valor in valores):
            achados.append(("javascript: na animação de SVG", _linha(texto, m.start())))
    return sorted(achados, key=lambda achado: achado[1])


def check_j4() -> list[str]:
    defined: set[str] = set()
    for f in sorted(JS_DIR.rglob("*.js")):
        defined.update(WIN_ALIAS_RE.findall(f.read_text(encoding="utf-8", errors="replace")))

    viols: list[str] = []
    seen: set[tuple[str, str]] = set()
    for f in sorted(TMPL_DIR.rglob("*.html")):
        texto = f.read_text(encoding="utf-8", errors="replace")
        for tipo, lineno in codigo_em_atributo(texto):
            viols.append(
                f"  {_relativo(f)}:{lineno}: {tipo} com código escrito no HTML; "
                f"usar data-acao/data-ao-mudar e app/static/js/modules/acoes.js (J4)"
            )
        for m in DATA_ACAO_RE.finditer(texto):
            name = next((valor for valor in m.groups() if valor is not None), "")
            if name in _J4_NATIVOS or name in defined:
                continue
            key = (str(f), name)
            if key in seen:
                continue
            seen.add(key)
            viols.append(
                f"  {_relativo(f)}:{_linha(texto, m.start())}: ação '{name}' em data-acao=/data-ao-mudar= "
                f"sem alias window.{name} correspondente (J4)"
            )
    return viols


# ─── G. PWA precache aponta para arquivos existentes (J7) ────────────────────
# sw.js declara SHELL_ASSETS; `cache.addAll(SHELL_ASSETS)` no evento install
# falha atomicamente se qualquer path não existir — a PWA quebra silenciosamente
# no primeiro deploy. Escopo do verificador: só a EXISTÊNCIA dos arquivos do
# precache. O bump de SHELL_V ao alterar SHELL_ASSETS continua disciplina manual
# (checagem temporal/diff, fora de um checker de conteúdo estático). Entradas
# fora de `/static/` (ex.: `/offline`, rota do app) e CDN_ASSETS são ignoradas.
SHELL_ASSETS_RE = re.compile(r"SHELL_ASSETS\s*=\s*\[(.*?)\]", re.S)
STR_LITERAL_RE = re.compile(r"""['"]([^'"]+)['"]""")


def check_j7() -> list[str]:
    sw = JS_DIR / "sw.js"
    if not sw.exists():
        return []
    text = sw.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    m = SHELL_ASSETS_RE.search(text)
    if not m:
        return []
    viols: list[str] = []
    for entry in STR_LITERAL_RE.findall(m.group(1)):
        if not entry.startswith("/static/"):
            continue
        if (ROOT / "app" / entry.lstrip("/")).exists():
            continue
        lineno = next((i for i, ln in enumerate(lines, 1) if entry in ln), 0)
        if lineno and "noqa: J7" in lines[lineno - 1]:
            continue
        viols.append(
            f"  {_relativo(sw)}:{lineno}: SHELL_ASSETS referencia {entry}, que não existe "
            f"em app/static/ (J7 — precache quebraria no deploy)"
        )
    return viols


# ─── H. Idempotência HTMX (J6) — AVISO não-bloqueante ────────────────────────
# Heurística (NÃO falha o build — mesmo regime de J5). Para cada função nomeada
# chamada dentro de um listener htmx:afterSwap/htmx:afterSettle, se o corpo dessa
# função contém `.addEventListener(` sem nenhum idioma de guarda de idempotência
# conhecido, sinaliza como aviso. Idiomas de guarda cobertos: atributo data-*
# (`:not([data-…])` / `el.dataset.…`) e `if (…Ready…)`/`if (…Init…)`. NÃO cobre o padrão de guarda a
# nível de módulo (`if (document._respHandlerReady) return;` antes de um único
# listener delegado — responsaveis.js/paciente-anexos.js): é idempotente por
# outro mecanismo, não uma violação; o aviso simplesmente não o rastreia.
AFTERSWAP_LISTENER_RE = re.compile(r"addEventListener\(\s*['\"]htmx:(?:afterSwap|afterSettle)['\"]\s*,")
JS_CALL_RE = re.compile(r"\b([A-Za-z_$][\w$.]*)\s*\(")
ADD_LISTENER_RE = re.compile(r"\.addEventListener\s*\(")
_J6_GUARD_TOKENS = (".dataset.", ":not([data-")
_J6_GUARD_IF_RE = re.compile(r"if\s*\([^)]*(?:Ready|Init)[^)]*\)", re.IGNORECASE)


def _js_function_body(text: str, start: int, max_len: int = 8000) -> str:
    # Do primeiro `{` em/após `start` até a `}` que zera a profundidade de chaves.
    # Mesmo espírito de _enclosing_block() de check_html_conformance.py, mas por
    # `{`/`}` de JS em vez de <div>/</div>.
    open_idx = text.find("{", start)
    if open_idx == -1:
        return ""
    depth = 0
    limit = min(len(text), open_idx + max_len)
    for i in range(open_idx, limit):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i]
    return text[open_idx + 1 : limit]


def check_j6() -> list[str]:
    func_bodies: dict[str, tuple[str, int, str]] = {}
    texts: list[tuple[str, str]] = []
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _J3_EXCEPT:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        texts.append((_relativo(f), text))
        for m in FUNC_DECL_RE.finditer(text):
            name = m.group(1)
            if name in func_bodies:
                continue
            lineno = text[: m.start()].count("\n") + 1
            func_bodies[name] = (_relativo(f), lineno, _js_function_body(text, m.end()))

    warns: list[str] = []
    seen: set[str] = set()
    for _rel, text in texts:
        for m in AFTERSWAP_LISTENER_RE.finditer(text):
            listener_body = _js_function_body(text, m.end())
            for cm in JS_CALL_RE.finditer(listener_body):
                called = cm.group(1).split(".")[-1]
                if called in seen or called not in func_bodies:
                    continue
                fpath, flineno, fbody = func_bodies[called]
                if not ADD_LISTENER_RE.search(fbody):
                    continue
                if any(tok in fbody for tok in _J6_GUARD_TOKENS) or _J6_GUARD_IF_RE.search(fbody):
                    continue
                if "noqa: J6" in fbody:
                    continue
                seen.add(called)
                warns.append(
                    f"  {fpath}:{flineno}: reinicializador '{called}' chamado em htmx:afterSwap/"
                    f"afterSettle contém .addEventListener sem guarda de idempotência conhecida (J6)"
                )
    return warns


# ─── I. Função utilitária duplicada entre arquivos (J13) ─────────────────────
# Função nomeada (`function nome(...)` ou arrow `const nome = (...) => {}`) OU
# callback anônimo (`function (...) {}` ou `(...) => {}` usado direto como
# argumento, sem nome) cujo texto (declaração até a `}` que fecha o corpo,
# normalizado por whitespace) é IDÊNTICO em 2+ arquivos .js de app/static/js/
# — deve ser extraído para um módulo comum e reusado via QiON.<Modulo>.
# Limiar: >=5 linhas não-vazias.
#
# Extensão p/ callbacks anônimos (achado coevolutivo de 2026-08-29: a
# duplicação original das máscaras de CPF/telefone entre forms.js e
# validation.js vivia dentro de `el.addEventListener('input', () => {...})` —
# um callback nunca nomeado, fora do alcance das duas regexes originais, que
# só reconhecem declaração nomeada). Exclui-se do escopo de busca a PRÓPRIA
# IIFE de topo de cada arquivo (o wrapper `(function () {...}())` ou
# `QiON.<Modulo> = (function () {...}())` que J3 já exige de todo arquivo):
# sem essa exclusão, dois arquivos pequenos e coincidentemente idênticos por
# inteiro reportariam a MESMA duplicação duas vezes (uma vez como "o arquivo
# inteiro bate", outra vez como "o callback interno bate") — e um arquivo
# comparado consigo mesmo por estrutura (wrapper idêntico, corpo diferente)
# passaria a falso positivo. Excluindo só o wrapper de topo, sobra exatamente
# o callback interno realmente duplicado, sem redundância.
#
# sw.js roda em escopo próprio (ServiceWorkerGlobalScope) e fica de fora, como
# nos checks A/D. Escape: `// noqa: J13` / `/* noqa: J13 */` na declaração ou no
# corpo. Comparação e agrupamento via scripts/_dup_detect.py.
J13_FUNC_RE = re.compile(r"\bfunction\s+(\w+)\s*\([^)]*\)\s*(?=\{)")
J13_ARROW_RE = re.compile(r"\b(?:const|let)\s+(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>\s*(?=\{)")
J13_ANON_FUNC_RE = re.compile(r"\bfunction\s*\([^)]*\)\s*(?=\{)")
J13_ANON_ARROW_RE = re.compile(r"(?<![\w$])\([^()]*\)\s*=>\s*(?=\{)")
J13_MIN_LINES = 5


def _j13_span(text: str, decl_start: int, max_len: int = 8000) -> str:
    open_idx = text.find("{", decl_start)
    if open_idx == -1:
        return ""
    depth = 0
    for i in range(open_idx, min(len(text), open_idx + max_len)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[decl_start : i + 1]
    return text[decl_start : min(len(text), open_idx + max_len)]


def _j13_wrapper_func_start(text: str) -> int | None:
    """Posição, em `text`, do `function` da IIFE de topo do arquivo (a mesma que
    J3/IIFE_HEAD/IIFE_NS_HEAD reconhecem) -- ou None se o arquivo não seguir o
    padrão. Usada só p/ excluir esse `function` específico da varredura de
    callbacks anônimos do J13 (ver comentário acima da seção)."""
    head = _strip_leading_comments(text)
    m = IIFE_HEAD.match(head) or IIFE_NS_HEAD.match(head)
    if not m:
        return None
    start_in_head = m.end() - len("function")
    return (len(text) - len(head)) + start_in_head


def check_j13() -> list[str]:
    blocks: list[_dup_detect.Block] = []
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _SW:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        named_arrow_spans = [(m.start(), m.end()) for m in J13_ARROW_RE.finditer(text)]
        wrapper_pos = _j13_wrapper_func_start(text)

        for rx in (J13_FUNC_RE, J13_ARROW_RE):
            for m in rx.finditer(text):
                span = _j13_span(text, m.start())
                if not span or "noqa: J13" in span:
                    continue
                lineno = text[: m.start()].count("\n") + 1
                blocks.append(
                    _dup_detect.Block(path=_relativo(f), name=m.group(1), lineno=lineno, lines=tuple(span.splitlines()))
                )

        for rx, label in (
            (J13_ANON_FUNC_RE, "callback anônimo (function)"),
            (J13_ANON_ARROW_RE, "callback anônimo (arrow)"),
        ):
            for m in rx.finditer(text):
                if rx is J13_ANON_FUNC_RE and wrapper_pos is not None and m.start() == wrapper_pos:
                    continue  # a própria IIFE de topo do arquivo (exigida por J3) -- não é "callback"
                if rx is J13_ANON_ARROW_RE and any(s <= m.start() < e for s, e in named_arrow_spans):
                    continue  # já é uma arrow NOMEADA (const/let x = (...) => {), coberta acima
                span = _j13_span(text, m.start())
                if not span or "noqa: J13" in span:
                    continue
                lineno = text[: m.start()].count("\n") + 1
                blocks.append(
                    _dup_detect.Block(path=_relativo(f), name=label, lineno=lineno, lines=tuple(span.splitlines()))
                )

    viols: list[str] = []
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=J13_MIN_LINES):
        locs = " ≡ ".join(f"{m.path}:{m.lineno}" for m in grp.members)
        first = grp.members[0]
        if first.name.startswith("callback anônimo"):
            viols.append(
                f"  {first.path}:{first.lineno}: {first.name} ({len(first.lines)} linhas) "
                f"duplicado entre arquivos — extrair p/ módulo comum (J13) :: {locs}"
            )
        else:
            viols.append(
                f"  {first.path}:{first.lineno}: função '{first.name}' ({len(first.lines)} linhas) "
                f"duplicada entre arquivos — extrair p/ módulo comum (J13) :: {locs}"
            )
    return viols


# ─── J. Constante (string literal) duplicada entre arquivos (J14) ────────────
# String literal significativa repetida IDÊNTICA em 2+ arquivos .js de
# app/static/js/ deve residir em QiON.constants (modules/constants.js) e ser
# referenciada de lá — nunca copiada. Para não afogar o sinal em plumbing de DOM
# (ids/classes/eventos genéricos), a regra é POSITIVA: só entram quatro categorias
# bem definidas —
#   url     : rota/URL absoluta (começa com "/" + letra, sem espaço)
#   erro-js : nome de erro JS ("AbortError", "<Nome>Error")
#   id-erro : id de container de erro do projeto ("erro-conteudo", "erro-pessoa")
#   msg     : mensagem ao usuário (frase: tem espaço, começa com letra, termina
#             em .!?, sem "<", >=12 chars)
# "chaves de storage" (localStorage/sessionStorage) não têm ocorrência no projeto.
# sw.js fica de fora (escopo próprio, paths de precache). Escape: `// noqa: J14`
# na linha. Agrupamento via scripts/_dup_detect.py (cada literal = Block de 1 linha).
J14_STR_RE = re.compile(r"'([^'\\\n]*(?:\\.[^'\\\n]*)*)'|\"([^\"\\\n]*(?:\\.[^\"\\\n]*)*)\"")
J14_LINE_COMMENT_RE = re.compile(r"//.*$", re.MULTILINE)
J14_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


def _j14_category(s: str) -> str | None:
    if s != s.strip() or len(s) < 4:
        return None
    if " " not in s and re.match(r"^/[A-Za-z]", s):
        return "url"
    if re.fullmatch(r"[A-Za-z]+Error", s):
        return "erro-js"
    if re.match(r"^erro[-_][a-z]", s):
        return "id-erro"
    if " " in s and s[0].isalpha() and "<" not in s and len(s) >= 12 and s[-1] in ".!?":
        return "msg"
    return None


def check_j14() -> list[str]:
    blocks: list[_dup_detect.Block] = []
    for f in sorted(JS_DIR.rglob("*.js")):
        if f.name in _SW:
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        scrubbed = J14_BLOCK_COMMENT_RE.sub("", J14_LINE_COMMENT_RE.sub("", text))
        lines = text.splitlines()
        seen_here: set[str] = set()
        for m in J14_STR_RE.finditer(scrubbed):
            s = m.group(1) if m.group(1) is not None else m.group(2)
            if s in seen_here or _j14_category(s) is None:
                continue
            seen_here.add(s)
            lineno = scrubbed[: m.start()].count("\n") + 1
            if lineno - 1 < len(lines) and "noqa: J14" in lines[lineno - 1]:
                continue
            blocks.append(_dup_detect.Block(path=_relativo(f), name=s, lineno=lineno, lines=(s,)))
    viols: list[str] = []
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=1):
        locs = ", ".join(f"{m.path}:{m.lineno}" for m in grp.members)
        first = grp.members[0]
        viols.append(
            f"  {first.path}:{first.lineno}: string {first.name!r} ({_j14_category(first.name)}) repetida em "
            f"{len(grp.members)} arquivos — mover p/ QiON.constants (J14) :: {locs}"
        )
    return viols


# ─── K. Erro de fetch sem tratar (J15) ───────────────────────────────────────
# (a) alert() foge do padrão do aviso (QiON.UI.showToast) e trava a tela.
# (b) `location.href = <resp>.url` até 15 linhas depois do fetch( sem nenhum `.ok`
#     no trecho: num erro do servidor o navegador abre por GET a URL do POST e mostra
#     {"detail":"Method Not Allowed"} (achado 15). Ler o motivo com QiON.UI.mensagemErro.
# (c) `if (!<resp>.ok)` cujo ramo sai com `return` sem mostrar o motivo (QiON.UI.mensagemErro,
#     QiON.UI.showToast ou o campo `.erro` do JSON): o erro do servidor some sem aviso (item 1.17).
# (d) `.then(r => r.json())` ou `r.ok ? r.json() : []`: lê o JSON sem olhar resp.ok, ou devolve vazio
#     sem aviso; num erro {"detail"} a tela mostrava sucesso ou apagava a lista calada (item 1.41).
# (e) `.catch(() => {})`: cala o erro sem aviso (item 1.41).
# (f) `<el>.innerHTML = await <resp>.text()` sem `<resp>.ok` e `<resp>.redirected` desde o fetch( (até
#     15 linhas antes): num erro a área mostrava o JSON cru {"detail"}, e com a sessão vencida a tela
#     de login (item 1.44).
# Limite: a busca é linha a linha; `.then(r =>` com o `r.json()` na linha seguinte não é visto.
# Escape: `noqa: J15` na linha.
J15_ALERT_RE = re.compile(r"(?<![\w.$-])alert\s*\(")
J15_NAVEGA_URL_RE = re.compile(r"location\.href\s*=.*\b\w+\.url\b")
J15_OK_FALSO_RE = re.compile(r"if\s*\(\s*!\s*[\w.]+\.ok\s*\)")
J15_MOSTRA_MOTIVO_RE = re.compile(r"mensagemErro|showToast|\.erro\b")
J15_SO_JSON_RE = re.compile(r"\.then\(\s*\(?\s*(\w+)\s*\)?\s*=>\s*\1\.json\(\)\s*\)")
J15_TERNARIO_RE = re.compile(r"\b(\w+)\.ok\s*\?\s*\1\.json\(\)")
J15_CATCH_VAZIO_RE = re.compile(r"\.catch\(\s*(?:\(\s*\w*\s*\)|\w+)\s*=>\s*\{\s*\}\s*\)")
J15_TEXTO_NA_TELA_RE = re.compile(r"\binnerHTML\s*=\s*await\s+(\w+)\.text\(\)")
J15_JANELA = 15


def _j15_inicio_do_fetch(lines: list[str], i: int) -> int | None:
    return next((k for k in range(i, max(-1, i - J15_JANELA), -1) if "fetch(" in lines[k]), None)


def _j15_ramo_do_ok_falso(lines: list[str], i: int, fim: int) -> str:
    resto = lines[i][fim:].lstrip()
    if not resto.startswith("{"):
        return resto.split(";", 1)[0]
    trecho = [resto]
    abertas = resto.count("{") - resto.count("}")
    k = i + 1
    while abertas > 0 and k < min(len(lines), i + J15_JANELA):
        trecho.append(lines[k])
        abertas += lines[k].count("{") - lines[k].count("}")
        k += 1
    return "\n".join(trecho)


def _j15_arquivos() -> list[Path]:
    js = [f for f in sorted(JS_DIR.rglob("*.js")) if f.name not in _SW]
    return js + sorted(TMPL_DIR.rglob("*.html"))


def check_j15() -> list[str]:
    viols: list[str] = []
    for f in _j15_arquivos():
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        rel = _relativo(f)
        for i, ln in enumerate(lines):
            if "noqa: J15" in ln:
                continue
            if J15_ALERT_RE.search(ln):
                viols.append(f"  {rel}:{i + 1}: alert() — usar QiON.UI.showToast (J15)")
                continue
            if J15_SO_JSON_RE.search(ln) or J15_TERNARIO_RE.search(ln):
                viols.append(
                    f"  {rel}:{i + 1}: lê .json() sem olhar resp.ok (ou devolve vazio sem aviso) — "
                    f"mostrar o motivo com QiON.UI.mensagemErro (J15)"
                )
            if J15_CATCH_VAZIO_RE.search(ln):
                viols.append(f"  {rel}:{i + 1}: .catch vazio cala o erro — mostrar o aviso ou dispensar (J15)")
            na_tela = J15_TEXTO_NA_TELA_RE.search(ln)
            if na_tela:
                inicio = _j15_inicio_do_fetch(lines, i)
                trecho = "\n".join(lines[inicio : i + 1]) if inicio is not None else ""
                resp = na_tela.group(1)
                if inicio is not None and (f"{resp}.ok" not in trecho or f"{resp}.redirected" not in trecho):
                    viols.append(
                        f"  {rel}:{i + 1}: põe o .text() da resposta na tela sem olhar resp.ok e "
                        f"resp.redirected — mostrar o motivo com QiON.UI.mensagemErro (J15)"
                    )
            ok_falso = J15_OK_FALSO_RE.search(ln)
            if ok_falso:
                ramo = _j15_ramo_do_ok_falso(lines, i, ok_falso.end())
                if re.search(r"\breturn\b", ramo) and not J15_MOSTRA_MOTIVO_RE.search(ramo):
                    viols.append(
                        f"  {rel}:{i + 1}: sai com return quando resp.ok é falso, sem aviso — "
                        f"mostrar o motivo com QiON.UI.mensagemErro (J15)"
                    )
                continue
            if not J15_NAVEGA_URL_RE.search(ln):
                continue
            inicio = _j15_inicio_do_fetch(lines, i)
            if inicio is None:
                continue
            if not any(".ok" in trecho for trecho in lines[inicio : i + 1]):
                viols.append(
                    f"  {rel}:{i + 1}: navega para a URL da resposta do fetch() sem olhar resp.ok — "
                    f"mostrar o motivo com QiON.UI.mensagemErro (J15)"
                )
    return viols


# ─── Resumo e saída ──────────────────────────────────────────────────────────
SEP = "─" * 70
LINE = "═" * 70

if __name__ == "__main__":
    j1_viols = check_j1()
    j2_viols = check_j2()
    data_acao_count, data_ao_mudar_count = contar_acoes_por_data()
    j5_warns = check_j5()
    j3_viols = check_j3()
    j4_viols = check_j4()
    j7_viols = check_j7()
    j13_viols = check_j13()
    j14_viols = check_j14()
    j15_viols = check_j15()
    j6_warns = check_j6()

    all_violations = j1_viols + j2_viols + j3_viols + j4_viols + j7_viols + j13_viols + j14_viols + j15_viols

    print(f"\n{LINE}")
    print("  VERIFICADOR DE CONFORMIDADE JS — QiON")
    print(LINE)
    print(f"\n  [A] `var` em static/js/*.js (J1) ....... {len(j1_viols):>4} violação(ões)")
    print(f"  [B] <script> com código em templates (J2) {len(j2_viols):>4} violação(ões)")
    print(f"  [C] data-acao= em templates (info) ..... {data_acao_count:>4}")
    print(f"      data-ao-mudar= em templates (info) . {data_ao_mudar_count:>4}")
    print(f"  [D] candidatos a código morto (J5) (aviso) {len(j5_warns):>4}")
    print(f"  [E] encapsulamento IIFE (J3) ........... {len(j3_viols):>4} violação(ões)")
    print(f"  [F] código no HTML ou ação sem alias (J4) {len(j4_viols):>4} violação(ões)")
    print(f"  [G] precache PWA inexistente (J7) ...... {len(j7_viols):>4} violação(ões)")
    print(f"  [H] idempotência HTMX (J6) (aviso) ..... {len(j6_warns):>4}")
    print(f"  [I] função utilitária duplicada (J13) .. {len(j13_viols):>4} violação(ões)")
    print(f"  [J] constante duplicada entre .js (J14)  {len(j14_viols):>4} violação(ões)")
    print(f"  [K] erro de fetch sem tratar (J15) ..... {len(j15_viols):>4} violação(ões)")
    print()

    if not QUIET or all_violations:
        if j1_viols:
            print(SEP)
            print("  [A] VIOLAÇÕES — uso de `var`")
            print(SEP)
            for v in j1_viols:
                print(v)
            print()

        if j2_viols:
            print(SEP)
            print("  [B] VIOLAÇÕES — <script> com código no template")
            print(SEP)
            for v in j2_viols:
                print(v)
            print()

        if j3_viols:
            print(SEP)
            print("  [E] VIOLAÇÕES — encapsulamento IIFE (J3)")
            print(SEP)
            for v in j3_viols:
                print(v)
            print()

        if j4_viols:
            print(SEP)
            print("  [F] VIOLAÇÕES — código no HTML ou ação sem alias (J4)")
            print(SEP)
            for v in j4_viols:
                print(v)
            print()

        if j7_viols:
            print(SEP)
            print("  [G] VIOLAÇÕES — precache PWA aponta para arquivo inexistente (J7)")
            print(SEP)
            for v in j7_viols:
                print(v)
            print()

        if j13_viols:
            print(SEP)
            print("  [I] VIOLAÇÕES — função utilitária duplicada entre arquivos (J13)")
            print(SEP)
            for v in j13_viols:
                print(v)
            print()

        if j14_viols:
            print(SEP)
            print("  [J] VIOLAÇÕES — constante (string) duplicada entre arquivos (J14)")
            print(SEP)
            for v in j14_viols:
                print(v)
            print()

        if j15_viols:
            print(SEP)
            print("  [K] VIOLAÇÕES — erro de fetch sem tratar (J15)")
            print(SEP)
            for v in j15_viols:
                print(v)
            print()

    if j6_warns:
        print(SEP)
        print("  [H] AVISOS — idempotência HTMX (J6 — não falha o build)")
        print(SEP)
        for w in j6_warns:
            print(w)
        print()

    if j5_warns:
        print(SEP)
        print("  [D] AVISOS — candidatos a código morto (J5 — não falha o build)")
        print(SEP)
        for w in j5_warns:
            print(w)
        print()

    if all_violations:
        print(f"✗  FALHOU — {len(all_violations)} violação(ões) encontrada(s). Resolva antes de fazer merge.\n")
        sys.exit(1)

    print("✓  OK — sem violações de conformidade JS.\n")
    sys.exit(0)
