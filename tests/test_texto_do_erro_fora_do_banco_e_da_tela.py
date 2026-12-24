import ast
from pathlib import Path

from tests.tipos_de_erro import parametros, tipos_de_erro_da_anotacao

_RAIZ = Path(__file__).resolve().parent.parent
_NIVEIS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
# Item 19.161: funções que transformam a exceção numa mensagem do próprio QiON (texto dos validadores do QiON).
_CONVERSORES_PROPRIOS = {"mensagem_validacao"}
# Item 19.161 (decisão de 14/12/2026): pontos que levam o texto de uma exceção externa e ficam, por função.
# leitura_csv.ler_registros: as mensagens do módulo csv são fixas, sem conteúdo do arquivo, e dizem o que corrigir.
# midias._erro_curto: o texto só vai junto para WappError (recusa da Meta) e _DownloadInvalido (do QiON).
# Item 19.163: mensagem_validacao é o próprio conversor; os dois tratadores de main.py só respondem com o detail da
# HTTPException (do QiON ou fixo do Starlette) e com o 422 padrão do FastAPI.
# Ponto novo só entra aqui depois de decidido.
_ACEITOS = {
    "app/main.py:http_erro_handler",
    "app/main.py:validacao_erro_handler",
    "app/services/_validacao_utils.py:mensagem_validacao",
    "app/services/leitura_csv.py:ler_registros",
    "app/whatsapp/midias.py:_erro_curto",
}


def _fontes_de_app():
    for arquivo in sorted((_RAIZ / "app").rglob("*.py")):
        yield arquivo.relative_to(_RAIZ).as_posix(), arquivo.read_text(encoding="utf-8")


def _nome(no: ast.expr) -> str:
    return no.id if isinstance(no, ast.Name) else getattr(no, "attr", "")


# Item 19.161: externa = qualquer tipo que não seja ValueError (mensagem do QiON pela convenção dos serviços) nem
# classe definida em app/ (exceções do próprio QiON, que levam texto montado pelo QiON ou a recusa já tratada da
# Meta, do Asaas ou da Brevo).
def _externa(tipo: ast.expr, proprias: set[str]) -> bool:
    nos = tipo.elts if isinstance(tipo, ast.Tuple) else [tipo]
    return any(_nome(no) not in proprias | {"ValueError"} for no in nos)


# Item 19.163: a função do mesmo arquivo só é livre se o parâmetro que recebe a exceção for conferido pela anotação.
def _parametros_conferidos(funcoes: list, proprias: set[str]) -> dict[str, list[set[int]]]:
    conferidos: dict[str, list[set[int]]] = {}
    for funcao in funcoes:
        posicionais = [*funcao.args.posonlyargs, *funcao.args.args]
        conferidos.setdefault(funcao.name, []).append(
            {
                posicao
                for posicao, argumento in enumerate(posicionais)
                if tipos_de_erro_da_anotacao(argumento.annotation) - proprias - {"ValueError"}
            }
        )
    return conferidos


# Item 19.161: log e saída são da guarda tests/test_log_so_com_o_tipo_do_erro.py.
def _e_log_ou_saida(chamada: ast.Call) -> bool:
    funcao = chamada.func
    if isinstance(funcao, ast.Name):
        return funcao.id == "print"
    if not isinstance(funcao, ast.Attribute):
        return False
    if funcao.attr in _NIVEIS:
        return "log" in _nome(funcao.value).lower()
    return funcao.attr == "write" and _nome(funcao.value) in {"stdout", "stderr"}


