import ast
import re
import subprocess
from pathlib import Path

import pytest

_RAIZ = Path(__file__).resolve().parents[1]
_CAMINHOS = {"Path", "PurePath", "PurePosixPath", "PureWindowsPath"}
_SUBPROCESSO = {"run", "Popen", "call", "check_call", "check_output"}
# Item 19.148: funções chamadas pelo nome do módulo (glob.glob, os.listdir, shutil.copy); Path.glob parte do próprio
# caminho e fica fora.
_DO_MODULO = {
    "glob": {"glob", "iglob"},
    "os": {"listdir", "scandir", "walk"},
    "shutil": {"copy", "copy2", "copyfile", "copytree", "move", "rmtree"},
}
_ARGUMENTOS_DE_CAMINHO = {"pathname", "path", "top", "src", "dst"}
_PASTA_ATUAL = {"", ".", "./"}


def _nomes_do_repositorio(raiz=_RAIZ):
    # Item 19.148: fora de um repositório Git, o CalledProcessError não dizia por que o teste parou.
    resultado = subprocess.run(["git", "ls-files", "-z"], cwd=raiz, capture_output=True, check=False)
    if resultado.returncode != 0:
        erro = resultado.stderr.decode("utf-8", "replace").strip()
        pytest.fail(f"a guarda lê o que o Git rastreia e o git ls-files falhou em {raiz}: {erro}")
    return {caminho.split("/")[0] for caminho in resultado.stdout.decode("utf-8").split("\0") if caminho}


# Item 19.148: todas as atribuições do nome no arquivo, sem olhar o escopo (a guarda prefere acusar a mais).
def _valores_fixos(arvore: ast.AST) -> dict[str, list[ast.expr]]:
    valores: dict[str, list[ast.expr]] = {}
    for no in ast.walk(arvore):
        # Item 19.154: o nome anotado (BASE: str = "app/x") também conta.
        if isinstance(no, ast.Assign | ast.AnnAssign) and isinstance(no.value, ast.Constant | ast.List | ast.Tuple):
            for alvo in no.targets if isinstance(no, ast.Assign) else [no.target]:
                if isinstance(alvo, ast.Name):
                    valores.setdefault(alvo.id, []).append(no.value)
    return valores


def _inicios(no: ast.expr, valores: dict[str, list[ast.expr]]) -> list[str]:
    if isinstance(no, ast.Constant):
        return [no.value] if isinstance(no.value, str) else []
    if isinstance(no, ast.Name):
        fixos = [valor for valor in valores.get(no.id, []) if isinstance(valor, ast.Constant)]
        return [inicio for valor in fixos for inicio in _inicios(valor, valores)]
    if isinstance(no, ast.JoinedStr) and no.values and isinstance(no.values[0], ast.Constant):
        return [no.values[0].value]
    return []


def _primeira_pasta(texto: str) -> str:
    texto = texto.replace("\\", "/")
    while texto.startswith("./"):
        texto = texto[2:]
    return texto.split("/")[0]


def _nome(funcao: ast.expr) -> str | None:
    return funcao.id if isinstance(funcao, ast.Name) else getattr(funcao, "attr", None)


def _e_pasta_atual(no: ast.expr) -> bool:
    if not isinstance(no, ast.Call):
        return False
    if _nome(no.func) in {"cwd", "getcwd"}:
        return True
    return _nome(no.func) in _CAMINHOS and all(
        isinstance(argumento, ast.Constant) and argumento.value in _PASTA_ATUAL for argumento in no.args
    )


# Item 19.154: em join(".", "app"), Path("", "app") e Path(os.getcwd(), "app"), a 1ª pasta é o argumento seguinte.
def _depois_da_pasta_atual(argumentos: list[ast.expr]) -> list[ast.expr]:
    for posicao, argumento in enumerate(argumentos):
        texto_atual = isinstance(argumento, ast.Constant) and argumento.value in _PASTA_ATUAL
        if not (texto_atual or _e_pasta_atual(argumento)):
            return argumentos[posicao : posicao + 1]
    return []


def _do_modulo(funcao: ast.expr) -> bool:
    if isinstance(funcao, ast.Name):
        return funcao.id in _DO_MODULO["glob"]
    return (
        isinstance(funcao, ast.Attribute)
        and isinstance(funcao.value, ast.Name)
        and funcao.attr in _DO_MODULO.get(funcao.value.id, set())
    )


