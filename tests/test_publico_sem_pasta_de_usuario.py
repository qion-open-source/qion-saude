import re
import subprocess
from pathlib import Path

import scripts.exportar_publicacao as exportador

_RAIZ = Path(__file__).resolve().parent.parent
# Item 25.8 (F9b-10): a pasta de usuário de uma máquina (C:\Users\<nome>, /Users/<nome>) traz o nome de quem usa a
# máquina e só vale nela; nos arquivos que vão para a cópia pública, usa-se Path.home() ou %USERPROFILE%.
_PASTA_DE_USUARIO = re.compile(r"[A-Za-z]:\\+Users\\+(?![%<{])|/Users/[A-Za-z]")
# Item 19.187: o script público acha o repositório pela posição do próprio arquivo, não pela pasta de uma máquina.
_PASTA_DO_REPOSITORIO = re.compile(r"(?:[a-z]:|/[a-z])[\\/]+Dev[\\/]+qion|c--Dev-qion", re.IGNORECASE)


def _publicos():
    saida = subprocess.run(["git", "-C", str(_RAIZ), "ls-files", "-z"], capture_output=True, check=True).stdout
    exclusoes = exportador._regras((_RAIZ / "publicacao" / "exclusoes.txt").read_text(encoding="utf-8"))
    permitidos = exportador._regras((_RAIZ / "publicacao" / "prompts_publicos.txt").read_text(encoding="utf-8"))
    for arquivo in filter(None, saida.decode("utf-8").split("\0")):
        fora = any(exportador._casa(arquivo, r) for r in exclusoes)
        if not fora or any(exportador._casa(arquivo, r) for r in permitidos):
            yield arquivo


def test_arquivo_publico_nao_cita_pasta_de_usuario():
    achados = []
    for arquivo in _publicos():
        caminho = _RAIZ / arquivo
        if not caminho.is_file():
            continue
        texto = caminho.read_bytes().decode("utf-8", errors="ignore")
        achados += [
            f"{arquivo}:{n}" for n, linha in enumerate(texto.splitlines(), 1) if _PASTA_DE_USUARIO.search(linha)
        ]
    assert achados == []


def test_script_publico_nao_fixa_a_pasta_do_repositorio():
    achados = []
    for arquivo in _publicos():
        if not arquivo.startswith(("deploy/", "scripts/")):
            continue
        texto = (_RAIZ / arquivo).read_bytes().decode("utf-8", errors="ignore")
        achados += [
            f"{arquivo}:{n}" for n, linha in enumerate(texto.splitlines(), 1) if _PASTA_DO_REPOSITORIO.search(linha)
        ]
    assert achados == []


def test_padrao_ve_as_formas_da_pasta_do_repositorio():
    casos = {
        "C:\\Dev\\qion": True,
        "C:/Dev/qion/": True,
        "/c/Dev/qion/deploy": True,
        "/mnt/c/Dev/qion": True,
        "c--Dev-qion": True,
        "/opt/qion": False,
        "/dev/null": False,
    }
    assert {texto: bool(_PASTA_DO_REPOSITORIO.search(texto)) for texto in casos} == casos


def test_padrao_ve_as_formas_de_pasta_de_usuario():
    # Os exemplos são montados em partes para este arquivo não ter, ele mesmo, uma pasta de usuário.
    casos = {
        "C:" + "\\Users\\fulano\\.claude": True,
        "c:" + "\\\\Users\\\\fulano": True,
        "/" + "Users/fulano/projeto": True,
        "%USERPROFILE%\\.claude": False,
        "C:" + "\\Users\\<nome>": False,
        "/home/qion-ci": False,
    }
    assert {texto: bool(_PASTA_DE_USUARIO.search(texto)) for texto in casos} == casos
