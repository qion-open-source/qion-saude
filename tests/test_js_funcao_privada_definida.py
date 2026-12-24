import re
from pathlib import Path

import pytest

_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"
_CHAMADA = re.compile(r"(?<![\w.$])(_[A-Za-z]\w*)\s*\(")
# Item 19.160: o método de objeto (_m() {}) e os parâmetros com _ também são definições.
_DEFINICAO = re.compile(
    r"\bfunction\s+(_[A-Za-z]\w*)\s*\(|\b(?:const|let|var)\s+(_[A-Za-z]\w*)\s*=|"
    r"(?<![\w.$])(_[A-Za-z]\w*)\s*(?:\([^()]*\)\s*\{|=>)"
)
_PARAMETROS = re.compile(r"\bfunction\b[^(){}]*\(([^()]*)\)|\(([^()]*)\)\s*=>")
_PRIVADO = re.compile(r"(?<![\w.$])_[A-Za-z]\w*")
# Uma / depois de nome, número, ) ou ] é divisão; depois de return e afins, ou de outro sinal, abre expressão regular.
_ANTES_DE_REGEX = re.compile(r"(?:^|[^\w$)\]]|(?<![\w$.])(?:return|typeof|case|in|of|delete|void|throw|new|else|do))$")
_REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/\w*")
_ASPAS = re.compile(r""""(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*'""")


# Item 19.160: só o código. Comentário vira espaço, texto vira '' e expressão regular vira (0); do texto com crase ficam
# os trechos ${...}, que são código.
def _so_codigo(texto):
    codigo, _ = _ler_codigo(texto, 0, dentro_de_crase=False)
    return codigo


def _ler_codigo(texto, i, dentro_de_crase):
    saida, chaves = "", 0
    while i < len(texto):
        if texto.startswith("//", i):
            fim = texto.find("\n", i)
            i = len(texto) if fim < 0 else fim
        elif texto.startswith("/*", i):
            fim = texto.find("*/", i + 2)
            saida, i = saida + " ", len(texto) if fim < 0 else fim + 2
        elif aspas := _ASPAS.match(texto, i):
            saida, i = saida + "''", aspas.end()
        elif texto[i] == "`":
            trecho, i = _ler_crase(texto, i + 1)
            saida += trecho
        elif texto[i] == "/" and _ANTES_DE_REGEX.search(saida.rstrip()) and (regex := _REGEX.match(texto, i)):
            saida, i = saida + "(0)", regex.end()
        elif texto[i] == "}" and dentro_de_crase and chaves == 0:
            return saida, i + 1
        else:
            chaves += {"{": 1, "}": -1}.get(texto[i], 0)
            saida, i = saida + texto[i], i + 1
    return saida, i


def _ler_crase(texto, i):
    saida = "''"
    while i < len(texto) and texto[i] != "`":
        if texto[i] == "\\":
            i += 2
        elif texto.startswith("${", i):
            trecho, i = _ler_codigo(texto, i + 2, dentro_de_crase=True)
            saida += f"+({trecho})"
        else:
            i += 1
    return saida, i + 1


def _sem_definicao(texto):
    codigo = _so_codigo(texto)
    definidas = {nome for grupos in _DEFINICAO.findall(codigo) for nome in grupos if nome}
    definidas |= {
        nome for grupos in _PARAMETROS.findall(codigo) for parte in grupos for nome in _PRIVADO.findall(parte)
    }
    return sorted(set(_CHAMADA.findall(codigo)) - definidas)


_MODULO = re.compile(r"\bQiON\.([A-Z]\w*)\s*=(?!=)\s*")
_MEMBRO_POSTO = re.compile(r"\bQiON\.([A-Z]\w*)\.(\w+)\s*=(?!=)")
_USO = re.compile(r"\bQiON\s*\??\.\s*([A-Z]\w*)\s*\??\.\s*(\w+)")
_CHAVE = re.compile(r"(?:(?:async|get|set)\s+)?(\w+)")


def _ate_fechar(codigo, inicio):
    nivel = 0
    for posicao in range(inicio, len(codigo)):
        nivel += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(codigo[posicao], 0)
        if nivel == 0:
            return codigo[inicio : posicao + 1]
    return codigo[inicio:]


def _chaves(objeto):
    nivel, partes = 0, [""]
    for sinal in objeto[1:-1]:
        nivel += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(sinal, 0)
        if sinal == "," and nivel == 0:
            partes.append("")
        else:
            partes[-1] += sinal
    return {achado.group(1) for parte in partes if (achado := _CHAVE.match(parte.strip()))}


