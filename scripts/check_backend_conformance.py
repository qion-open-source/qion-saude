#!/usr/bin/env python3
"""
check_backend_conformance.py — QiON Backend Conformance Checker
Detects BR1/BR2/BR12 (app/repositories), BR3/BR13 (app/routers), BR4/BR5 (app/services),
BR8 (app/services + app/repositories), BR14 (app/services + app/whatsapp), BR15 (app/migrations) e
BR16 e BR17 (app/) e BR18 (app/migrations contra a última tag vX.Y.Z) violations.
Reference: docs/especificacao_crud_lista_gerenciavel.md §5.1, §5.2, §6 e §6.4;
docs/padroes_canonicos.md §6 (BR17) e §14 (BR18).
Returns exit code 1 if any violations are found.

Usage: python scripts/check_backend_conformance.py [--summary]
"""

import ast
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _dup_detect  # noqa: E402

ROOT = Path(__file__).parent.parent
REPOS_DIR = ROOT / "app" / "repositories"
ROUTERS_DIR = ROOT / "app" / "routers"
SERVICES_DIR = ROOT / "app" / "services"

violations: dict[str, list[tuple]] = defaultdict(list)
# Avisos não-bloqueantes -- mesmo mecanismo de check_html_conformance.py/check_js_conformance.py:
# impressos à parte, fora da soma que decide o exit code.
warnings: dict[str, list[tuple]] = defaultdict(list)


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def add_warning(rule: str, path: Path, lineno: int, line: str):
    warnings[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []


# ── BR1: coluna com LIKE sem normalize() ─────────────────────────────────────
# Heurística estrutural: sinaliza qualquer `<coluna> LIKE ?` cuja coluna não esteja
# envolvida por normalize(...), exceto a lista de exceção (colunas código/numéricas,
# sem acento/case a normalizar). Padrão canônico: normalize(col) LIKE normalize(?)
# com f"%{busca}%" como param. Adicionar noqa: BR1 na linha para suprimir casos legítimos.

BR1_EXEMPT_COLS = {
    "cpf",
    "cnpj",
    "codigo",
    "codigo_pop",
    "numero",
    "numero_telefone",
    "numero_documento",
    "data_programada",
    "mime_type",
    "padrao",
}
BR1_UNNORMALIZED_LIKE_RE = re.compile(
    r"(?<!normalize\()\b(?:(\w+)\.)?(\w+)\s+LIKE\s+\?",
    re.I,
)


def check_br1():
    for path in sorted(REPOS_DIR.glob("*.py")):
        for i, line in enumerate(read_lines(path), 1):
            if "noqa: BR1" in line:
                continue
            for m in BR1_UNNORMALIZED_LIKE_RE.finditer(line):
                col = m.group(2)
                if col.lower() in BR1_EXEMPT_COLS:
                    continue
                add("BR1", path, i, line)


# ── BR2: padrão LIKE '%' || ? || '%' — não canônico ─────────────────────────
# Substitua por: normalize(col) LIKE normalize(?)  e passe f"%{q}%" como param.

CONCAT_LIKE_RE = re.compile(r"LIKE\s+['\"]%['\"]?\s*\|\|", re.I)


def check_br2():
    for path in sorted(REPOS_DIR.glob("*.py")):
        for i, line in enumerate(read_lines(path), 1):
            if "noqa: BR2" in line:
                continue
            if CONCAT_LIKE_RE.search(line):
                add("BR2", path, i, line)


# ── BR3: query param de filtro int|None direto — sem conversão segura ───────
# Formulários de filtro HTMX enviam todos os campos via hx-include; um select "Todos" ou
# campo vazio chega como "" e FastAPI não converte "" em int | None, respondendo 422 para a
# requisição inteira. Padrão canônico: receber como str = "" e converter com
# query_int_opcional (app/utils.py). Análise por AST (item 17.9, R6-04): só os parâmetros de
# funções de rota (decorador @<objeto>.get/post/put/patch/delete/api_route); helper sem decorador
# de rota não recebe query string. Os nomes de BR3_PARAMS_PAGINACAO vêm do <select> de
# PAGE_SIZE_OPCOES, de hx-vals numérico ou de hidden com default(0) e mantêm o 422 nativo, como
# page. Adicionar noqa: BR3 na linha do parâmetro para exceções legítimas (param nunca
# alimentado por form HTMX, ex.: link direto com id numérico).

BR3_ROTA_METODOS = frozenset({"get", "post", "put", "patch", "delete", "api_route"})
BR3_PARAMS_PAGINACAO = frozenset({"page_size", "primeiro_registro", "ret_page_size"})


def _br3_rota(funcao) -> bool:
    return any(
        isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in BR3_ROTA_METODOS
        for d in funcao.decorator_list
    )


def _br3_e_int(no) -> bool:
    return isinstance(no, ast.Name) and no.id == "int"


def _br3_e_none(no) -> bool:
    return isinstance(no, ast.Constant) and no.value is None


def _br3_int_opcional(anotacao) -> bool:
    if isinstance(anotacao, ast.BinOp) and isinstance(anotacao.op, ast.BitOr):
        lados = (anotacao.left, anotacao.right)
        return any(map(_br3_e_int, lados)) and any(map(_br3_e_none, lados))
    return (
        isinstance(anotacao, ast.Subscript)
        and isinstance(anotacao.value, ast.Name)
        and anotacao.value.id == "Optional"
        and _br3_e_int(anotacao.slice)
    )


def _br3_default_none(default) -> bool:
    if _br3_e_none(default):
        return True
    if not (isinstance(default, ast.Call) and isinstance(default.func, ast.Name) and default.func.id == "Query"):
        return False
    if default.args:
        return _br3_e_none(default.args[0])
    return any(k.arg == "default" and _br3_e_none(k.value) for k in default.keywords)


def _br3_parametros(funcao):
    args = funcao.args
    posicionais = args.posonlyargs + args.args
    defaults = [None] * (len(posicionais) - len(args.defaults)) + list(args.defaults)
    yield from zip(posicionais, defaults, strict=True)
    yield from zip(args.kwonlyargs, args.kw_defaults, strict=True)


def check_br3():
    for path in sorted(ROUTERS_DIR.glob("*.py")):
        lines = read_lines(path)
        try:
            arvore = ast.parse("\n".join(lines))
        except SyntaxError:
            continue
        for funcao in ast.walk(arvore):
            if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef)) or not _br3_rota(funcao):
                continue
            for arg, default in _br3_parametros(funcao):
                if default is None or arg.arg in BR3_PARAMS_PAGINACAO:
                    continue
                if not (_br3_int_opcional(arg.annotation) and _br3_default_none(default)):
                    continue
                line = lines[arg.lineno - 1]
                if "noqa: BR3" in line:
                    continue
                add("BR3", path, arg.lineno, line)


