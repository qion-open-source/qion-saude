import sqlite3

_SELECT_COLS = """
    SELECT id, usuario_id, cnpj, nome_fantasia, email, telefone,
           cep, logradouro, numero, complemento, bairro, cidade,
           estado, pais, logomarca_foto, ativo, criado_em, atualizado_em, codigo
    FROM pessoas_juridicas
"""


def _filtros(usuario_id: int, busca: str | None) -> tuple[str, list]:
    conds = ["usuario_id = ?"]
    params: list = [usuario_id]
    if busca:
        termo = f"%{busca}%"
        conds.append("(normalize(nome_fantasia) LIKE normalize(?) OR cnpj LIKE ? OR codigo LIKE ?)")
        params.extend([termo, termo, termo])
    return f"WHERE {' AND '.join(conds)}", params


def contar_todas_por_usuario(usuario_id: int, conn: sqlite3.Connection, busca: str | None = None) -> int:
    where, params = _filtros(usuario_id, busca)
    return conn.execute(f"SELECT COUNT(*) FROM pessoas_juridicas {where}", params).fetchone()[0]


def listar_todas_por_usuario(
    usuario_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
) -> list:
    where, params = _filtros(usuario_id, busca)
    return conn.execute(
        f"{_SELECT_COLS} {where} ORDER BY nome_fantasia, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def buscar_ativa_por_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pj.id, pj.usuario_id, pj.cnpj, pj.nome_fantasia, pj.email, pj.telefone,
               pj.cep, pj.logradouro, pj.numero, pj.complemento, pj.bairro, pj.cidade,
               pj.estado, pj.pais, pj.logomarca_foto, pj.ativo, pj.criado_em, pj.atualizado_em,
               pj.codigo
        FROM pessoas_juridicas pj
        JOIN usuarios u ON u.pj_ativa_id = pj.id
        WHERE u.id = ? AND pj.ativo = 1
        """,
        (usuario_id,),
    ).fetchone()


# Item 19.130 (exceção escrita do §4.7): a de outro usuário volta None, como a que não existe, e a tela responde 404;
# é cadastro privado de cada usuário, que nenhuma tela mostra a outro.
def buscar_por_id(pj_id: int, usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, usuario_id, cnpj, nome_fantasia, email, telefone,
               cep, logradouro, numero, complemento, bairro, cidade,
               estado, pais, logomarca_foto, ativo, criado_em, atualizado_em, codigo
        FROM pessoas_juridicas
        WHERE id = ? AND usuario_id = ?
        """,
        (pj_id, usuario_id),
    ).fetchone()


def criar(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO pessoas_juridicas
            (usuario_id, cnpj, nome_fantasia, email, telefone,
             cep, logradouro, numero, complemento, bairro, cidade, estado, pais, codigo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["usuario_id"],
            dados["cnpj"],
            dados["nome_fantasia"],
            dados.get("email") or None,
            dados.get("telefone") or None,
            dados.get("cep") or None,
            dados.get("logradouro") or None,
            dados.get("numero") or None,
            dados.get("complemento") or None,
            dados.get("bairro") or None,
            dados.get("cidade") or None,
            dados.get("estado") or None,
            dados.get("pais") or "Brasil",
            dados.get("codigo") or None,
        ),
    )
    return cur.lastrowid


def atualizar(pj_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE pessoas_juridicas SET
            cnpj = ?, nome_fantasia = ?, email = ?, telefone = ?,
            cep = ?, logradouro = ?, numero = ?, complemento = ?,
            bairro = ?, cidade = ?, estado = ?, pais = ?, codigo = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["cnpj"],
            dados["nome_fantasia"],
            dados.get("email") or None,
            dados.get("telefone") or None,
            dados.get("cep") or None,
            dados.get("logradouro") or None,
            dados.get("numero") or None,
            dados.get("complemento") or None,
            dados.get("bairro") or None,
            dados.get("cidade") or None,
            dados.get("estado") or None,
            dados.get("pais") or "Brasil",
            dados.get("codigo") or None,
            pj_id,
        ),
    )


def desativar(pj_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pessoas_juridicas SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (pj_id,),
    )


def reativar(pj_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pessoas_juridicas SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (pj_id,),
    )


def vincular(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET pj_ativa_id = ? WHERE id = ?",
        (pj_id, usuario_id),
    )


def desvincular(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET pj_ativa_id = NULL WHERE id = ?",
        (usuario_id,),
    )


def listar_ids_por_usuario(usuario_id: int, conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute("SELECT id FROM pessoas_juridicas WHERE usuario_id = ? ORDER BY id", (usuario_id,)).fetchall()
    return [row["id"] for row in rows]


def transferir_para_usuario(usuario_id_atual: int, usuario_id_novo: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pessoas_juridicas SET usuario_id = ?, atualizado_em = CURRENT_TIMESTAMP WHERE usuario_id = ?",
        (usuario_id_novo, usuario_id_atual),
    )


def atualizar_logomarca(pj_id: int, caminho: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE pessoas_juridicas
        SET logomarca_foto = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (caminho, pj_id),
    )