# Item 19.161: o objeto da exceção passado adiante não leva o texto (raise, return, atribuição, type(), isinstance(),
# função do mesmo arquivo com o parâmetro conferido); comparação e log também não.
def _uso_livre(no: ast.Name, pais: dict, locais: dict[str, list[set[int]]]) -> bool:
    pai = pais[id(no)]
    if isinstance(pai, (ast.Raise, ast.Return)) or (isinstance(pai, ast.Assign) and pai.value is no):
        return True
    if isinstance(pai, ast.Call) and no in pai.args and isinstance(pai.func, ast.Name):
        if pai.func.id in {"type", "isinstance"} | _CONVERSORES_PROPRIOS:
            return True
        if pai.func.id in locais and all(pai.args.index(no) in posicoes for posicoes in locais[pai.func.id]):
            return True
    sobe = no
    while id(sobe) in pais and not isinstance(sobe, ast.stmt):
        sobe = pais[id(sobe)]
        if isinstance(sobe, ast.Compare) or (isinstance(sobe, ast.Call) and _e_log_ou_saida(sobe)):
            return True
    return False


# Item 19.161: fontes = pares (caminho relativo, texto); sem fontes, lê os arquivos de app/. Escopos: o except de
# exceção externa com nome e a função com parâmetro anotado com um tipo de erro externo (item 19.163: também em
# X | None e Optional[X]). Fora do alcance: a exceção guardada em outro nome e depois lida, a devolvida por return e
# lida por quem chamou, e a ValueError levantada por biblioteca.
def _textos_de_erro_externo(fontes=None):
    fontes = list(fontes if fontes is not None else _fontes_de_app())
    proprias = {no.name for _, texto in fontes for no in ast.walk(ast.parse(texto)) if isinstance(no, ast.ClassDef)}
    for arquivo, texto in fontes:
        arvore = ast.parse(texto)
        pais = {id(filho): no for no in ast.walk(arvore) for filho in ast.iter_child_nodes(no)}
        funcoes = [no for no in ast.walk(arvore) if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef))]
        locais = _parametros_conferidos(funcoes, proprias)
        escopos = []
        for no in ast.walk(arvore):
            if isinstance(no, ast.ExceptHandler) and no.name and no.type is not None and _externa(no.type, proprias):
                escopos.append((no.name, no))
        for funcao in funcoes:
            for argumento in parametros(funcao):
                if tipos_de_erro_da_anotacao(argumento.annotation) - proprias - {"ValueError"}:
                    escopos.append((argumento.arg, funcao))
        achados = set()
        for nome, escopo in escopos:
            for instrucao in escopo.body:
                for no in ast.walk(instrucao):
                    if isinstance(no, ast.Name) and no.id == nome and isinstance(no.ctx, ast.Load):
                        if not _uso_livre(no, pais, locais):
                            achados.add(no)
        for no in sorted(achados, key=lambda achado: achado.lineno):
            dono = pais[id(no)]
            while id(dono) in pais and not isinstance(dono, (ast.FunctionDef, ast.AsyncFunctionDef)):
                dono = pais[id(dono)]
            yield f"{arquivo}:{no.lineno}", f"{arquivo}:{getattr(dono, 'name', '<módulo>')}"


def test_texto_do_erro_externo_fora_do_banco_e_da_tela():
    # Item 19.161: o que vai ao banco ou à tela leva só o tipo do erro externo, nunca o texto dele.
    assert [linha for linha, funcao in _textos_de_erro_externo() if funcao not in _ACEITOS] == []


# Item 19.163: o texto do erro também sai por traceback.format_exc() e sys.exc_info(), sem o nome da exceção.
def _erro_sem_nome(fontes=None):
    for arquivo, texto in fontes if fontes is not None else _fontes_de_app():
        for no in ast.walk(ast.parse(texto)):
            if isinstance(no, ast.Call) and _nome(no.func) in {"format_exc", "format_exception", "exc_info"}:
                yield f"{arquivo}:{no.lineno}"


def test_texto_do_erro_nao_sai_pelo_traceback():
    assert list(_erro_sem_nome()) == []