# ── BR4: upload de usuário gravado sob app/static/ ───────────────────────────
# app/static/ é servido publicamente pelo nginx no VPS e é tratado como
# artefato de runtime (.gitignore) sem chown pós-deploy — gravar upload de
# usuário ali causa 500 por permissão em produção e expõe dado sem controle
# de acesso (LGPD). Padrão canônico: pasta_quion() (app/sync/paths_frozen.py)
# + entrega via rota autenticada com FileResponse. Ver editor_imagens.py.
# Adicionar noqa: BR4 na linha para exceções legítimas.

STATIC_UPLOADS_RE = re.compile(r"""["']static["'][^\n]{0,40}["']uploads["']""")


def check_br4():
    for path in sorted(SERVICES_DIR.glob("*.py")):
        for i, line in enumerate(read_lines(path), 1):
            if "noqa: BR4" in line:
                continue
            if STATIC_UPLOADS_RE.search(line):
                add("BR4", path, i, line)


# ── BR8: except sqlite3.IntegrityError silenciado com corpo `pass` ──────────
# Convenção canônica já amplamente seguida: toda captura de sqlite3.IntegrityError
# traduz o erro — raise ValueError("mensagem amigável") from e (padrão dominante),
# resposta HTTP amigável direta no router, ou return False/True idempotente por
# design (índice único, comentado). Um corpo literalmente `pass` engole a violação
# de integridade sem erro para ninguém — o dado simplesmente desaparece. Heurística
# de arquivo único: sinaliza `except sqlite3.IntegrityError[ as e]:` cujo primeiro
# statement (ignorando linhas em branco e comentários) seja `pass`. NÃO rastreia se
# um `raise` bare nas camadas superiores é "amigável o suficiente" — isso exigiria
# análise cross-file que este checker não faz (mesma limitação de BR1_EXEMPT_COLS).
# Verificador preventivo/de regressão: 0 ocorrências reais hoje.
# Adicionar noqa: BR8 na linha do `except` ou do `pass` para exceções legítimas.

BR8_EXCEPT_RE = re.compile(r"^\s*except\s+sqlite3\.IntegrityError\b[^:]*:\s*(#.*)?$")


def check_br8():
    for base in (SERVICES_DIR, REPOS_DIR):
        for path in sorted(base.glob("*.py")):
            lines = read_lines(path)
            for i, line in enumerate(lines, 1):
                if not BR8_EXCEPT_RE.match(line):
                    continue
                if "noqa: BR8" in line:
                    continue
                body = None
                body_lineno = None
                for j in range(i, len(lines)):
                    stripped = lines[j].strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    body = stripped
                    body_lineno = j + 1
                    break
                if body is None:
                    continue
                if body.split("#", 1)[0].strip() != "pass":
                    continue
                if "noqa: BR8" in lines[body_lineno - 1]:
                    continue
                add("BR8", path, i, line)


# ── BR5: mutação de negócio sem registro na trilha de auditoria ─────────────
# app/services/auditoria.py::registrar() é o mecanismo canônico de trilha de
# auditoria. Heurística de arquivo único: dentro de um arquivo de app/services/
# que JÁ referencia `auditoria.registrar(` (prova que o domínio "possui" trilha
# — os serviços que nunca a usam ficam fora de escopo; não é papel deste checker
# decidir se um domínio deveria passar a ter auditoria), para cada função de
# nível de módulo (bloco de `def ` na coluna 0 até o próximo `def ` na coluna 0)
# que contém `conn.commit()`, sinaliza se o mesmo bloco não contém
# `auditoria.registrar(`.
# O delimitador de bloco é `^def ` ou `^async def ` — ambas as formas de função
# de nível de módulo abrem bloco próprio para o scanner.
# Adicionar noqa: BR5 na linha do `def` para mutações que legitimamente não são
# "de negócio" (ex.: contagem de tentativa de login).

BR5_DEF_RE = re.compile(r"^(?:async )?def \w")


def check_br5():
    for path in sorted(SERVICES_DIR.glob("*.py")):
        lines = read_lines(path)
        if not any("auditoria.registrar(" in ln for ln in lines):
            continue
        defs = [k for k, ln in enumerate(lines) if BR5_DEF_RE.match(ln)]
        for idx, start in enumerate(defs):
            end = defs[idx + 1] if idx + 1 < len(defs) else len(lines)
            block = lines[start:end]
            if not any("conn.commit()" in ln for ln in block):
                continue
            if any("auditoria.registrar(" in ln for ln in block):
                continue
            if "noqa: BR5" in lines[start]:
                continue
            add("BR5", path, start + 1, lines[start])


