#!/usr/bin/env python3
"""
check_tests_conformance.py — QiON Testes Conformance Checker
Detects T1 (banco real data/qion.db, biblioteca de rede ou cliente httpx sem transport= em teste).
Detects T2 (conexão própria com banco em arquivo ou migrations aplicadas fora das fixtures de tests/conftest.py).
Detects T3 (bcrypt.gensalt com custo de produção em teste).
Detects T4 (pytest.ini sem timeout = 30, timeout local sem justificativa ou marcador integration fora de
tests/integration/).
Detects T5 (dormência real em teste: time.sleep ou asyncio.sleep com espera).
Reference: CLAUDE.md, seção "Padrões Canônicos de Testes" (T6 e T7 são de processo e ficam fora).
Returns exit code 1 if any violations are found.

Usage: python scripts/check_tests_conformance.py [--summary]
"""

import ast
import configparser
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent

violations: dict[str, list[tuple]] = defaultdict(list)

RULES = {
    "T1": "T1 — teste usa o banco real (data/qion.db) ou rede de verdade (biblioteca de rede, httpx sem transport=)",
    "T2": "T2 — conexão própria com banco em arquivo ou migrations fora das fixtures de tests/conftest.py",
    "T3": "T3 — bcrypt.gensalt com custo de produção em teste (usar rounds=4 ou o hash do conftest.py)",
    "T4": "T4 — timeout global de 30 s ausente, timeout local sem justificativa ou integration fora do lugar",
    "T5": "T5 — dormência real em teste (time.sleep ou asyncio.sleep com espera)",
}


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def _ler(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def _arquivos_de_teste() -> list[Path]:
    pasta = ROOT / "tests"
    if not pasta.is_dir():
        return []
    return sorted(p for p in pasta.rglob("*.py") if "__pycache__" not in p.parts)


# Gerador de propósito: guardar todas as árvores deixa a coleta de lixo lenta; main() passa uma vez só.
def _arvores():
    for path in _arquivos_de_teste():
        conteudo = _ler(path)
        try:
            arvore = ast.parse(conteudo)
        except SyntaxError:
            continue
        yield path, arvore, conteudo.splitlines()


def _nome(no: ast.AST) -> str:
    if isinstance(no, ast.Name):
        return no.id
    if isinstance(no, ast.Attribute):
        base = _nome(no.value)
        return f"{base}.{no.attr}" if base else ""
    return ""


def _termina_em(nome: str, alvo: str) -> bool:
    return nome == alvo or nome.endswith("." + alvo)


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


# ── T1: isolamento — nada do banco real, nada de rede de verdade ─────────────
# "$DATA_DIR/qion.db" (texto de script de backup) e tmp_path / "qion.db" não casam.

T1_BANCO_REAL_RE = re.compile(r"(?:^|[/\\])data[/\\]+qion\.db\b")
T1_MODULOS_DE_REDE = {"requests", "urllib.request", "urllib3", "http.client", "socket", "aiohttp"}
T1_CHAMADAS_HTTPX = {
    "httpx.get",
    "httpx.post",
    "httpx.put",
    "httpx.patch",
    "httpx.delete",
    "httpx.head",
    "httpx.options",
    "httpx.request",
    "httpx.stream",
}
T1_CLIENTES_HTTPX = {"httpx.Client", "httpx.AsyncClient"}
# Itens 19.131 e 19.135: o conftest bloqueia a rede da suíte trocando funções de socket, e a guarda testa o
# bloqueio; nesses dois arquivos só o módulo socket fica liberado.
T1_REDE_PERMITIDOS = {"tests/conftest.py", "tests/test_isolamento_rede_e_env.py"}


def _t1(path: Path, arvore: ast.AST, linhas: list[str]):
    modulos_de_rede = T1_MODULOS_DE_REDE - {"socket"} if _rel(path) in T1_REDE_PERMITIDOS else T1_MODULOS_DE_REDE
    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str) and T1_BANCO_REAL_RE.search(no.value):
            add("T1", path, no.lineno, linhas[no.lineno - 1])
        elif isinstance(no, ast.Import):
            if any(a.name in modulos_de_rede for a in no.names):
                add("T1", path, no.lineno, linhas[no.lineno - 1])
        elif isinstance(no, ast.ImportFrom) and no.module:
            nomes = {no.module} | {f"{no.module}.{a.name}" for a in no.names}
            if nomes & modulos_de_rede:
                add("T1", path, no.lineno, linhas[no.lineno - 1])
        elif isinstance(no, ast.Call):
            nome = _nome(no.func)
            sem_transport = not any(k.arg == "transport" for k in no.keywords)
            if nome in T1_CHAMADAS_HTTPX or (nome in T1_CLIENTES_HTTPX and sem_transport):
                add("T1", path, no.lineno, linhas[no.lineno - 1])


def check_t1():
    for path, arvore, linhas in _arvores():
        _t1(path, arvore, linhas)


# ── T2: banco só pelas fixtures canônicas ────────────────────────────────────
# Fora da lista abaixo, sqlite3.connect só com ":memory:" e nenhuma aplicação de migrations.