def test_guarda_ve_o_traceback_como_texto():
    fonte = "gravar(traceback.format_exc())\ngravar(sys.exc_info()[1])\n_log.error('a', exc_info=True)\n"
    assert list(_erro_sem_nome(fontes=[("app/x.py", fonte)])) == ["app/x.py:1", "app/x.py:2"]


def test_pontos_aceitos_seguem_existindo():
    # Item 19.161: ponto aceito que sumiu sai da lista, para ela não esconder um ponto novo com o mesmo nome.
    assert {funcao for _, funcao in _textos_de_erro_externo()} == _ACEITOS


# Item 19.161: str(), f-string, format, atributo, valor de dicionário e exceção do QiON com o texto contam.
def test_guarda_ve_o_texto_do_erro_externo_em_qualquer_forma():
    fonte = (
        "try:\n"
        "    pass\n"
        "except Exception as exc:\n"
        "    api_exc = ErroDoQiON(str(exc))\n"
        "    gravar(f'falhou: {exc}')\n"
        "    contexto = {'erro': exc.args}\n"
        "    gravar('falhou: {}'.format(exc))\n"
        "except (ErroDoQiON, httpx.HTTPError) as exc:\n"
        "    gravar(str(exc))\n"
        "def _falhar(exc: Exception):\n"
        "    gravar(f'Falha inesperada: {exc}')\n"
        "class ErroDoQiON(Exception):\n"
        "    pass\n"
    )
    assert [linha for linha, _ in _textos_de_erro_externo(fontes=[("app/x.py", fonte)])] == [
        "app/x.py:4",
        "app/x.py:5",
        "app/x.py:6",
        "app/x.py:7",
        "app/x.py:9",
        "app/x.py:11",
    ]


# Item 19.161: ValueError, exceção do QiON, o tipo, comparação, log, objeto passado adiante e conversor do QiON.
def test_guarda_separa_o_que_nao_leva_o_texto():
    fonte = (
        "def _local(exc: Exception):\n"
        "    return None\n"
        "try:\n"
        "    pass\n"
        "except ValueError as e:\n"
        "    gravar(str(e))\n"
        "except ErroDoQiON as e:\n"
        "    gravar(str(e))\n"
        "except ValidationError as e:\n"
        "    raise ValueError(mensagem_validacao(e)) from None\n"
        "except Exception as exc:\n"
        "    gravar(f'falhou ({type(exc).__name__})')\n"
        "    if 'locked' in str(exc):\n"
        "        pass\n"
        "    _log.warning('a: %s', exc)\n"
        "    _local(exc)\n"
        "    guardada = exc\n"
        "    raise exc\n"
        "class ErroDoQiON(Exception):\n"
        "    pass\n"
    )
    assert list(_textos_de_erro_externo(fontes=[("app/x.py", fonte)])) == []


# Item 19.163: função do mesmo arquivo sem anotação, anotação composta, tipo de biblioteca e tipo entre aspas.
def test_guarda_ve_auxiliar_sem_anotacao_e_anotacao_composta():
    fonte = (
        "def _msg(e):\n"
        "    return str(e)\n"
        "try:\n"
        "    pass\n"
        "except Exception as exc:\n"
        "    gravar(_msg(exc))\n"
        "    _b(1, exc)\n"
        "def _a(e: Exception | None):\n"
        "    gravar(str(e))\n"
        "def _b(n: int, e: Optional[sqlite3.Error]):\n"
        "    gravar(str(e))\n"
        "def _c(e: 'httpx.HTTPError'):\n"
        "    gravar(f'{e}')\n"
        "def _d(e: ErroDoQiON | None, t: type[Exception], v: ValueError):\n"
        "    gravar(str(e), str(t), str(v))\n"
        "class ErroDoQiON(Exception):\n"
        "    pass\n"
    )
    assert [linha for linha, _ in _textos_de_erro_externo(fontes=[("app/x.py", fonte)])] == [
        "app/x.py:6",
        "app/x.py:9",
        "app/x.py:11",
        "app/x.py:13",
    ]