# ── BR12: ORDER BY de listagem paginada sem tiebreaker estável ──────────────
# ORDER BY por uma coluna não-única + LIMIT ? OFFSET ? produz ordem instável
# entre páginas (linhas com valor igual na coluna de ordenação podem repetir ou
# sumir ao paginar). Padrão canônico: segunda coluna de desempate estável, ex.:
# `ORDER BY x.criado_em DESC, x.id DESC` (ver auditoria.py, financeiro.py).
# Heurística: para cada `LIMIT ? OFFSET ?` em app/repositories/*.py, procura o
# `ORDER BY` imediatamente anterior (janela curta, cobrindo f-string de linha
# única e SQL multi-linha) e conta vírgulas de nível 0 na lista de colunas —
# zero vírgula = órfã de single-column order = violação. Uma segunda coluna
# qualquer (não precisa ser `id`) já conta como conforme.
# LIMITAÇÃO DE ESCOPO CONHECIDA (mesma disciplina de BR1_EXEMPT_COLS): quando o
# ORDER BY é montado numa variável interpolada (ex.: `{_ORDER}` em
# calendario.py) o checker não resolve estaticamente e não sinaliza — conferido
# manualmente que calendario.py._ORDER tem 4 critérios de desempate (estável).
# Adicionar noqa: BR12 na cláusula para exceções legítimas.

BR12_LIMIT_OFFSET_RE = re.compile(r"LIMIT\s+\?\s+OFFSET\s+\?", re.I)
BR12_ORDER_BY_RE = re.compile(r"ORDER\s+BY\b", re.I)


def _br12_top_level_commas(clause: str) -> int:
    depth = 0
    commas = 0
    for ch in clause:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            commas += 1
    return commas