T2_PERMITIDOS = {
    "tests/conftest.py",
    "tests/test_database.py",
    "tests/routers/test_implantacao.py",
    "tests/services/implantacao/conftest.py",
    "tests/services/implantacao/test_orquestrador.py",
    "tests/scripts/test_criar_profissionais_implantacao.py",
    "tests/whatsapp/test_dispatcher.py",
}
T2_MIGRATION_RE = re.compile(r"^tests/test_migration_\d+\.py$")
T2_APLICADORES = ("run_migrations", "_run_migrations_in_memory")


def _t2_permitido(path: Path) -> bool:
    rel = _rel(path)
    return rel in T2_PERMITIDOS or bool(T2_MIGRATION_RE.match(rel))


def _so_memoria(no: ast.Call) -> bool:
    return bool(no.args) and isinstance(no.args[0], ast.Constant) and no.args[0].value == ":memory:"


def _t2(path: Path, arvore: ast.AST, linhas: list[str]):
    if _t2_permitido(path):
        return
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        nome = _nome(no.func)
        if (nome == "sqlite3.connect" and not _so_memoria(no)) or any(_termina_em(nome, a) for a in T2_APLICADORES):
            add("T2", path, no.lineno, linhas[no.lineno - 1])


def check_t2():
    for path, arvore, linhas in _arvores():
        _t2(path, arvore, linhas)


# ── T3: bcrypt barato ────────────────────────────────────────────────────────

T3_ROUNDS_MAXIMO = 4


def _rounds(no: ast.Call) -> ast.AST | None:
    for k in no.keywords:
        if k.arg == "rounds":
            return k.value
    return no.args[0] if no.args else None


def _t3(path: Path, arvore: ast.AST, linhas: list[str]):
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and _nome(no.func) == "bcrypt.gensalt":
            valor = _rounds(no)
            barato = isinstance(valor, ast.Constant) and isinstance(valor.value, int)
            if not barato or valor.value > T3_ROUNDS_MAXIMO:
                add("T3", path, no.lineno, linhas[no.lineno - 1])


def check_t3():
    for path, arvore, linhas in _arvores():
        _t3(path, arvore, linhas)


# ── T4: timeout de 30 s, timeout local justificado, integration no lugar ─────
# Justificativa = comentário na mesma linha do marcador ou na linha de cima.

T4_TIMEOUT_GLOBAL = "30"


def _t4_pytest_ini():
    ini = ROOT / "pytest.ini"
    config = configparser.ConfigParser()
    try:
        config.read_string(_ler(ini))
    except configparser.Error:
        add("T4", ini, 1, "pytest.ini ilegível")
        return
    valor = config.get("pytest", "timeout", fallback=None)
    if valor is None or valor.strip() != T4_TIMEOUT_GLOBAL:
        add("T4", ini, 1, f"timeout global deveria ser {T4_TIMEOUT_GLOBAL}, e é {valor!r}")


def _justificado(linhas: list[str], lineno: int) -> bool:
    if "#" in linhas[lineno - 1]:
        return True
    return lineno >= 2 and linhas[lineno - 2].strip().startswith("#")


def _t4(path: Path, arvore: ast.AST, linhas: list[str]):
    rel = _rel(path)
    integracao_permitida = rel.startswith("tests/integration/") or rel == "tests/conftest.py"
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and _nome(no.func) == "pytest.mark.timeout":
            if not _justificado(linhas, no.lineno):
                add("T4", path, no.lineno, linhas[no.lineno - 1])
        elif isinstance(no, ast.Attribute) and _nome(no) == "pytest.mark.integration":
            if not integracao_permitida:
                add("T4", path, no.lineno, linhas[no.lineno - 1])


def check_t4():
    _t4_pytest_ini()
    for path, arvore, linhas in _arvores():
        _t4(path, arvore, linhas)


# ── T5: sem dormência real ───────────────────────────────────────────────────
# asyncio.sleep(0) só devolve a vez ao laço de eventos e é permitido.
# Espera com tempo máximo (evento.wait(timeout=...)) volta assim que o evento chega e fica fora da T5.


def _espera_zero(no: ast.Call) -> bool:
    return len(no.args) == 1 and isinstance(no.args[0], ast.Constant) and no.args[0].value == 0


def _t5(path: Path, arvore: ast.AST, linhas: list[str]):
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module == "time" and any(a.name == "sleep" for a in no.names):
            add("T5", path, no.lineno, linhas[no.lineno - 1])
        elif isinstance(no, ast.Call):
            nome = _nome(no.func)
            if _termina_em(nome, "time.sleep") or (_termina_em(nome, "asyncio.sleep") and not _espera_zero(no)):
                add("T5", path, no.lineno, linhas[no.lineno - 1])


def check_t5():
    for path, arvore, linhas in _arvores():
        _t5(path, arvore, linhas)


def main():
    summary_only = "--summary" in sys.argv

    _t4_pytest_ini()
    for path, arvore, linhas in _arvores():
        for regra in (_t1, _t2, _t3, _t4, _t5):
            regra(path, arvore, linhas)

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade Testes")
    print("=" * 72)
    for key, label in RULES.items():
        items = sorted(violations.get(key, []))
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
