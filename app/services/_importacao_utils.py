import sqlite3
from collections.abc import Callable


def buscar_existentes_por_titulo(
    chaves: list[tuple[str, ...]],
    conn: sqlite3.Connection,
    buscar_por_titulos: Callable[[list[str], sqlite3.Connection], dict[str, dict]],
) -> dict[tuple[str, ...], dict]:
    titulos = [chave[0] for chave in chaves]
    existentes = buscar_por_titulos(titulos, conn)
    return {(titulo,): dado for titulo, dado in existentes.items()}