# Item 19.160: o que cada módulo entrega: QiON.X = { ... }, o último return { ... } de QiON.X = (function () { ... }())
# e QiON.X.nome = ...
def _entregues(codigos):
    entregues = {}
    for codigo in codigos.values():
        for modulo in _MODULO.finditer(codigo):
            valor = _ate_fechar(codigo, modulo.end())
            if not valor.startswith("{"):
                retorno = valor.rfind("return {")
                valor = _ate_fechar(valor, retorno + len("return ")) if retorno >= 0 else ""
            entregues.setdefault(modulo.group(1), set()).update(_chaves(valor))
        for modulo, nome in _MEMBRO_POSTO.findall(codigo):
            entregues.setdefault(modulo, set()).add(nome)
    return entregues


def _usos_sem_entrega(textos):
    codigos = {arquivo: _so_codigo(texto) for arquivo, texto in textos.items()}
    entregues = _entregues(codigos)
    return sorted(
        {
            f"{arquivo}: QiON.{modulo}.{nome}"
            for arquivo, codigo in codigos.items()
            for modulo, nome in _USO.findall(codigo)
            if nome not in entregues.get(modulo, set())
        }
    )


# Item 24.147 (achado 1 da revisão da PR #405): função privada apagada e ainda chamada só falha no navegador.
@pytest.mark.parametrize("arquivo", sorted(_JS.rglob("*.js")), ids=lambda caminho: caminho.relative_to(_JS).as_posix())
def test_funcao_privada_chamada_no_modulo_esta_definida_nele(arquivo):
    assert _sem_definicao(arquivo.read_text(encoding="utf-8")) == []


def test_guarda_acha_a_chamada_sem_definicao():
    texto = "function _a() {}\nconst _b = () => 1;\n_a(); _b(); _c(1); obj._d(); // _e()\n"
    assert _sem_definicao(texto) == ["_c"]


# Item 19.160: // e aspas dentro de texto ou de expressão regular não escondem a chamada que vem depois.
@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("x = 'http://a'; _y();", id="barras-no-texto"),
        pytest.param('x = s.replace(/"/g, 1); _y(); z = "a";', id="aspas-na-expressao-regular"),
        pytest.param("x = `http://a/${_y()}`;", id="chamada-dentro-da-crase"),
        pytest.param("x = `${a ? `//${b}` : {c: 1}.c}`; _y();", id="crase-dentro-de-crase"),
        pytest.param("x = a / 2; _y(); z = b / 2;", id="divisao"),
        pytest.param("x = 'it\\'s // a'; _y();", id="aspas-com-escape"),
        pytest.param("if (_y(1)) { a(); }", id="dentro-do-if"),
    ],
)
def test_guarda_ve_a_chamada_depois_de_texto(texto):
    assert _sem_definicao(texto) == ["_y"]


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("/* _x(1) */", id="comentario-de-bloco"),
        pytest.param("a = 'usar _x(1)';", id="texto"),
        pytest.param("function f(a, _x) { _x(); }", id="parametro-de-funcao"),
        pytest.param("f((_x, b) => _x(b)); g(_z => _z());", id="parametro-de-seta"),
        pytest.param("const o = { _x() { return 1; } };", id="metodo-de-objeto"),
    ],
)
def test_guarda_nao_acusa_o_que_nao_e_chamada_sem_definicao(texto):
    assert _sem_definicao(texto) == []


# Item 19.160: função tirada de um módulo e ainda chamada por outro arquivo só falharia no navegador.
def test_funcao_de_outro_modulo_existe_no_modulo():
    textos = {
        arquivo.relative_to(_JS).as_posix(): arquivo.read_text(encoding="utf-8")
        for arquivo in sorted(_JS.rglob("*.js"))
    }
    assert len(_entregues({arquivo: _so_codigo(texto) for arquivo, texto in textos.items()})) > 10
    assert _usos_sem_entrega(textos) == []


def test_guarda_acha_o_uso_de_funcao_que_o_modulo_nao_entrega():
    textos = {
        "a.js": "QiON.A = { um, dois: _dois, tres() { return { quatro: 1 }; } };\nQiON.A.cinco = 1;\n",
        "b.js": "QiON.B = (function () {\n    function f() { return { x: 1 }; }\n    return { seis: f };\n}());\n",
        "c.js": (
            "QiON.A.um(); QiON.A.dois(); QiON.A.tres(); QiON.A.cinco; QiON.B.seis();\n"
            "QiON.A.quatro(); QiON.B?.x(); QiON.C.y(); // QiON.A.sete()\n"
        ),
    }
    assert _usos_sem_entrega(textos) == ["c.js: QiON.A.quatro", "c.js: QiON.B.x", "c.js: QiON.C.y"]