def _inicios_do_comando(comando: ast.expr, valores: dict[str, list[ast.expr]]) -> list[str]:
    candidatos = valores.get(comando.id, []) if isinstance(comando, ast.Name) else [comando]
    inicios = []
    for candidato in candidatos:
        if isinstance(candidato, ast.List | ast.Tuple):
            inicios += [inicio for elemento in candidato.elts for inicio in _inicios(elemento, valores)]
        else:
            inicios += [parte.strip("\"'") for inicio in _inicios(candidato, valores) for parte in inicio.split()]
    return inicios


def _inicios_de_caminho(no: ast.Call, valores: dict[str, list[ast.expr]]) -> list[str]:
    funcao = _nome(no.func)
    if funcao in _CAMINHOS | {"join"}:
        argumentos = _depois_da_pasta_atual(no.args)
    elif funcao == "open":
        argumentos = no.args[:1] or [k.value for k in no.keywords if k.arg == "file"]
    elif funcao == "joinpath" and isinstance(no.func, ast.Attribute) and _e_pasta_atual(no.func.value):
        argumentos = _depois_da_pasta_atual(no.args)
    elif _do_modulo(no.func):
        argumentos = [*no.args[:2], *(k.value for k in no.keywords if k.arg in _ARGUMENTOS_DE_CAMINHO)]
    elif funcao in _SUBPROCESSO and not any(k.arg == "cwd" for k in no.keywords):
        comandos = no.args[:1] or [k.value for k in no.keywords if k.arg == "args"]
        return [inicio for comando in comandos for inicio in _inicios_do_comando(comando, valores)]
    else:
        return []
    return [inicio for argumento in argumentos for inicio in _inicios(argumento, valores)]


# Item 19.138: caminho relativo depende da pasta de onde o pytest é chamado; de outra pasta, a busca em
# Path("app/templates") não acha nada e o teste passa sem conferir, ou a leitura cai em FileNotFoundError.
# Item 19.140: fontes = pares (caminho relativo, texto); sem fontes, lê os arquivos de tests/.
def _caminhos_relativos_a_pasta_atual(fontes=None, do_repositorio=None):
    if do_repositorio is None:
        do_repositorio = _nomes_do_repositorio()
    if fontes is None:
        fontes = (
            (arquivo.relative_to(_RAIZ).as_posix(), arquivo.read_text(encoding="utf-8"))
            for arquivo in sorted((_RAIZ / "tests").rglob("*.py"))
        )
    for arquivo, texto in fontes:
        arvore = ast.parse(texto)
        valores = _valores_fixos(arvore)
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call):
                inicios = _inicios_de_caminho(no, valores)
            elif isinstance(no, ast.BinOp) and isinstance(no.op, ast.Div) and _e_pasta_atual(no.left):
                inicios = _inicios(no.right, valores)
            else:
                continue
            if any(_primeira_pasta(inicio) in do_repositorio for inicio in inicios):
                yield f"{arquivo}:{no.lineno}"


def test_testes_leem_o_repositorio_a_partir_do_proprio_arquivo():
    assert list(_caminhos_relativos_a_pasta_atual()) == []


# Item 19.140: outras formas de escrever o mesmo caminho relativo.
def test_guarda_ve_outras_formas_de_caminho_relativo():
    fonte = (
        "import os, subprocess\n"
        "from pathlib import Path\n"
        "BASE = 'app/templates'\n"
        "Path('./app/x.html')\n"
        "os.path.join('app', 'x.html')\n"
        "open(file='docs/a.md')\n"
        "Path(f'app/{nome}')\n"
        "Path(BASE)\n"
        "Path('app\\\\x.html')\n"
        "subprocess.run(['python', 'scripts/x.py'])\n"
        "subprocess.run(['python', 'scripts/x.py'], cwd=raiz)\n"
        "Path(__file__).parent / 'app'\n"
        "Path('data/x.db')\n"
    )

    achados = _caminhos_relativos_a_pasta_atual(
        fontes=[("tests/x.py", fonte)], do_repositorio={"app", "docs", "scripts"}
    )

    assert list(achados) == [f"tests/x.py:{linha}" for linha in range(4, 11)]


