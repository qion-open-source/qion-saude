import ast
import builtins


def _e_tipo_de_erro(nome: str) -> bool:
    tipo = getattr(builtins, nome, None)
    return nome.endswith(("Error", "Exception")) or (isinstance(tipo, type) and issubclass(tipo, BaseException))


# Item 19.163: tipos de erro de uma anotação, também em X | None, Optional[X], Union[X, Y], Annotated[X, ...] e entre
# aspas. type[X] é a classe, sem texto. Fora do alcance: classe de biblioteca sem Error nem Exception no fim do nome.
def tipos_de_erro_da_anotacao(no: ast.expr | None) -> set[str]:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return tipos_de_erro_da_anotacao(ast.parse(no.value, mode="eval").body)
    if isinstance(no, ast.BinOp):
        return tipos_de_erro_da_anotacao(no.left) | tipos_de_erro_da_anotacao(no.right)
    if isinstance(no, ast.Tuple):
        return {tipo for parte in no.elts for tipo in tipos_de_erro_da_anotacao(parte)}
    if isinstance(no, ast.Subscript):
        dono = no.value.id if isinstance(no.value, ast.Name) else getattr(no.value, "attr", "")
        return tipos_de_erro_da_anotacao(no.slice) if dono in {"Optional", "Union", "Annotated"} else set()
    nome = no.id if isinstance(no, ast.Name) else getattr(no, "attr", "")
    return {nome} if _e_tipo_de_erro(nome) else set()


def parametros(funcao: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.arg]:
    return [*funcao.args.posonlyargs, *funcao.args.args, *funcao.args.kwonlyargs]
