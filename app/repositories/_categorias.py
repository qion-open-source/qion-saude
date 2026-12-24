import sqlite3

# Helpers de listagem de "categoria" compartilhados por financeiro.py (categorias
# financeiras) e pops.py (categorias de POP) -- as duas listagens são estruturalmente
# idênticas, só muda o conjunto de colunas/tabela do SELECT (passado como
# `select_prefix`). Centraliza a query para não duplicá-la entre repositórios (BR11).


def listar_paginado(select_prefix: str, where: str, params: list, conn: sqlite3.Connection, offset: int, limit: int):
    return conn.execute(
        f"{select_prefix} {where} ORDER BY nome, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def listar_ativas_ordenadas(select_prefix: str, conn: sqlite3.Connection):
    return conn.execute(f"{select_prefix} WHERE ativo = 1 ORDER BY nome").fetchall()