def check_br12():
    for path in sorted(REPOS_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for m in BR12_LIMIT_OFFSET_RE.finditer(text):
            window = text[max(0, m.start() - 400) : m.start()]
            matches = list(BR12_ORDER_BY_RE.finditer(window))
            if not matches:
                continue  # ORDER BY resolvido via variável — limitação documentada
            order_abs = m.start() - len(window) + matches[-1].end()
            clause = text[order_abs : m.start()]
            if "noqa: BR12" in text[order_abs : m.end()]:
                continue
            if _br12_top_level_commas(clause) == 0:
                lineno = text[:order_abs].count("\n") + 1
                snippet = text.splitlines()[lineno - 1] if lineno - 1 < len(text.splitlines()) else clause
                add("BR12", path, lineno, snippet)


# ── BR6 (AVISO NÃO-BLOQUEANTE): router captura ValueError de service sem status HTTP de erro ──
# A maioria das rotas HTMX responde a falha de validação com
# TemplateResponse/JSONResponse + status_code=422/404/409 explícito (ou raise
# HTTPException). Quando o corpo de um `except ... ValueError ...:` — de um `try:`
# que chama um service (`svc*.`/`service*.`) — não define status HTTP de erro
# nenhum, a falha responde 200 implícito (padrão observado: `except ...: pass` em
# handlers de toggle, ou `return HTMLResponse(...)`/`erro = str(e)` sem
# status_code). Corrigir cada ponto exige verificação individual do swap do HTMX
# daquela tela (hx-swap/hx-target podem ter sido configurados assumindo 200) —
# trabalho de produto, não fix mecânico. Por isso é AVISO, não vinculante (mesma
# classe de risco da reclassificação de H16).
# Escopo: o corpo verificado é só o do próprio bloco `except` (linhas mais
# indentadas que o `except`, até o primeiro dedent) — evita pegar `status_code`
# de um bloco não relacionado mais abaixo no handler.
# Contam como tratamento (itens 17.40 e 17.41): no corpo do `except`, `status_code=`,
# `raise HTTPException`, `raise ErroTela` (app/erros.py, status padrão 400),
# `status_da_recusa(` ou `aplicar_toast(..., erro=...)`; e o toggle de §4.4 da
# especificação: corpo só com `<var> = str(<exc>)` e, adiante na mesma função de
# nível de módulo, `aplicar_toast(<resposta>, erro=<var>)`.
# Adicionar noqa: BR6 na linha do `except` para exceções.

BR6_EXCEPT_RE = re.compile(r"^(\s*)except\b[^\n]*\bValueError\b[^\n]*:")
BR6_SVC_CALL_RE = re.compile(r"\b(?:svc|service)\w*\.")
BR6_STATUS_RE = re.compile(r"status_code\s*=|raise (?:HTTPException|ErroTela)\b|\bstatus_da_recusa\(")
BR6_TOAST_ERRO_RE = re.compile(r"\baplicar_toast\([^\n]*\berro=")
BR6_NOME_EXCECAO_RE = re.compile(r"\bas\s+(\w+)\s*:")
BR6_GUARDA_ERRO_RE = re.compile(r"^\s*(\w+) = str\((\w+)\)\s*$")


def _br6_toggle_com_toast(lines: list[str], linha_except: str, bloco: list[str], fim_bloco: int) -> bool:
    nome = BR6_NOME_EXCECAO_RE.search(linha_except)
    corpo = [s for s in bloco if s.strip()]
    if not nome or len(corpo) != 1:
        return False
    guarda = BR6_GUARDA_ERRO_RE.match(corpo[0])
    if not guarda or guarda.group(2) != nome.group(1):
        return False
    toast = re.compile(rf"\baplicar_toast\([^\n]*\berro={re.escape(guarda.group(1))}\b")
    for s in lines[fim_bloco:]:
        if s.strip() and not s[0].isspace():
            return False
        if toast.search(s):
            return True
    return False


def check_br6():
    for path in sorted(ROUTERS_DIR.glob("*.py")):
        lines = read_lines(path)
        for i, line in enumerate(lines):
            m = BR6_EXCEPT_RE.match(line)
            if not m:
                continue
            if "noqa: BR6" in line:
                continue
            exc_indent = len(m.group(1))
            try_idx = None
            for j in range(i - 1, -1, -1):
                s = lines[j]
                if not s.strip():
                    continue
                if s.strip() == "try:" and (len(s) - len(s.lstrip())) == exc_indent:
                    try_idx = j
                    break
            if try_idx is None:
                continue
            if not any(BR6_SVC_CALL_RE.search(b) for b in lines[try_idx + 1 : i]):
                continue
            block = []
            for s in lines[i + 1 :]:
                if s.strip() and (len(s) - len(s.lstrip())) <= exc_indent:
                    break
                block.append(s)
            texto = "\n".join(block)
            if BR6_STATUS_RE.search(texto) or BR6_TOAST_ERRO_RE.search(texto):
                continue
            if _br6_toggle_com_toast(lines, line, block, i + 1 + len(block)):
                continue
            add_warning("BR6", path, i + 1, line)


# ── BR9 (AVISO NÃO-BLOQUEANTE): filtro de data de router sem validação de formato ──
# `app/routers/agendamentos.py` (e outros) recebe `data_inicio`/`data_fim` como
# `str` cru e repassa direto ao repositório, que monta `date(col) >= ?` com o
# parâmetro sem validar formato em nenhuma camada — ao contrário de
# `app/routers/atendimento.py`, que valida com `date.fromisoformat(...)` num
# try/except antes de usar. Data malformada não gera erro: gera um WHERE que
# silenciosamente não bate com nada (bug de correção silenciosa, pior que erro
# explícito). Escopo real é grande e o fix não é mecânico (cada endpoint precisa
# de uma decisão: ignorar o filtro? 422? default?) — por isso AVISO.
# Heurística: função de rota de `app/routers/*.py` (decorador de rota, o mesmo
# `_br3_rota` da BR3; item 17.40: helper sem decorador de rota não recebe query
# string, só valores já tratados pela rota chamadora) com parâmetro `data_inicio: str`
# ou `data_fim: str` (com ou sem `= ""`/`| None`; nomes prefixados `ret_` são só
# passagem de querystring de retorno e NÃO contam) cujo corpo (do `def` ao
# próximo `def`) não contém `fromisoformat` nem chama `sanitizar_periodo(`
# (helper canônico de `app/utils.py` que valida via `date.fromisoformat`,
# descarta o valor malformado e devolve a mensagem para `X-Toast-Warning`).
# Backlog em `docs/analise_regras_validacao_conformidade.md § 9`. Adicionar
# noqa: BR9 na linha do `def` da rota para exceções.

BR9_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?def\s+\w")
BR9_PARAM_RE = re.compile(r"(?<![\w])(?<!ret_)(?:data_inicio|data_fim)\s*:\s*str\b")


def check_br9():
    for path in sorted(ROUTERS_DIR.glob("*.py")):
        lines = read_lines(path)
        try:
            arvore = ast.parse("\n".join(lines))
        except SyntaxError:
            continue
        rotas = {
            f.lineno - 1
            for f in ast.walk(arvore)
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and _br3_rota(f)
        }
        defs = [k for k, ln in enumerate(lines) if BR9_DEF_RE.match(ln)]
        for idx, start in enumerate(defs):
            if start not in rotas:
                continue
            end = defs[idx + 1] if idx + 1 < len(defs) else len(lines)
            block = lines[start:end]
            joined = "\n".join(block)
            if not BR9_PARAM_RE.search(joined):
                continue
            if "fromisoformat" in joined or "sanitizar_periodo(" in joined:
                continue
            if "noqa: BR9" in lines[start]:
                continue
            add_warning("BR9", path, start + 1, lines[start])


# ── BR10: lógica de negócio duplicada entre arquivos de app/services/ ────────
# Função de nível de módulo (`def`/`async def` em app/services/*.py -- só o
# diretório raiz; app/services/implantacao/ é escopo de A3) cujo texto -- da linha
# `def` até a última linha do corpo, normalizado por whitespace -- é IDÊNTICO em
# 2+ arquivos distintos de services deve ser extraída para um módulo comum
# (app/services/_*_utils.py) e importada. Limiar: >=4 linhas não-vazias (o `def`
# conta); abaixo disso é glue trivial, não lógica de negócio a compartilhar
# (ex.: `_conteudo_tem_texto`, 2 linhas, fica de fora). Comparação/agrupamento
# via scripts/_dup_detect.py. Adicionar `noqa: BR10` na linha do def ou no corpo
# para exceções legítimas.
_DUP_FUNC_MIN_LINES = 4


def module_level_functions(path: Path) -> list:
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return []
    lines = src.splitlines()
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            seg = tuple(lines[node.lineno - 1 : node.end_lineno])
            out.append(_dup_detect.Block(path=path, name=node.name, lineno=node.lineno, lines=seg))
    return out


def check_br10():
    blocks = []
    for path in sorted(SERVICES_DIR.glob("*.py")):
        for b in module_level_functions(path):
            if "noqa: BR10" not in "\n".join(b.lines):
                blocks.append(b)
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=_DUP_FUNC_MIN_LINES):
        first = grp.members[0]
        locs = " == ".join(f"{Path(m.path).name}:{m.lineno}" for m in grp.members)
        add("BR10", Path(first.path), first.lineno, f"funcao '{first.name}' duplicada entre services: {locs}")


