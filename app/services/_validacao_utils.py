import re
from datetime import date, datetime

from pydantic import ValidationError

_TIPOS_DOS_VALIDADORES = frozenset({"value_error", "assertion_error"})
_DATA = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_DATA_HORA = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", re.ASCII)


# Item 3.35: o texto dos validadores do sistema fica; o erro padrão do pydantic (em inglês) vira português.
def mensagem_validacao(e: ValidationError) -> str:
    erro = e.errors()[0]
    if erro["type"] in _TIPOS_DOS_VALIDADORES:
        return erro["msg"].removeprefix("Value error, ").removeprefix("Assertion failed, ")
    if not erro["loc"]:
        return "Dados inválidos"
    campo = str(erro["loc"][-1]).replace("_", " ")
    if erro["type"] == "missing" or erro.get("input") in ("", None):
        return f"Campo obrigatório não preenchido: {campo}"
    return f"Valor inválido no campo {campo}"


# Item 1.122: o banco compara datas como texto e o SQLite devolve NULL para data inexistente.
def conferir_data(valor: object, campo: str) -> str:
    if isinstance(valor, str) and _DATA.fullmatch(valor):
        try:
            date.fromisoformat(valor)
        except ValueError:
            pass
        else:
            return valor
    raise ValueError(f"Data inválida no campo {campo}.")


def conferir_data_hora(valor: object, campo: str) -> str:
    if isinstance(valor, str) and _DATA_HORA.fullmatch(valor):
        try:
            datetime.fromisoformat(valor)
        except ValueError:
            pass
        else:
            return valor
    raise ValueError(f"Data e hora inválidas no campo {campo}.")
