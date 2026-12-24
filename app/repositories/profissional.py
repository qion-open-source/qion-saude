import sqlite3


def buscar_por_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, usuario_id, ocupacao, especialidade, identidade,
               assinatura_imagem, percentual_comissao, ativo, criado_em, atualizado_em
        FROM profissional
        WHERE usuario_id = ? AND ativo = 1
        """,
        (usuario_id,),
    ).fetchone()


def listar_ativos(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT p.usuario_id, pe.nome_completo, p.especialidade, p.identidade
        FROM profissional p
        JOIN usuarios u ON u.id = p.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        WHERE p.ativo = 1 AND u.ativo = 1
        ORDER BY pe.nome_completo
        """,
    ).fetchall()


def buscar_ativos(busca: str, conn: sqlite3.Connection, limit: int = 10) -> list:
    termo = f"%{busca}%"
    return conn.execute(
        """
        SELECT p.usuario_id, pe.nome_completo, p.especialidade, p.identidade
        FROM profissional p
        JOIN usuarios u ON u.id = p.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        WHERE p.ativo = 1 AND u.ativo = 1
          AND (normalize(pe.nome_completo) LIKE normalize(?) OR normalize(p.identidade) LIKE normalize(?))
        ORDER BY pe.nome_completo
        LIMIT ?
        """,
        (termo, termo, limit),
    ).fetchall()


def listar_elegiveis_agendamento(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT p.usuario_id, pe.nome_completo, p.especialidade, p.identidade
        FROM profissional p
        JOIN usuarios u ON u.id = p.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        WHERE p.ativo = 1 AND u.ativo = 1
          AND EXISTS (
              SELECT 1 FROM usuario_horarios h
              WHERE h.usuario_id = p.usuario_id AND h.ativo = 1
          )
        ORDER BY pe.nome_completo
        """,
    ).fetchall()


def buscar_elegiveis_agendamento(busca: str, conn: sqlite3.Connection, limit: int = 10) -> list:
    termo = f"%{busca}%"
    return conn.execute(
        """
        SELECT p.usuario_id, pe.nome_completo, p.especialidade, p.identidade
        FROM profissional p
        JOIN usuarios u ON u.id = p.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        WHERE p.ativo = 1 AND u.ativo = 1
          AND (normalize(pe.nome_completo) LIKE normalize(?) OR normalize(p.identidade) LIKE normalize(?))
          AND EXISTS (
              SELECT 1 FROM usuario_horarios h
              WHERE h.usuario_id = p.usuario_id AND h.ativo = 1
          )
        ORDER BY pe.nome_completo
        LIMIT ?
        """,
        (termo, termo, limit),
    ).fetchall()


def verificar_elegibilidade(usuario_id: int, conn: sqlite3.Connection) -> dict:
    tem_dados_profissionais = (
        conn.execute("SELECT 1 FROM profissional WHERE usuario_id = ? AND ativo = 1", (usuario_id,)).fetchone()
        is not None
    )
    tem_horarios = (
        conn.execute("SELECT 1 FROM usuario_horarios WHERE usuario_id = ? AND ativo = 1", (usuario_id,)).fetchone()
        is not None
    )
    return {"tem_dados_profissionais": tem_dados_profissionais, "tem_horarios": tem_horarios}


def criar(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO profissional
            (usuario_id, ocupacao, especialidade, identidade, assinatura_imagem, percentual_comissao)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            dados["usuario_id"],
            dados.get("ocupacao") or None,
            dados.get("especialidade") or None,
            dados.get("identidade") or None,
            dados.get("assinatura_imagem") or None,
            dados.get("percentual_comissao") or 0,
        ),
    )
    return cur.lastrowid


def atualizar(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE profissional SET
            ocupacao = ?, especialidade = ?, identidade = ?, percentual_comissao = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE usuario_id = ? AND ativo = 1
        """,
        (
            dados.get("ocupacao") or None,
            dados.get("especialidade") or None,
            dados.get("identidade") or None,
            dados.get("percentual_comissao") or 0,
            usuario_id,
        ),
    )


def atualizar_assinatura_imagem(usuario_id: int, caminho: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE profissional
        SET assinatura_imagem = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE usuario_id = ? AND ativo = 1
        """,
        (caminho, usuario_id),
    )