# ── BR11: query SQL duplicada ENTRE arquivos de app/repositories/ ────────────
# String passada a `.execute(...)` (literal simples, triple-quoted ou f-string --
# o TEXTO-FONTE, normalizado por whitespace) idêntica entre 2+ arquivos DISTINTOS
# de app/repositories/*.py. O texto da regra é "entre repositórios": escopo
# estrito cross-file; duplicata dentro do mesmo arquivo NÃO é violação BR11
# (é observação à parte). Ignora consultas triviais/curtas (< BR11_MIN_LEN chars
# normalizados) -- `<select> WHERE id = ?` e afins são estruturalmente idênticos
# em todo repo por design, não lógica de negócio compartilhada a extrair.
# Comparação/agrupamento via scripts/_dup_detect.py. Escape: `noqa: BR11` na linha.
BR11_MIN_LEN = 40


def _execute_sql_literals(path: Path):
    """(source_text_normalizado, lineno) para cada 1o argumento string/f-string
    de uma chamada `.execute(...)` no arquivo."""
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
        if not seg:
            continue
        norm = _dup_detect.normalize_line(seg)
        lineno = arg.lineno
        if lineno - 1 < len(src_lines) and "noqa: BR11" in src_lines[lineno - 1]:
            continue
        yield norm, lineno


def check_br11():
    blocks = []
    for path in sorted(REPOS_DIR.glob("*.py")):
        for norm, lineno in _execute_sql_literals(path):
            if len(norm) >= BR11_MIN_LEN:
                blocks.append(_dup_detect.Block(path=path, name=norm[:60], lineno=lineno, lines=(norm,)))
    for grp in _dup_detect.dedupe_blocks(blocks, min_lines=1):
        first = grp.members[0]
        locs = " == ".join(f"{Path(m.path).name}:{m.lineno}" for m in grp.members)
        add("BR11", Path(first.path), first.lineno, f"query duplicada entre repositorios ({locs}): {first.name}")


# ── BR13: erro mostrado ao usuário em texto puro ─────────────────────────────
# HTMLResponse ou PlainTextResponse com texto literal não vazio em app/routers/ vira
# página em branco só com a frase (navegação) ou toast "Erro 404" sem motivo (HTMX). Usar
# `raise ErroTela(mensagem, status)` de app/erros.py. HTMLResponse("") (204 do
# HTMX, bloco vazio) não é sinalizado. `noqa: BR13` na linha para exceções.
# Item 1.5 do painel "Backlog Aprendizado Coevolutivo": também o texto da exceção capturada
# (HTMLResponse(str(e))) e JSONResponse({"erro": ...}), que mostra o JSON cru na navegação.


_BR13_RESPOSTAS = ("HTMLResponse", "PlainTextResponse")


def _br13_texto_literal(node: ast.Call) -> bool:
    args = list(node.args[:1]) + [k.value for k in node.keywords if k.arg == "content"]
    for arg in args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value:
            return True
        if isinstance(arg, ast.JoinedStr):
            return True
    return False


def _br13_texto_da_excecao(node: ast.Call, nomes_excecao: set[str]) -> bool:
    args = list(node.args[:1]) + [k.value for k in node.keywords if k.arg == "content"]
    # Item 1.107: também o str(e) dentro de outra chamada, como HTMLResponse(_esc(str(e))).
    for no in (n for arg in args for n in ast.walk(arg)):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "str"):
            continue
        if len(no.args) == 1 and isinstance(no.args[0], ast.Name) and no.args[0].id in nomes_excecao:
            return True
    return False


def _br13_json_erro(node: ast.Call) -> bool:
    args = list(node.args[:1]) + [k.value for k in node.keywords if k.arg == "content"]
    for arg in args:
        if isinstance(arg, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "erro" for k in arg.keys):
            return True
    return False


def check_br13():
    for path in sorted(ROUTERS_DIR.glob("*.py")):
        lines = read_lines(path)
        try:
            tree = ast.parse("\n".join(lines))
        except SyntaxError:
            continue
        nomes_excecao = {n.name for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.name}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            nome = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if nome == "JSONResponse":
                sinalizar = _br13_json_erro(node)
            elif nome in _BR13_RESPOSTAS:
                sinalizar = _br13_texto_literal(node) or _br13_texto_da_excecao(node, nomes_excecao)
            else:
                continue
            if not sinalizar:
                continue
            line = lines[node.lineno - 1]
            if "noqa: BR13" in line:
                continue
            add("BR13", path, node.lineno, line)


