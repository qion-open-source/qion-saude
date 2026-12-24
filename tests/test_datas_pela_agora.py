import ast
from pathlib import Path

_APP = Path(__file__).resolve().parent.parent / "app"
_UTILS = _APP / "utils.py"


def _linhas_de_agora() -> range:
    arvore = ast.parse(_UTILS.read_text(encoding="utf-8"))
    definicao = next(no for no in arvore.body if isinstance(no, ast.FunctionDef) and no.name == "agora")
    return range(definicao.lineno, definicao.end_lineno + 1)


def _hora_do_sistema_fora_de_agora() -> list[str]:
    dentro_de_agora = _linhas_de_agora()
    achados = []
    for caminho in sorted(_APP.rglob("*.py")):
        for no in ast.walk(ast.parse(caminho.read_text(encoding="utf-8"))):
            if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
                continue
            sem_fuso = no.func.attr == "now" and not no.args and not no.keywords
            if no.func.attr not in ("today", "utcnow") and not sem_fuso:
                continue
            if caminho == _UTILS and no.lineno in dentro_de_agora:
                continue
            achados.append(f"{caminho.relative_to(_APP).as_posix()}:{no.lineno}")
    return achados


# Item 19.80: hora local de negócio só por app.utils.agora(); com fuso explícito (UTC, TZ_BRASIL) continua livre.
def test_hora_do_sistema_so_por_agora():
    assert _hora_do_sistema_fora_de_agora() == []