# Item 19.140: o que é do repositório vem do que o Git rastreia, não das pastas que existem na máquina.
def test_lista_do_repositorio_vem_do_git(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "x.py").write_text("", encoding="utf-8")
    (tmp_path / "data").mkdir()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "app/x.py"], cwd=tmp_path, check=True)

    assert _nomes_do_repositorio(tmp_path) == {"app"}


# Item 19.148: funções de módulo que recebem caminhos, a pasta atual com / ou joinpath e o comando de subprocess em
# texto ou num nome.
def test_guarda_ve_funcoes_de_modulo_pasta_atual_e_comando_em_texto():
    fonte = (
        "import glob, os, shutil, subprocess\n"
        "from glob import glob as achar\n"
        "from pathlib import Path\n"
        "COMANDO = ['python', 'scripts/x.py']\n"
        "glob.glob('app/*.py')\n"
        "os.listdir('docs')\n"
        "os.walk(top='app')\n"
        "shutil.copy(origem, 'docs/x.md')\n"
        "Path.cwd() / 'app'\n"
        "Path().joinpath('app')\n"
        "os.path.join(os.getcwd(), 'app')\n"
        "subprocess.run('python scripts/x.py', shell=True)\n"
        "subprocess.run(COMANDO)\n"
        "Path(__file__).parent.glob('app/*.py')\n"
        "shutil.copy(_RAIZ / 'app', destino)\n"
        "subprocess.run(COMANDO, cwd=raiz)\n"
        "achar('app/*.py')\n"
    )

    achados = _caminhos_relativos_a_pasta_atual(
        fontes=[("tests/x.py", fonte)], do_repositorio={"app", "docs", "scripts"}
    )

    assert list(achados) == [f"tests/x.py:{linha}" for linha in range(5, 14)]


# Item 19.148: um nome com mais de um texto no arquivo vale por todos eles.
def test_guarda_ve_todos_os_textos_do_mesmo_nome():
    fonte = (
        "from pathlib import Path\n"
        "def a():\n"
        "    BASE = 'app/templates'\n"
        "    return Path(BASE)\n"
        "def b():\n"
        "    BASE = 'sem_pasta'\n"
        "    return Path(BASE)\n"
    )

    achados = _caminhos_relativos_a_pasta_atual(fontes=[("tests/x.py", fonte)], do_repositorio={"app"})

    assert list(achados) == ["tests/x.py:4", "tests/x.py:7"]


# Item 19.148: fora de um repositório Git, o teste falha dizendo que precisa do git ls-files.
def test_lista_do_repositorio_fora_do_git_diz_a_causa(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    with pytest.raises(pytest.fail.Exception, match="git ls-files falhou"):
        _nomes_do_repositorio(tmp_path)


# Item 19.154: pasta atual como 1º argumento do join, do Path ou do joinpath, comando por args= e nome anotado.
def test_guarda_ve_pasta_atual_no_primeiro_argumento_args_e_nome_anotado():
    fonte = (
        "import os, subprocess\n"
        "from pathlib import Path\n"
        "BASE: str = 'app/x'\n"
        "os.path.join('.', 'app/x.py')\n"
        "os.path.join('', 'app')\n"
        "Path('.', 'app')\n"
        "Path(os.getcwd(), 'app')\n"
        "Path.cwd().joinpath('', 'app')\n"
        "subprocess.run(args=['python', 'scripts/x.py'])\n"
        "Path(BASE)\n"
        "Path('x', 'app')\n"
        "os.path.join(raiz, 'app')\n"
        "subprocess.run(args=['python', 'scripts/x.py'], cwd=raiz)\n"
    )

    achados = _caminhos_relativos_a_pasta_atual(fontes=[("tests/x.py", fonte)], do_repositorio={"app", "scripts"})

    assert list(achados) == [f"tests/x.py:{linha}" for linha in range(4, 11)]


# Item 6.12: atalho com pasta fixa só funciona na máquina de quem o escreveu; %~dp0 é a pasta do próprio arquivo.
def test_atalho_do_windows_parte_da_propria_pasta():
    atalhos = sorted(_RAIZ.glob("*.bat"))
    assert atalhos
    for atalho in atalhos:
        texto = atalho.read_text(encoding="utf-8")
        assert 'cd /d "%~dp0"' in texto.splitlines(), atalho.name
        assert re.findall(r"\b[A-Za-z]:\\", texto) == [], atalho.name
