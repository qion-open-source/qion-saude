import ast
import re
from pathlib import Path

_PASTA = Path(__file__).resolve().parents[3] / "app" / "services" / "implantacao"
_PACOTE = "app.services.implantacao"
_MODULO = f"{_PACOTE}.common"
_POSICAO_MENSAGEM = {"erro": 3, "aviso": 2, "info": 2}
_CONSTANTE = re.compile(r"_?[A-Z][A-Z0-9_]*$")


# Item 19.128: o módulo e as funções contam pelo import do próprio arquivo, com qualquer nome, só se vierem de common.
def _nomes_de_common(arvore: ast.Module) -> tuple[set[str], dict[str, str]]:
    modulos = {_MODULO}
    funcoes = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos.update(a.asname for a in no.names if a.name == _MODULO and a.asname)
        elif isinstance(no, ast.ImportFrom) and (no.module == _PACOTE or (no.level == 1 and no.module is None)):
            modulos.update(a.asname or a.name for a in no.names if a.name == "common")
        elif isinstance(no, ast.ImportFrom) and (no.module == _MODULO or (no.level == 1 and no.module == "common")):
            for a in no.names:
                nomes = set(_POSICAO_MENSAGEM) if a.name == "*" else {a.name} & set(_POSICAO_MENSAGEM)
                funcoes.update({a.asname or nome: nome for nome in nomes})
    return modulos, funcoes


def _nome_chamado(no: ast.Call, arquivo: str, modulos: set[str], funcoes: dict[str, str]) -> str | None:
    funcao = no.func
    if isinstance(funcao, ast.Attribute) and ast.unparse(funcao.value) in modulos:
        return funcao.attr
    if isinstance(funcao, ast.Name):
        return funcao.id if arquivo == "common.py" else funcoes.get(funcao.id)
    return None


def _sem_valor_variavel(no: ast.expr) -> bool:
    if isinstance(no, ast.Constant):
        return True
    if isinstance(no, ast.JoinedStr):
        return all(
            isinstance(parte, ast.Constant)
            or (isinstance(parte.value, ast.Name) and _CONSTANTE.match(parte.value.id) is not None)
            for parte in no.values
        )
    return False


def _chamadas_sem_tipo(pasta: Path) -> list[str]:
    faltando = []
    for caminho in sorted(pasta.glob("*.py")):
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
        modulos, funcoes = _nomes_de_common(arvore)
        for no in ast.walk(arvore):
            if not isinstance(no, ast.Call):
                continue
            nome = _nome_chamado(no, caminho.name, modulos, funcoes)
            if nome not in _POSICAO_MENSAGEM:
                continue
            palavras = {k.arg: k.value for k in no.keywords}
            posicao = _POSICAO_MENSAGEM[nome]
            mensagem = no.args[posicao] if len(no.args) > posicao else palavras.get("mensagem")
            if mensagem is None or _sem_valor_variavel(mensagem):
                continue
            tipo = palavras.get("tipo")
            if tipo is None or isinstance(tipo, ast.JoinedStr):
                faltando.append(f"{caminho.name}:{no.lineno}")
    return faltando


def test_mensagem_com_valor_do_pacote_tem_tipo_sem_valor():
    assert _chamadas_sem_tipo(_PASTA) == []


def test_guarda_aponta_chamada_sem_tipo(tmp_path):
    (tmp_path / "falso.py").write_text(
        "from app.services.implantacao import common\n"
        'common.erro("x", 1, "c", f"valor {v}")\n'
        'common.erro("x", 1, "c", f"valor {v}", tipo="valor")\n'
        'common.aviso("x", 1, f"limite de {_MAXIMO}")\n',
        encoding="utf-8",
    )
    assert _chamadas_sem_tipo(tmp_path) == ["falso.py:2"]


# Item 19.128: common com outro nome e as funções importadas direto contam; um common de outro pacote, não.
def test_guarda_ve_common_com_outro_nome_e_ignora_outro_modulo(tmp_path):
    (tmp_path / "falso.py").write_text(
        "from app.services.implantacao.common import erro as registrar_erro\n"
        "import app.services.implantacao.common as cm\n"
        "from outro_pacote import common\n"
        'registrar_erro("x", 1, "c", f"valor {v}")\n'
        'cm.aviso("x", 1, f"valor {v}")\n'
        'app.services.implantacao.common.info("x", 1, f"valor {v}")\n'
        'common.erro("x", 1, "c", f"valor {v}")\n',
        encoding="utf-8",
    )
    assert _chamadas_sem_tipo(tmp_path) == ["falso.py:4", "falso.py:5", "falso.py:6"]
