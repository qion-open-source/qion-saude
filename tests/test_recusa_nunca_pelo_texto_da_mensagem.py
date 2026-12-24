import ast
import sys
from pathlib import Path

import pytest

# Item 1.129 do painel Achados de Uso: nenhum código decide pela palavra da mensagem de uma exceção, em
# qualquer forma ("x" in msg, ==, !=, startswith, endswith) e com qualquer nome de variável, em app/ inteiro
# (§4.8 de docs/especificacao_crud_lista_gerenciavel.md). Segue a variável do except, o que se atribui dela
# (msg = str(e)) e o parâmetro de função que a recebe (como os antigos _status_erro do item 1.128).

_APP = Path(__file__).resolve().parents[1] / "app"
_METODOS_DE_TEXTO = {"startswith", "endswith", "find", "rfind", "index", "rindex", "count"}
_TRANSFORMACOES = {"lower", "upper", "casefold", "strip", "lstrip", "rstrip"}
_OPERADORES = (ast.In, ast.NotIn, ast.Eq, ast.NotEq)

# Texto que não é nosso (biblioteca ou banco) ou que não escolhe código de resposta; cada linha tem o motivo.
_PERMITIDOS = {
    "database.py:_executar_migration": "texto do SQLite (coluna duplicada); o sqlite3 não tem tipo próprio",
    "services/identity_usuarios.py:aceitar_convite": "nome da restrição UNIQUE do SQLite no IntegrityError",
    "services/identity_usuarios.py:criar_usuario_para_pessoa": "nome da restrição UNIQUE do SQLite no IntegrityError",
    "services/leitura_csv.py:ler_registros": "texto do csv.Error da biblioteca padrão",
    "services/implantacao/common.py:tipo_erro_arquivo": (
        "classifica o erro de anexo no relatório da importação, sem código de resposta; "
        "tests/services/implantacao/test_common.py confere com as mensagens reais de arquivos_util"
    ),
}


def _e_texto(no) -> bool:
    return isinstance(no, ast.Constant) and isinstance(no.value, str)


def _marcado(no, marcados: set) -> bool:
    if isinstance(no, ast.Name):
        return no.id in marcados
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "str" and no.args:
        return _marcado(no.args[0], marcados)
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr in _TRANSFORMACOES:
        return _marcado(no.func.value, marcados)
    if isinstance(no, ast.Attribute) and no.attr == "args":
        return _marcado(no.value, marcados)
    if isinstance(no, ast.Subscript):
        return _marcado(no.value, marcados)
    return False


def _espalhar(nos: list, marcados: set) -> set:
    marcados = set(marcados)
    mudou = True
    while mudou:
        mudou = False
        for raiz in nos:
            for no in ast.walk(raiz):
                if isinstance(no, ast.Assign) and _marcado(no.value, marcados):
                    for alvo in no.targets:
                        if isinstance(alvo, ast.Name) and alvo.id not in marcados:
                            marcados.add(alvo.id)
                            mudou = True
    return marcados


def _decisoes(nos: list, marcados: set) -> list:
    linhas = []
    for raiz in nos:
        for no in ast.walk(raiz):
            if isinstance(no, ast.Compare) and any(isinstance(op, _OPERADORES) for op in no.ops):
                lados = [no.left, *no.comparators]
                if any(_e_texto(lado) for lado in lados) and any(_marcado(lado, marcados) for lado in lados):
                    linhas.append(no.lineno)
            if (
                isinstance(no, ast.Call)
                and isinstance(no.func, ast.Attribute)
                and no.func.attr in _METODOS_DE_TEXTO
                and _marcado(no.func.value, marcados)
                and any(_e_texto(arg) for arg in no.args)
            ):
                linhas.append(no.lineno)
    return linhas


def _chamadas_marcadas(nos: list, marcados: set) -> list:
    saida = []
    for raiz in nos:
        for no in ast.walk(raiz):
            if not isinstance(no, ast.Call):
                continue
            nome = no.func.id if isinstance(no.func, ast.Name) else getattr(no.func, "attr", None)
            for posicao, arg in enumerate(no.args):
                if nome and _marcado(arg, marcados):
                    saida.append((nome, posicao))
    return saida


def _funcoes() -> dict:
    funcoes = {}
    for arquivo in sorted(_APP.rglob("*.py")):
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        relativo = arquivo.relative_to(_APP).as_posix()
        for no in ast.walk(arvore):
            if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcoes.setdefault(no.name, []).append((relativo, no))
    return funcoes


def _achados() -> dict:
    funcoes = _funcoes()
    achados = {}
    pendentes = []
    for lista in funcoes.values():
        for relativo, funcao in lista:
            for no in ast.walk(funcao):
                if isinstance(no, ast.ExceptHandler) and no.name:
                    pendentes.append((relativo, funcao, no.body, {no.name}))
    vistos = set()
    while pendentes:
        relativo, funcao, corpo, marcados = pendentes.pop()
        marcados = _espalhar(corpo, marcados)
        for linha in _decisoes(corpo, marcados):
            achados.setdefault(f"{relativo}:{funcao.name}", set()).add(linha)
        for nome, posicao in _chamadas_marcadas(corpo, marcados):
            for destino_relativo, destino in funcoes.get(nome, []):
                nomes = [a.arg for a in destino.args.args if a.arg not in ("self", "cls")]
                if posicao < len(nomes) and (destino_relativo, destino.name, nomes[posicao]) not in vistos:
                    vistos.add((destino_relativo, destino.name, nomes[posicao]))
                    pendentes.append((destino_relativo, destino, destino.body, {nomes[posicao]}))
    return achados


def test_nenhum_codigo_decide_pelo_texto_da_mensagem_de_erro():
    achados = _achados()
    fora_da_lista = sorted(f"{chave} {sorted(linhas)}" for chave, linhas in achados.items() if chave not in _PERMITIDOS)
    assert fora_da_lista == []


def test_lista_de_permitidos_nao_tem_sobra():
    assert sorted(set(_PERMITIDOS) - set(_achados())) == []


_ANTES = "def f():\n    try:\n        g()\n    except ValueError as erro:\n"


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        (_ANTES + '        return 404 if "nao" in str(erro) else 422\n', "modulo.py:f"),
        (_ANTES + '        texto = str(erro).lower()\n        return texto.startswith("x")\n', "modulo.py:f"),
        (_ANTES + '        return str(erro) == "Registro nao encontrado."\n', "modulo.py:f"),
        (_ANTES + '        return erro.args[0].endswith(".")\n', "modulo.py:f"),
        ('def h(texto):\n    return "nao" in texto\n\n\n' + _ANTES + "        return h(str(erro))\n", "modulo.py:h"),
    ],
)
def test_a_guarda_acha_cada_forma(tmp_path, monkeypatch, codigo, esperado):
    (tmp_path / "modulo.py").write_text(codigo, encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_APP", tmp_path)
    assert list(_achados()) == [esperado]


def test_a_guarda_nao_acha_constante_nem_texto_fora_do_except(tmp_path, monkeypatch):
    codigo = 'MSG = "Cadastro mesclado."\n\n\ndef h(nome):\n    return "a" in nome\n\n\n' + _ANTES
    codigo += "        return str(erro) == MSG\n"
    (tmp_path / "modulo.py").write_text(codigo, encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_APP", tmp_path)
    assert _achados() == {}
