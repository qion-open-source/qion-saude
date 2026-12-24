import sqlite3


def buscar_nome(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT nome FROM marca_config WHERE id = 1").fetchone()
    return row[0] if row else None


def gravar_nome(nome: str | None, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE marca_config SET nome = ? WHERE id = 1", (nome,))


def buscar_imagens(conn: sqlite3.Connection) -> tuple[bool, int]:
    row = conn.execute("SELECT imagens_tela, imagens_versao FROM marca_config WHERE id = 1").fetchone()
    return (bool(row[0]), int(row[1])) if row else (False, 0)


def gravar_imagens(tela: bool, versao: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE marca_config SET imagens_tela = ?, imagens_versao = ? WHERE id = 1",
        (1 if tela else 0, versao),
    )


def buscar_arquivos(conn: sqlite3.Connection) -> tuple[str | None, str | None]:
    row = conn.execute("SELECT icone_arquivo, logo_arquivo FROM marca_config WHERE id = 1").fetchone()
    return (row[0], row[1]) if row else (None, None)


def gravar_arquivos(icone: str | None, logo: str | None, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE marca_config SET icone_arquivo = ?, logo_arquivo = ? WHERE id = 1", (icone, logo))
