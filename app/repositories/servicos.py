import sqlite3


def _filtros_servicos(apenas_ativos: bool, busca: str | None) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativos:
        filtros.append("ativo = 1")
    if busca:
        termo = f"%{busca}%"
        filtros.append("(codigo LIKE ? OR normalize(descricao) LIKE normalize(?))")
        params.extend([termo, termo])
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_servicos(apenas_ativos: bool, conn: sqlite3.Connection, busca: str | None = None) -> int:
    where, params = _filtros_servicos(apenas_ativos, busca)
    return conn.execute(f"SELECT COUNT(*) FROM servicos {where}", params).fetchone()[0]


def listar_servicos(
    apenas_ativos: bool,
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    where, params = _filtros_servicos(apenas_ativos, busca)
    return conn.execute(
        f"SELECT id, codigo, descricao, ativo, exibir_agendamento FROM servicos {where} "
        "ORDER BY descricao, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def buscar_servico_por_id(servico_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, codigo, descricao, ativo, exibir_agendamento, valor_unitario FROM servicos WHERE id = ?",
        (servico_id,),
    ).fetchone()


def buscar_servico_por_codigo(codigo: str, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM servicos WHERE codigo = ?", (codigo,)).fetchone()


def buscar_servicos_por_codigos(codigos: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    if not codigos:
        return {}
    placeholders = ",".join("?" * len(codigos))
    rows = conn.execute(
        f"SELECT codigo, id, ativo FROM servicos WHERE codigo IN ({placeholders})",
        codigos,
    ).fetchall()
    return {row["codigo"]: {"id": row["id"], "ativo": row["ativo"]} for row in rows}


def criar_servico(codigo: str, descricao: str, valor_unitario: float, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES (?, ?, ?)",
        (codigo, descricao, valor_unitario),
    )
    return cur.lastrowid


def atualizar_servico(
    servico_id: int, codigo: str, descricao: str, valor_unitario: float, conn: sqlite3.Connection
) -> None:
    conn.execute(
        "UPDATE servicos SET codigo = ?, descricao = ?, valor_unitario = ?, "
        "atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (codigo, descricao, valor_unitario, servico_id),
    )


def definir_ativo(servico_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE servicos SET ativo = ? WHERE id = ?", (1 if ativo else 0, servico_id))


def buscar_servicos_agendamento(busca: str, conn: sqlite3.Connection, limit: int = 15):
    termo = f"%{busca}%"
    return conn.execute(
        """SELECT id, codigo, descricao
           FROM servicos
           WHERE ativo = 1 AND exibir_agendamento = 1
             AND (codigo LIKE ? OR normalize(descricao) LIKE normalize(?))
           ORDER BY descricao LIMIT ?""",
        (termo, termo, limit),
    ).fetchall()


def buscar_servicos_ativos(busca: str, conn: sqlite3.Connection, limit: int = 15):
    termo = f"%{busca}%"
    return conn.execute(
        """SELECT id, codigo, descricao, valor_unitario
           FROM servicos
           WHERE ativo = 1
             AND (codigo LIKE ? OR normalize(descricao) LIKE normalize(?))
           ORDER BY descricao LIMIT ?""",
        (termo, termo, limit),
    ).fetchall()


def listar_servicos_para_agendamento(conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, codigo, descricao, ativo, exibir_agendamento, valor_unitario"
        " FROM servicos WHERE ativo = 1 AND exibir_agendamento = 1"
        " ORDER BY descricao"
    ).fetchall()


def listar_servicos_para_edicao_agendamento(agendamento_id: int, conn: sqlite3.Connection):
    # Item 1.105: o serviço já lançado aparece mesmo inativo, para a edição não apagar a linha.
    return conn.execute(
        "SELECT id, codigo, descricao, ativo, exibir_agendamento, valor_unitario"
        " FROM servicos"
        " WHERE (ativo = 1 AND exibir_agendamento = 1)"
        "   OR id IN (SELECT servico_id FROM agendamento_servicos WHERE agendamento_id = ?)"
        " ORDER BY descricao",
        (agendamento_id,),
    ).fetchall()


def contar_servicos_exibir_agendamento(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM servicos WHERE exibir_agendamento = 1").fetchone()[0]


def set_exibir_agendamento(servico_id: int, valor: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE servicos SET exibir_agendamento = ? WHERE id = ?",
        (valor, servico_id),
    )


def upsert_servico(codigo: str, descricao: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO servicos (codigo, descricao)
        VALUES (?, ?)
        ON CONFLICT(codigo) DO UPDATE SET
            descricao     = excluded.descricao,
            atualizado_em = CURRENT_TIMESTAMP
        """,
        (codigo, descricao),
    )
