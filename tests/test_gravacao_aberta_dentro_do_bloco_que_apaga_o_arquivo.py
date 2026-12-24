import ast
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent
_APAGA = {"unlink", "remove", "rmtree"}


# Item 19.154: f-string sem campo é texto fixo.
def _texto_fixo(no: ast.expr | None) -> str | None:
    if isinstance(no, ast.JoinedStr) and all(isinstance(parte, ast.Constant) for parte in no.values):
        return "".join(parte.value for parte in no.values)
    return no.value if isinstance(no, ast.Constant) and isinstance(no.value, str) else None


# Item 19.148: todas as atribuições do nome no arquivo, sem olhar o escopo (a guarda prefere acusar a mais).
def _textos_fixos(arvore: ast.AST) -> dict[str, set[str]]:
    textos: dict[str, set[str]] = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Assign | ast.AnnAssign) and (texto := _texto_fixo(no.value)) is not None:
            for alvo in no.targets if isinstance(no, ast.Assign) else [no.target]:
                if isinstance(alvo, ast.Name):
                    textos.setdefault(alvo.id, set()).add(texto)
    return textos


# Item 19.148: a abertura também conta quando o resultado vai para um nome (cur = conn.execute(...)). O sqlite3 não
# aceita o SQL por nome (execute(sql=...) dá TypeError), e a abertura dentro de executescript fica fora do alcance.
def _abre_a_gravacao(no: ast.stmt, textos: dict[str, set[str]]) -> bool:
    chamada = no.value if isinstance(no, ast.Expr | ast.Assign | ast.AnnAssign) else None
    if isinstance(chamada, ast.Await):
        chamada = chamada.value
    if not (isinstance(chamada, ast.Call) and isinstance(chamada.func, ast.Attribute) and chamada.args):
        return False
    if chamada.func.attr != "execute":
        return False
    argumento = chamada.args[0]
    candidatos = textos.get(argumento.id, set()) if isinstance(argumento, ast.Name) else {_texto_fixo(argumento) or ""}
    return any(texto.strip().rstrip(";").strip().upper() == "BEGIN IMMEDIATE" for texto in candidatos)


# Item 19.128: limpeza por unlink, os.remove, shutil.rmtree ou função auxiliar _remover_* / _apagar_*. Fora do
# alcance: o arquivo gravado por quem chama a função (a limpeza fica em outra função).
def _apaga_arquivo(no: ast.AST) -> bool:
    for n in ast.walk(no):
        if not isinstance(n, ast.Call):
            continue
        nome = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if nome in _APAGA or nome.startswith(("_remover", "_apagar")):
            return True
    return False


# Item 19.128: fontes = pares (caminho relativo, texto); sem fontes, lê os arquivos de app/.
def _gravacoes_abertas_fora_do_bloco(fontes=None):
    if fontes is None:
        fontes = (
            (arquivo.relative_to(_RAIZ).as_posix(), arquivo.read_text(encoding="utf-8"))
            for arquivo in sorted((_RAIZ / "app").rglob("*.py"))
        )
    for arquivo, texto in fontes:
        arvore = ast.parse(texto)
        textos = _textos_fixos(arvore)
        for no in ast.walk(arvore):
            for campo in ("body", "orelse", "finalbody"):
                corpo = getattr(no, campo, None)
                if not isinstance(corpo, list):
                    continue
                abertas = []
                for atual in corpo:
                    if _abre_a_gravacao(atual, textos):
                        abertas.append(atual.lineno)
                    elif abertas and isinstance(atual, ast.Try):
                        if any(_apaga_arquivo(parte) for parte in [*atual.handlers, *atual.finalbody]):
                            yield from (f"{arquivo}:{linha}" for linha in abertas)
                        abertas = []


def test_gravacao_aberta_dentro_do_bloco_que_apaga_o_arquivo():
    # Item 19.118: aberta antes do try, a gravação que falha com o banco ocupado deixa no disco o arquivo já gravado.
    assert list(_gravacoes_abertas_fora_do_bloco()) == []


# Item 19.128: SQL numa variável ou com ";", instrução no meio, limpeza no finally ou por função auxiliar.
def test_guarda_ve_outras_formas_de_abrir_e_de_apagar():
    fonte = (
        "import os, shutil\n"
        "ABRIR = 'BEGIN IMMEDIATE'\n"
        "def a(conn, caminho):\n"
        "    conn.execute('begin immediate;')\n"
        "    registrar(conn)\n"
        "    try:\n"
        "        gravar(conn)\n"
        "    finally:\n"
        "        os.remove(caminho)\n"
        "def b(conn, pasta):\n"
        "    conn.execute(ABRIR)\n"
        "    try:\n"
        "        gravar(conn)\n"
        "    except Exception:\n"
        "        shutil.rmtree(pasta)\n"
        "def c(conn, nome):\n"
        "    conn.execute('BEGIN IMMEDIATE')\n"
        "    try:\n"
        "        gravar(conn)\n"
        "    except Exception:\n"
        "        _remover_arquivo_logomarca(nome)\n"
        "def certo(conn, caminho):\n"
        "    try:\n"
        "        conn.execute('BEGIN IMMEDIATE')\n"
        "        gravar(conn)\n"
        "    except Exception:\n"
        "        caminho.unlink()\n"
    )

    assert list(_gravacoes_abertas_fora_do_bloco(fontes=[("app/x.py", fonte)])) == [
        "app/x.py:4",
        "app/x.py:11",
        "app/x.py:17",
    ]


# Item 19.148: abertura com o resultado num nome e nome com mais de um texto no arquivo.
def test_guarda_ve_abertura_atribuida_e_todos_os_textos_do_nome():
    fonte = (
        "ABRIR = 'BEGIN IMMEDIATE'\n"
        "def a(conn, caminho):\n"
        "    cur = conn.execute('BEGIN IMMEDIATE')\n"
        "    try:\n"
        "        gravar(cur)\n"
        "    except Exception:\n"
        "        caminho.unlink()\n"
        "def b(conn, caminho):\n"
        "    conn.execute(ABRIR)\n"
        "    try:\n"
        "        gravar(conn)\n"
        "    finally:\n"
        "        caminho.unlink()\n"
        "def c(conn):\n"
        "    ABRIR = 'SELECT 1'\n"
        "    conn.execute(ABRIR)\n"
    )

    assert list(_gravacoes_abertas_fora_do_bloco(fontes=[("app/x.py", fonte)])) == ["app/x.py:3", "app/x.py:9"]


# Item 19.154: abertura com await, f-string sem campo e SQL num nome anotado.
def test_guarda_ve_abertura_com_await_f_string_e_nome_anotado():
    limpeza = "    try:\n        gravar(conn)\n    finally:\n        caminho.unlink()\n"
    fonte = (
        "ABRIR: str = 'BEGIN IMMEDIATE'\n"
        "async def a(conn, caminho):\n"
        "    await conn.execute('BEGIN IMMEDIATE')\n" + limpeza + "def b(conn, caminho):\n"
        "    conn.execute(f'BEGIN IMMEDIATE')\n" + limpeza + "def c(conn, caminho):\n"
        "    conn.execute(ABRIR)\n" + limpeza + "def d(conn, caminho, modo):\n"
        "    conn.execute(f'BEGIN {modo}')\n" + limpeza
    )

    achados = _gravacoes_abertas_fora_do_bloco(fontes=[("app/x.py", fonte)])

    assert list(achados) == ["app/x.py:3", "app/x.py:9", "app/x.py:15"]
