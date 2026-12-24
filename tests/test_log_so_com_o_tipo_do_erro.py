import ast
from collections import Counter
from pathlib import Path

from tests.tipos_de_erro import parametros, tipos_de_erro_da_anotacao

_RAIZ = Path(__file__).resolve().parent.parent
_NIVEIS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
# Item 19.122: exceções do próprio QiON com mensagem montada pelo QiON, sem texto de biblioteca ou de serviço
# externo; o log pode levar o texto delas. Classe nova só entra aqui depois de conferido cada raise dela.
_PROPRIAS_COM_MENSAGEM_FIXA = {"ErroArquivoPacote", "ErroCopiaValidacao", "ErroPipeline"}
# Item 19.157 (decisão de Augusto, 14/12/2026): tracebacks aceitos, por arquivo. São o diagnóstico de erro
# inesperado; o da assinatura ICP saiu. Ponto novo só entra aqui depois de decidido.
_TRACEBACKS_ACEITOS = {
    "app/main.py": 3,
    "app/routers/implantacao.py": 2,
    "app/services/arquivos_util.py": 1,
    "app/services/implantacao/notificacao.py": 1,
    "app/services/implantacao/orquestrador.py": 5,
}


def _e_log(chamada: ast.Call) -> bool:
    funcao = chamada.func
    if not (isinstance(funcao, ast.Attribute) and funcao.attr in _NIVEIS):
        return False
    dono = funcao.value
    nome = dono.id if isinstance(dono, ast.Name) else getattr(dono, "attr", "")
    return "log" in nome.lower()


# Item 19.156: com o systemd, o que vai para a saída (print, sys.stderr.write) cai no mesmo journal do log.
def _e_saida(chamada: ast.Call) -> bool:
    funcao = chamada.func
    if isinstance(funcao, ast.Name):
        return funcao.id == "print"
    if not (isinstance(funcao, ast.Attribute) and funcao.attr == "write"):
        return False
    dono = funcao.value
    return (
        isinstance(dono, ast.Attribute)
        and dono.attr in {"stdout", "stderr"}
        and isinstance(dono.value, ast.Name)
        and dono.value.id == "sys"
    )


def _nomes_das_excecoes(tipo: ast.expr) -> set[str]:
    nos = tipo.elts if isinstance(tipo, ast.Tuple) else [tipo]
    return {no.id if isinstance(no, ast.Name) else getattr(no, "attr", "") for no in nos}


# Item 19.122: o nome da exceção só pode aparecer como type(exc), em type(exc).__name__.
def _leva_o_texto(chamada: ast.Call, nome: str) -> bool:
    so_o_tipo = set()
    usos = []
    for argumento in [*chamada.args, *(chave.value for chave in chamada.keywords)]:
        for no in ast.walk(argumento):
            if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "type" and no.args:
                so_o_tipo.add(id(no.args[0]))
            if isinstance(no, ast.Name) and no.id == nome:
                usos.append(no)
    return any(id(uso) not in so_o_tipo for uso in usos)


def _fontes_de_app():
    for arquivo in sorted((_RAIZ / "app").rglob("*.py")):
        yield arquivo.relative_to(_RAIZ).as_posix(), arquivo.read_text(encoding="utf-8")


# Item 19.163: além do except com nome, a função que recebe a exceção por parâmetro anotado com um tipo de erro.
def _escopos(arvore: ast.AST):
    for no in ast.walk(arvore):
        if isinstance(no, ast.ExceptHandler) and no.name and no.type is not None:
            yield no.name, _nomes_das_excecoes(no.type), no.body
        elif isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef):
            for argumento in parametros(no):
                if tipos := tipos_de_erro_da_anotacao(argumento.annotation):
                    yield argumento.arg, tipos, no.body


# Item 19.122: fontes = pares (caminho relativo, texto); sem fontes, lê os arquivos de app/. Fora do alcance: a
# exceção guardada em outro nome antes do log, o traceback (exc_info, logger.exception; ver _tracebacks) e o
# logger sem "log" no nome.
def _logs_com_o_texto_do_erro(fontes=None):
    for arquivo, texto in fontes if fontes is not None else _fontes_de_app():
        achados = set()
        for nome, tipos, corpo in _escopos(ast.parse(texto)):
            if tipos <= _PROPRIAS_COM_MENSAGEM_FIXA:
                continue
            for instrucao in corpo:
                for no in ast.walk(instrucao):
                    if isinstance(no, ast.Call) and (_e_log(no) or _e_saida(no)) and _leva_o_texto(no, nome):
                        achados.add(no.lineno)
        yield from (f"{arquivo}:{linha}" for linha in sorted(achados))