# ── BR14: conferência que lê o banco feita só fora da transação ─────────────
# §6.2: a conferência que lê o banco e recusa (raise) antes do BEGIN IMMEDIATE é repetida dentro da
# transação. Escopo: funções de app/services/ (com subpastas) e app/whatsapp/ que abrem BEGIN IMMEDIATE
# (também dentro de if). Conferência de fora = `if` antes do BEGIN cujo teste usa o que um repositório
# (from app.repositories import x) ou um SELECT leu e cujo corpo recusa, ou a chamada solta a uma função
# que confere (tem uma conferência assim). Recusa de dentro = raise depois do BEGIN, fora de bloco except,
# ou chamada a função que confere (no mesmo arquivo ou importada de app.services/app.whatsapp). Limites: a
# análise é por função (uma recusa de dentro vale para todas as conferências de fora) e não segue chamada
# por objeto ou por parâmetro. `noqa: BR14` com o motivo na linha do `if` apontado, para as dispensas da
# §6.2 (registro que o sistema nunca apaga, unicidade por índice UNIQUE).
def _br14_texto_sql(no: ast.AST) -> str:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    if isinstance(no, ast.JoinedStr):
        return "".join(v.value for v in no.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
    return ""


def _br14_execute(no: ast.AST, prefixo: str) -> bool:
    return (
        isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr == "execute"
        and bool(no.args)
        and _br14_texto_sql(no.args[0]).lstrip().upper().startswith(prefixo)
    )


def _br14_nos(raiz: ast.AST, *, sem_except: bool = False):
    pilha = [(filho, False) for filho in ast.iter_child_nodes(raiz)]
    while pilha:
        no, em_except = pilha.pop()
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if not (sem_except and em_except):
            yield no
        pilha.extend((filho, em_except or isinstance(no, ast.ExceptHandler)) for filho in ast.iter_child_nodes(no))


def _br14_modulo(path: Path) -> str:
    partes = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(partes[:-1] if partes[-1] == "__init__" else partes)


def _br14_arquivos() -> list[Path]:
    pastas = (ROOT / "app" / "services", ROOT / "app" / "whatsapp")
    return sorted(p for d in pastas for p in d.glob("**/*.py") if "__pycache__" not in p.parts)


def _br14_carregar(arquivos: list[Path]) -> dict:
    modulos = {}
    for path in arquivos:
        try:
            arvore = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        repos, nomes, apelidos = set(), {}, {}
        for no in arvore.body:
            if not isinstance(no, ast.ImportFrom) or not no.module:
                continue
            for a in no.names:
                local = a.asname or a.name
                if no.module == "app.repositories":
                    repos.add(local)
                elif no.module.startswith(("app.services", "app.whatsapp")):
                    nomes[local] = (no.module, a.name)
                    apelidos[local] = f"{no.module}.{a.name}"
        funcoes = {f.name: f for f in arvore.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        modulos[_br14_modulo(path)] = {
            "path": path,
            "arvore": arvore,
            "repos": repos,
            "nomes": nomes,
            "apelidos": apelidos,
            "funcoes": funcoes,
        }
    return modulos


def _br14_alvo(chamada: ast.AST, modulo: str, modulos: dict):
    if not isinstance(chamada, ast.Call):
        return None
    info = modulos[modulo]
    if isinstance(chamada.func, ast.Name):
        nome = chamada.func.id
        if nome in info["funcoes"]:
            return (modulo, nome)
        if nome in info["nomes"]:
            return info["nomes"][nome]
    if isinstance(chamada.func, ast.Attribute) and isinstance(chamada.func.value, ast.Name):
        apelido = info["apelidos"].get(chamada.func.value.id)
        if apelido in modulos:
            return (apelido, chamada.func.attr)
    return None


def _br14_le(no: ast.AST, modulo: str, modulos: dict, leem: set) -> bool:
    if _br14_execute(no, "SELECT"):
        return True
    if (
        isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and isinstance(no.func.value, ast.Name)
        and no.func.value.id in modulos[modulo]["repos"]
    ):
        return True
    return _br14_alvo(no, modulo, modulos) in leem


def _br14_recusa(no: ast.AST, modulo: str, modulos: dict, conferem: set) -> bool:
    if isinstance(no, ast.Raise):
        return no.exc is not None
    return _br14_alvo(no, modulo, modulos) in conferem


def _br14_conferencias(funcao, ate: int, modulo: str, modulos: dict, leem: set, conferem: set) -> list:
    nos = [n for n in _br14_nos(funcao) if getattr(n, "lineno", ate) < ate]
    lidos = set()
    for no in nos:
        if isinstance(no, (ast.Assign, ast.AnnAssign)) and no.value is not None:
            if any(_br14_le(x, modulo, modulos, leem) for x in ast.walk(no.value)):
                alvos = no.targets if isinstance(no, ast.Assign) else [no.target]
                lidos |= {x.id for alvo in alvos for x in ast.walk(alvo) if isinstance(x, ast.Name)}
    achadas = []
    for no in nos:
        if isinstance(no, ast.If):
            usa_lido = any(
                (isinstance(x, ast.Name) and x.id in lidos) or _br14_le(x, modulo, modulos, leem)
                for x in ast.walk(no.test)
            )
            corpo_recusa = any(
                _br14_recusa(x, modulo, modulos, conferem)
                for parte in no.body
                for x in (parte, *_br14_nos(parte, sem_except=True))
            )
            if usa_lido and corpo_recusa:
                achadas.append(no)
        elif isinstance(no, ast.Expr) and _br14_alvo(no.value, modulo, modulos) in conferem:
            achadas.append(no)
    return achadas


def _br14_fechos(modulos: dict) -> tuple[set, set]:
    leem, conferem = set(), set()
    mudou = True
    while mudou:
        mudou = False
        for modulo, info in modulos.items():
            for nome, funcao in info["funcoes"].items():
                chave = (modulo, nome)
                if chave not in leem and any(_br14_le(n, modulo, modulos, leem) for n in _br14_nos(funcao)):
                    leem.add(chave)
                    mudou = True
                fim = (funcao.end_lineno or funcao.lineno) + 1
                if chave not in conferem and _br14_conferencias(funcao, fim, modulo, modulos, leem, conferem):
                    conferem.add(chave)
                    mudou = True
    return leem, conferem


def check_br14():
    modulos = _br14_carregar(_br14_arquivos())
    leem, conferem = _br14_fechos(modulos)
    for modulo, info in modulos.items():
        linhas = info["path"].read_text(encoding="utf-8").splitlines()
        for funcao in ast.walk(info["arvore"]):
            if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            begins = [n.lineno for n in _br14_nos(funcao) if _br14_execute(n, "BEGIN IMMEDIATE")]
            if not begins:
                continue
            inicio = min(begins)
            fora = _br14_conferencias(funcao, inicio, modulo, modulos, leem, conferem)
            if not fora:
                continue
            if any(
                getattr(n, "lineno", 0) > inicio and _br14_recusa(n, modulo, modulos, conferem)
                for n in _br14_nos(funcao, sem_except=True)
            ):
                continue
            primeira = min(fora, key=lambda n: n.lineno)
            if "noqa: BR14" in linhas[primeira.lineno - 1]:
                continue
            add("BR14", info["path"], primeira.lineno, f"{funcao.name}: {linhas[primeira.lineno - 1]}")


# ── BR15: coluna *_cifrad* de migration fora de CAMPOS_MASCARADOS ───────────
# Itens 13.8 e 17.9: toda coluna com nome terminado em _cifrado/_cifrada/_cifrados/_cifradas
# citada em app/migrations/*.sql tem de estar em CAMPOS_MASCARADOS (app/services/auditoria.py);
# senão o valor cifrado vai inteiro para a trilha de auditoria. O conjunto é lido pelo AST, sem
# importar app. Comentário SQL (-- até o fim da linha) não conta. Adicionar noqa: BR15 na linha
# da migration para exceções legítimas.

MIGRATIONS_DIR = ROOT / "app" / "migrations"
AUDITORIA_PY = SERVICES_DIR / "auditoria.py"
BR15_COLUNA_CIFRADA_RE = re.compile(r"\b\w+_cifrad[oa]s?\b", re.I)


def _br15_campos_mascarados() -> set[str]:
    for no in ast.parse(AUDITORIA_PY.read_text(encoding="utf-8")).body:
        if not isinstance(no, ast.Assign):
            continue
        if any(isinstance(t, ast.Name) and t.id == "CAMPOS_MASCARADOS" for t in no.targets):
            return {e.value.lower() for e in getattr(no.value, "elts", []) if isinstance(e, ast.Constant)}
    return set()


def check_br15():
    mascarados = _br15_campos_mascarados()
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        for i, line in enumerate(read_lines(path), 1):
            if "noqa: BR15" in line:
                continue
            codigo = line.split("--", 1)[0]
            for m in BR15_COLUNA_CIFRADA_RE.finditer(codigo):
                if m.group(0).lower() not in mascarados:
                    add("BR15", path, i, line)


# ── BR16: pasta de dados calculada no import do módulo ──────────────────────
# Item 17.46 (classe do item 17.35): em app/ (com subpastas), pasta_quion() e caminho_banco() são chamadas
# dentro de função, na hora do uso, nunca no import do módulo. A fixture autouse _quion_data_dir_isolado
# troca QUION_DATA_DIR depois que os módulos de app/ já foram importados; caminho calculado no import
# escapa do isolamento dos testes. Conta o que o import avalia: corpo do módulo e de classe, decoradores,
# bases de classe e valores padrão de parâmetro. Adicionar noqa: BR16 na linha para exceções legítimas.

APP_DIR = ROOT / "app"
BR16_FUNCOES = {"pasta_quion", "caminho_banco"}


def _br16_avaliado_no_import(nos):
    for no in nos:
        if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef):
            yield from no.decorator_list
            yield from no.args.defaults
            yield from (padrao for padrao in no.args.kw_defaults if padrao is not None)
        elif isinstance(no, ast.ClassDef):
            yield from no.decorator_list
            yield from no.bases
            yield from _br16_avaliado_no_import(no.body)
        else:
            yield no


def _br16_chamadas_no_import(codigo: str) -> list[int]:
    linhas = []
    for no in _br16_avaliado_no_import(ast.parse(codigo).body):
        for filho in ast.walk(no):
            if isinstance(filho, ast.Call):
                nome = getattr(filho.func, "id", None) or getattr(filho.func, "attr", None)
                if nome in BR16_FUNCOES:
                    linhas.append(filho.lineno)
    return linhas


def check_br16():
    for path in sorted(APP_DIR.rglob("*.py")):
        codigo = path.read_text(encoding="utf-8")
        linhas = codigo.splitlines()
        for lineno in _br16_chamadas_no_import(codigo):
            if "noqa: BR16" in linhas[lineno - 1]:
                continue
            add("BR16", path, lineno, linhas[lineno - 1])


# ── BR17: rota async def sem await ──────────────────────────────────────────
# Item 24.95 (docs/padroes_canonicos.md §6): com uvicorn --workers 1, uma rota async def roda no event loop e
# toda consulta síncrona dentro dela para a instância inteira. Rota que não usa await nasce def (o Starlette a
# roda no threadpool). Conta funções async def de app/ com decorador de rota (.get/.post/.put/.delete/.patch/
# .api_route) sem await, async for nem async with no corpo. Adicionar noqa: BR17 na linha do def para exceções
# legítimas.

BR17_VERBOS = {"get", "post", "put", "delete", "patch", "api_route"}


def _br17_rotas_sem_await(codigo: str) -> list[int]:
    linhas = []
    for no in ast.walk(ast.parse(codigo)):
        if not isinstance(no, ast.AsyncFunctionDef):
            continue
        rota = any(
            isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in BR17_VERBOS
            for d in no.decorator_list
        )
        espera = any(isinstance(filho, ast.Await | ast.AsyncFor | ast.AsyncWith) for filho in ast.walk(no))
        if rota and not espera:
            linhas.append(no.lineno)
    return sorted(linhas)


def check_br17():
    for path in sorted(APP_DIR.rglob("*.py")):
        codigo = path.read_text(encoding="utf-8")
        linhas = codigo.splitlines()
        for lineno in _br17_rotas_sem_await(codigo):
            if "noqa: BR17" in linhas[lineno - 1]:
                continue
            add("BR17", path, lineno, linhas[lineno - 1])


# ── BR18: migration da última tag mudada fora de linha de comentário ────────
# Item 24.37 (docs/padroes_canonicos.md §14): run_migrations (app/database.py) guarda só o nome, sem checksum; a
# migration presente na última tag vX.Y.Z alcançável pelo HEAD já foi instalada e só muda em linha inteira de
# comentário (--), com decisão registrada. Compara a árvore de trabalho com a tag: migration apagada ou com linha
# de SQL diferente reprova; comentário no fim de linha de SQL conta como SQL. Sem tag local (clone raso), só avisa.

BR18_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+$")


def _br18_git(*args: str) -> str | None:
    try:
        proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return proc.stdout


def _br18_ultima_tag() -> str | None:
    for tag in (_br18_git("tag", "--merged", "HEAD", "--sort=-v:refname", "--list", "v*") or "").splitlines():
        if BR18_TAG_RE.match(tag.strip()):
            return tag.strip()
    return None


def _br18_sql(texto: str) -> list[str]:
    return [linha.rstrip() for linha in texto.splitlines() if linha.strip() and not linha.lstrip().startswith("--")]


def check_br18():
    tag = _br18_ultima_tag()
    if tag is None:
        add_warning("BR18", MIGRATIONS_DIR, 0, "sem tag vX.Y.Z local: migrations não conferidas contra a última versão")
        return
    pasta = MIGRATIONS_DIR.relative_to(ROOT).as_posix()
    for linha in (_br18_git("diff", "--name-status", "--no-renames", tag, "--", pasta) or "").splitlines():
        status, _, caminho = linha.partition("\t")
        if not caminho.endswith(".sql") or status == "A":
            continue
        atual = ROOT / caminho
        if status == "D" or not atual.is_file():
            add("BR18", atual, 0, f"migration da {tag} apagada")
            continue
        antes = _br18_git("show", f"{tag}:{caminho}")
        if antes is None or _br18_sql(antes) != _br18_sql(atual.read_text(encoding="utf-8")):
            add("BR18", atual, 0, f"migration da {tag} mudou fora de linha de comentário")


def main():
    summary_only = "--summary" in sys.argv

    check_br1()
    check_br2()
    check_br3()
    check_br4()
    check_br5()
    check_br6()
    check_br8()
    check_br9()
    check_br10()
    check_br11()
    check_br12()
    check_br13()
    check_br14()
    check_br15()
    check_br16()
    check_br17()
    check_br18()

    RULES = {
        "BR1": "BR1 -- LIKE em coluna de texto sem normalize() (§5.1 CRUD spec)",
        "BR2": "BR2 -- Padrão LIKE '%' || ? || '%' não canônico (usar normalize(col) LIKE normalize(?) com f'%{q}%')",
        "BR3": 'BR3 -- query param int|None direto em filtro (usar str="" + query_int_opcional)',
        "BR4": "BR4 -- upload de usuário gravado sob app/static/ (usar pasta_quion(), nunca static/uploads)",
        "BR5": "BR5 -- mutação de negócio (conn.commit()) sem auditoria.registrar() no mesmo bloco",
        "BR8": "BR8 -- except sqlite3.IntegrityError com corpo `pass` (traduzir para ValueError amigável)",
        "BR10": "BR10 -- função de negócio (>=4 linhas) duplicada entre 2+ arquivos de app/services/",
        "BR11": "BR11 -- query SQL (>=40 chars) idêntica em .execute() de 2+ arquivos de app/repositories/",
        "BR12": "BR12 -- ORDER BY de listagem paginada (LIMIT ? OFFSET ?) sem 2ª coluna de desempate estável",
        "BR13": "BR13 -- erro em texto puro ou JSON cru: HTMLResponse/PlainTextResponse com texto literal ou str(e), "
        'ou JSONResponse({"erro": ...}) (usar raise ErroTela)',
        "BR14": "BR14 -- conferência que lê o banco e recusa só antes do BEGIN IMMEDIATE (repetir dentro, §6.2)",
        "BR15": "BR15 -- coluna *_cifrad* de app/migrations fora de CAMPOS_MASCARADOS (app/services/auditoria.py)",
        "BR16": "BR16 -- pasta_quion()/caminho_banco() chamada no import de módulo de app/ (calcular na hora do uso)",
        "BR17": "BR17 -- rota async def sem await em app/ (nasce def; docs/padroes_canonicos.md §6)",
        "BR18": "BR18 -- migration da última tag vX.Y.Z mudada fora de linha de comentário (padroes_canonicos §14)",
    }

    # Avisos não-bloqueantes -- impressos à parte, fora da soma que decide o exit code.
    WARN_RULES = {
        "BR6": "BR6 -- router captura ValueError de service sem status HTTP de erro (status_code=/raise HTTPException)",
        "BR9": "BR9 -- filtro data_inicio/data_fim sem validar formato (fromisoformat/sanitizar_periodo)",
        "BR18": "BR18 -- sem tag vX.Y.Z local: migrations não conferidas contra a última versão",
    }

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade Backend/Repositórios")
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
