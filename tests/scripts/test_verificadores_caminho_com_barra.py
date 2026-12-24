import ast
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
_FIM_ACEITO = {"as_posix", "parts"}
# PurePosixPath fica fora: no Windows, ela não troca a \ do relpath.
_CAMINHOS = {"Path", "PurePath", "PureWindowsPath"}


def _nome(funcao: ast.expr) -> str | None:
    return funcao.id if isinstance(funcao, ast.Name) else getattr(funcao, "attr", None)


def _troca_a_barra(chamada: ast.AST | None) -> bool:
    if not (isinstance(chamada, ast.Call) and len(chamada.args) == 2):
        return False
    novo = chamada.args[1]
    return isinstance(novo, ast.Constant) and novo.value == "/"


# Item 19.154: Path(os.path.relpath(...)).as_posix() também sai com /.
def _dentro_de_path(pai: ast.AST | None, pais: dict) -> bool:
    if not (isinstance(pai, ast.Call) and _nome(pai.func) in _CAMINHOS and len(pai.args) == 1):
        return False
    fim = pais.get(pai)
    return isinstance(fim, ast.Attribute) and fim.attr in _FIM_ACEITO


# Item 3.37 do painel WhatsApp: caminho relativo sem .as_posix() sai com \ no Windows e com / na VPS.
# Item 19.148: os.path.relpath (ou relpath importado) só passa com .replace(..., "/") logo depois ou dentro de
# Path(...).as_posix(). Fora do alcance: str() ou f-string de um caminho absoluto, que sai com \ no Windows do mesmo
# jeito.
def _caminhos_sem_barra_normal(texto: str) -> list[int]:
    arvore = ast.parse(texto)
    pais = {filho: no for no in ast.walk(arvore) for filho in ast.iter_child_nodes(no)}
    linhas = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        if _nome(no.func) == "relpath":
            pai = pais.get(no)
            trocada = isinstance(pai, ast.Attribute) and pai.attr == "replace" and _troca_a_barra(pais.get(pai))
            if not (trocada or _dentro_de_path(pai, pais)):
                linhas.append(no.lineno)
            continue
        if not (isinstance(no.func, ast.Attribute) and no.func.attr == "relative_to"):
            continue
        atual = no
        pai = pais.get(atual)
        while isinstance(pai, ast.Attribute) and pai.attr == "with_suffix" and isinstance(pais.get(pai), ast.Call):
            atual = pais[pai]
            pai = pais.get(atual)
        if not (isinstance(pai, ast.Attribute) and pai.attr in _FIM_ACEITO):
            linhas.append(no.lineno)
    return linhas


def test_scripts_gravam_caminho_com_barra_normal():
    achados = [
        f"{arquivo.relative_to(_RAIZ).as_posix()}:{linha}"
        for arquivo in sorted((_RAIZ / "scripts").rglob("*.py"))
        for linha in _caminhos_sem_barra_normal(arquivo.read_text(encoding="utf-8"))
    ]
    assert achados == []


def test_guarda_aponta_caminho_sem_as_posix():
    fonte = (
        "a = str(p.relative_to(ROOT))\n"
        "b = f'{p.relative_to(ROOT)}:1'\n"
        "c = p.relative_to(ROOT).as_posix()\n"
        "d = p.relative_to(ROOT).with_suffix('').parts\n"
        "e = p.relative_to(ROOT).with_suffix('')\n"
    )

    assert _caminhos_sem_barra_normal(fonte) == [1, 2, 5]


# Item 19.148: os.path.relpath devolve o caminho com a barra do sistema.
def test_guarda_aponta_relpath_sem_troca_da_barra():
    fonte = (
        "import os\n"
        "a = os.path.relpath(p, ROOT)\n"
        "b = os.path.relpath(p, ROOT).replace(os.sep, '/')\n"
        "c = os.path.relpath(p, ROOT).replace('\\\\', '_')\n"
    )

    assert _caminhos_sem_barra_normal(fonte) == [2, 4]


# Item 19.154: relpath importado com from e relpath dentro de Path(...).as_posix().
def test_guarda_ve_relpath_importado_e_aceita_path_as_posix():
    fonte = (
        "from os.path import relpath\n"
        "a = relpath(p, ROOT)\n"
        "b = relpath(p, ROOT).replace(os.sep, '/')\n"
        "c = Path(os.path.relpath(p, ROOT)).as_posix()\n"
        "d = str(Path(os.path.relpath(p, ROOT)))\n"
        "e = PurePosixPath(relpath(p, ROOT)).as_posix()\n"
    )

    assert _caminhos_sem_barra_normal(fonte) == [2, 5, 6]