# Item 19.157: traceback = logger.exception(...) ou chamada de log com exc_info que não seja False nem None.
def _tracebacks(fontes=None) -> Counter:
    contagem = Counter()
    for arquivo, texto in fontes if fontes is not None else _fontes_de_app():
        for no in ast.walk(ast.parse(texto)):
            if not (isinstance(no, ast.Call) and _e_log(no)):
                continue
            exc_info = [
                chave.value
                for chave in no.keywords
                if chave.arg == "exc_info"
                and not (isinstance(chave.value, ast.Constant) and chave.value.value in (False, None))
            ]
            if no.func.attr == "exception" or exc_info:
                contagem[arquivo] += 1
    return contagem


def test_log_so_com_o_tipo_do_erro():
    # Item 19.122: o texto de um erro de biblioteca ou de serviço externo pode trazer dado pessoal ou segredo.
    assert list(_logs_com_o_texto_do_erro()) == []


def test_traceback_so_nos_pontos_aceitos():
    # Item 19.157: o traceback também leva o texto do erro; só fica onde Augusto decidiu.
    assert dict(_tracebacks()) == _TRACEBACKS_ACEITOS


# Item 19.122: %s, str(), f-string, atributo e argumento por nome levam o texto; type(exc).__name__ não.
def test_guarda_ve_o_texto_do_erro_em_qualquer_forma():
    fonte = (
        "try:\n"
        "    pass\n"
        "except Exception as exc:\n"
        "    _log.warning('a: %s', exc)\n"
        "    logger.error('b: %s', str(exc))\n"
        "    _LOG.info(f'c: {exc}')\n"
        "    logging.warning('d: %s', exc.args)\n"
        "    _log.log(30, 'e', extra={'erro': exc})\n"
        "    _log.warning('f: %s', type(exc).__name__)\n"
    )
    assert list(_logs_com_o_texto_do_erro(fontes=[("app/x.py", fonte)])) == [
        "app/x.py:4",
        "app/x.py:5",
        "app/x.py:6",
        "app/x.py:7",
        "app/x.py:8",
    ]


# Item 19.122: exceção própria com mensagem fixa, tupla com uma externa, erro fora do log e log fora do except.
def test_guarda_separa_excecao_propria_e_o_que_nao_e_log():
    fonte = (
        "try:\n"
        "    pass\n"
        "except ErroArquivoPacote as exc:\n"
        "    _log.error('a: %s', exc)\n"
        "except (ErroPipeline, ValueError) as exc:\n"
        "    _log.error('b: %s', exc)\n"
        "except Exception as exc:\n"
        "    raise ErroTela(str(exc)) from None\n"
        "_log.warning('c: %s', exc)\n"
    )
    assert list(_logs_com_o_texto_do_erro(fontes=[("app/x.py", fonte)])) == ["app/x.py:6"]


# Item 19.156: print (com ou sem file=) e sys.stdout/sys.stderr.write levam o texto; o tipo só, não.
def test_guarda_ve_o_texto_do_erro_na_saida():
    fonte = (
        "try:\n"
        "    pass\n"
        "except Exception as exc:\n"
        "    print(f'a: {exc}', file=sys.stderr)\n"
        "    print('b:', exc)\n"
        "    sys.stderr.write(str(exc))\n"
        "    sys.stdout.write(repr(exc))\n"
        "    print(f'c: {type(exc).__name__}', file=sys.stderr)\n"
        "    arquivo.write(str(exc))\n"
    )
    assert list(_logs_com_o_texto_do_erro(fontes=[("app/x.py", fonte)])) == [
        "app/x.py:4",
        "app/x.py:5",
        "app/x.py:6",
        "app/x.py:7",
    ]


# Item 19.157: exception() e exc_info verdadeiro contam; exc_info=False, exc_info=None e tarefa.exception() não.
def test_guarda_conta_o_traceback_em_qualquer_forma():
    fonte = (
        "_log.exception('a')\n"
        "_LOG.error('b', exc_info=True)\n"
        "logger.warning('c', exc_info=tarefa.exception())\n"
        "_log.error('d', exc_info=False)\n"
        "_log.error('e', exc_info=None)\n"
        "tarefa.exception()\n"
    )
    assert dict(_tracebacks(fontes=[("app/x.py", fonte)])) == {"app/x.py": 3}


# Item 19.163: exceção recebida por parâmetro, com anotação simples, composta ou entre aspas.
def test_guarda_ve_o_texto_do_erro_recebido_por_parametro():
    fonte = (
        "def a(msg_id: int, erro: sqlite3.OperationalError):\n"
        "    _log.error('a %s: %s', msg_id, erro)\n"
        "def b(erro: Exception | None):\n"
        "    _log.error('b: %s', str(erro))\n"
        "async def c(erro: 'httpx.HTTPError'):\n"
        "    print(erro)\n"
        "def d(erro: ErroArquivoPacote, texto: str, tipo: type[Exception]):\n"
        "    _log.error('d: %s %s %s', erro, texto, tipo)\n"
        "def e(erro: Exception):\n"
        "    _log.error('e: %s', type(erro).__name__)\n"
    )
    assert list(_logs_com_o_texto_do_erro(fontes=[("app/x.py", fonte)])) == [
        "app/x.py:2",
        "app/x.py:4",
        "app/x.py:6",
    ]
