import sqlite3

from app.repositories import _categorias

# ----------------------------------------------------------------------------
# Categorias de POP
# ----------------------------------------------------------------------------

_SELECT_CATEGORIA = "SELECT id, nome, descricao, ativo, criado_em, atualizado_em FROM pop_categorias"


def _filtros_categorias(busca: str | None, apenas_ativas: bool) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativas:
        filtros.append("ativo = 1")
    if busca:
        termo = f"%{busca}%"
        filtros.append("normalize(nome) LIKE normalize(?)")
        params.append(termo)
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_categorias(conn: sqlite3.Connection, busca: str | None = None, apenas_ativas: bool = False) -> int:
    where, params = _filtros_categorias(busca, apenas_ativas)
    return conn.execute(f"SELECT COUNT(*) FROM pop_categorias {where}", params).fetchone()[0]


def listar_categorias(
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
    apenas_ativas: bool = False,
):
    where, params = _filtros_categorias(busca, apenas_ativas)
    return _categorias.listar_paginado(_SELECT_CATEGORIA, where, params, conn, offset, limit)


def listar_categorias_ativas(conn: sqlite3.Connection, busca: str | None = None):
    if busca:
        return conn.execute(
            f"{_SELECT_CATEGORIA} WHERE ativo = 1 AND normalize(nome) LIKE normalize(?) ORDER BY nome",
            (f"%{busca}%",),
        ).fetchall()
    return _categorias.listar_ativas_ordenadas(_SELECT_CATEGORIA, conn)


def buscar_categoria_por_id(categoria_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_CATEGORIA} WHERE id = ?", (categoria_id,)).fetchone()


def buscar_categoria_por_nome(nome: str, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM pop_categorias WHERE nome = ?", (nome,)).fetchone()


def buscar_categoria_por_nome_normalizado(nome: str, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, ativo, descricao FROM pop_categorias WHERE normalize(nome) = normalize(?)", (nome,)
    ).fetchone()


def buscar_categorias_por_nomes_normalizados(nomes: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    resultado: dict[str, dict] = {}
    for nome in nomes:
        row = buscar_categoria_por_nome_normalizado(nome, conn)
        if row:
            resultado[nome] = {"id": row["id"], "ativo": row["ativo"]}
    return resultado


def criar_categoria(nome: str, descricao: str | None, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO pop_categorias (nome, descricao) VALUES (?, ?)",
        (nome, descricao),
    )
    return cur.lastrowid


def atualizar_categoria(categoria_id: int, nome: str, descricao: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pop_categorias SET nome = ?, descricao = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (nome, descricao, categoria_id),
    )


def ativar_categoria(categoria_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pop_categorias SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (categoria_id,),
    )


def desativar_categoria(categoria_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pop_categorias SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (categoria_id,),
    )


# ----------------------------------------------------------------------------
# Modelos de POP
# ----------------------------------------------------------------------------

_SELECT_MODELO = """
    SELECT m.id, m.categoria_id, m.codigo_pop, m.titulo, m.orgao_regulador, m.conteudo,
           m.versao, m.fonte_cabecalho, m.ativo, m.criado_por, m.criado_em, m.atualizado_em,
           c.nome AS categoria_nome
    FROM pop_modelos m
    JOIN pop_categorias c ON c.id = m.categoria_id
"""


def _filtros_modelos(
    busca: str | None,
    categoria_id: int | None,
    orgao_regulador: str | None,
    apenas_ativos: bool,
) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativos:
        filtros.append("m.ativo = 1")
    if busca:
        termo = f"%{busca}%"
        filtros.append("(normalize(m.titulo) LIKE normalize(?) OR m.codigo_pop LIKE ?)")
        params.extend([termo, termo])
    if categoria_id:
        filtros.append("m.categoria_id = ?")
        params.append(categoria_id)
    if orgao_regulador:
        filtros.append("normalize(m.orgao_regulador) = normalize(?)")
        params.append(orgao_regulador)
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_modelos(
    conn: sqlite3.Connection,
    busca: str | None = None,
    categoria_id: int | None = None,
    orgao_regulador: str | None = None,
    apenas_ativos: bool = False,
) -> int:
    where, params = _filtros_modelos(busca, categoria_id, orgao_regulador, apenas_ativos)
    return conn.execute(f"SELECT COUNT(*) FROM pop_modelos m {where}", params).fetchone()[0]


def listar_modelos(
    conn: sqlite3.Connection,
    busca: str | None = None,
    categoria_id: int | None = None,
    orgao_regulador: str | None = None,
    offset: int = 0,
    limit: int = 10,
    apenas_ativos: bool = False,
):
    where, params = _filtros_modelos(busca, categoria_id, orgao_regulador, apenas_ativos)
    return conn.execute(
        f"{_SELECT_MODELO} {where} ORDER BY m.titulo, m.id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def buscar_modelo_por_id(modelo_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_MODELO} WHERE m.id = ?", (modelo_id,)).fetchone()


def buscar_modelos_por_ids(ids: list[int], conn: sqlite3.Connection):
    if not ids:
        return []
    placeholders = ",".join("?" * len(ids))
    return conn.execute(
        f"{_SELECT_MODELO} WHERE m.id IN ({placeholders}) AND m.ativo = 1 ORDER BY c.nome, m.titulo",
        ids,
    ).fetchall()


def buscar_modelo_por_codigo(codigo_pop: str, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, orgao_regulador, versao, fonte_cabecalho FROM pop_modelos WHERE codigo_pop = ?", (codigo_pop,)
    ).fetchone()


def buscar_modelos_por_codigos(codigos: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    resultado: dict[str, dict] = {}
    for codigo in codigos:
        row = conn.execute("SELECT id, ativo FROM pop_modelos WHERE codigo_pop = ?", (codigo,)).fetchone()
        if row:
            resultado[codigo] = {"id": row["id"], "ativo": row["ativo"]}
    return resultado


def criar_modelo(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO pop_modelos
            (categoria_id, codigo_pop, titulo, orgao_regulador, conteudo, versao,
             fonte_cabecalho, criado_por)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["categoria_id"],
            dados["codigo_pop"],
            dados["titulo"],
            dados.get("orgao_regulador") or None,
            dados["conteudo"],
            dados.get("versao") or "1.0",
            dados.get("fonte_cabecalho") or "auto",
            dados.get("criado_por"),
        ),
    )
    return cur.lastrowid


def atualizar_modelo(modelo_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE pop_modelos SET
            categoria_id = ?, codigo_pop = ?, titulo = ?, orgao_regulador = ?,
            conteudo = ?, versao = ?, fonte_cabecalho = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["categoria_id"],
            dados["codigo_pop"],
            dados["titulo"],
            dados.get("orgao_regulador") or None,
            dados["conteudo"],
            dados.get("versao") or "1.0",
            dados.get("fonte_cabecalho") or "auto",
            modelo_id,
        ),
    )


def ativar_modelo(modelo_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pop_modelos SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (modelo_id,),
    )


def desativar_modelo(modelo_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pop_modelos SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (modelo_id,),
    )


def listar_orgaos_reguladores_em_uso(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT orgao_regulador FROM pop_modelos
        WHERE orgao_regulador IS NOT NULL AND TRIM(orgao_regulador) != ''
        ORDER BY orgao_regulador
        """
    ).fetchall()
    return [row["orgao_regulador"] for row in rows]
