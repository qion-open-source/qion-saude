import sqlite3


def listar_por_agendamento(agendamento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pr.id, pr.agendamento_id, pr.paciente_id, pr.usuario_id,
               pr.data_atendimento, pr.assinado, pr.assinado_em, pr.criado_em,
               pr.conteudo,
               SUBSTR(pr.conteudo, 1, 500) AS conteudo_resumo,
               pe.nome_completo AS paciente_nome
        FROM prontuarios pr
        JOIN pacientes pa ON pa.id = pr.paciente_id
        JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE pr.agendamento_id = ?
        ORDER BY pr.criado_em ASC
        """,
        (agendamento_id,),
    ).fetchall()


def existe_por_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM prontuarios WHERE agendamento_id = ? LIMIT 1",
            (agendamento_id,),
        ).fetchone()
        is not None
    )


def _clausulas_evolucao_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list, list]:
    # Filtro de status é fixo (só atendimentos concluídos entram na Evolução clínica), mesmo padrão da Galeria.
    clausulas = ["ag.paciente_id = ?", "ag.status = 'concluido'"]
    params: list = [paciente_id]
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(pr.conteudo) LIKE normalize(?) OR sv.codigo LIKE ? OR normalize(sv.descricao) LIKE normalize(?)"
            " OR normalize(prof_pe.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo, termo, termo, termo, termo])
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    return clausulas, params


def contar_evolucao_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    clausulas, params = _clausulas_evolucao_paciente(paciente_id, busca, data_inicio, data_fim)
    row = conn.execute(
        f"""
        SELECT COUNT(DISTINCT ag.id)
        FROM agendamentos ag
        JOIN prontuarios pr ON pr.agendamento_id = ag.id
        JOIN usuarios u ON u.id = ag.usuario_id
        JOIN pessoas prof_pe ON prof_pe.id = u.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u.id
        LEFT JOIN agendamento_servicos ags ON ags.agendamento_id = ag.id
        LEFT JOIN servicos sv ON sv.id = ags.servico_id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()
    return row[0] if row else 0


def listar_evolucao_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
):
    clausulas, params = _clausulas_evolucao_paciente(paciente_id, busca, data_inicio, data_fim)
    return conn.execute(
        f"""
        SELECT DISTINCT ag.id AS agendamento_id, ag.data_hora_inicio, ag.status,
               prof_pe.nome_completo AS profissional_nome,
               prof.especialidade, prof.identidade
        FROM agendamentos ag
        JOIN prontuarios pr ON pr.agendamento_id = ag.id
        JOIN usuarios u ON u.id = ag.usuario_id
        JOIN pessoas prof_pe ON prof_pe.id = u.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u.id
        LEFT JOIN agendamento_servicos ags ON ags.agendamento_id = ag.id
        LEFT JOIN servicos sv ON sv.id = ags.servico_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY ag.data_hora_inicio DESC, ag.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def remover_prontuario(prontuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM prontuarios WHERE id = ?", (prontuario_id,))


def limpar_assinatura(prontuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE prontuarios SET
            assinado = 0,
            assinado_em = NULL,
            assinado_por = NULL,
            hash_assinatura = NULL,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (prontuario_id,),
    )


def limpar_assinaturas_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE prontuarios SET
            assinado = 0,
            assinado_em = NULL,
            assinado_por = NULL,
            hash_assinatura = NULL,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE agendamento_id = ?
        """,
        (agendamento_id,),
    )


def buscar_por_id(prontuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pr.id, pr.agendamento_id, pr.paciente_id, pr.usuario_id,
               pr.conteudo, pr.data_atendimento, pr.hora_inicio, pr.hora_fim,
               pr.assinado, pr.assinado_em, pr.assinado_por, pr.hash_assinatura,
               pr.criado_em, pr.atualizado_em,
               pe.nome_completo AS paciente_nome
        FROM prontuarios pr
        JOIN pacientes pa ON pa.id = pr.paciente_id
        JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE pr.id = ?
        """,
        (prontuario_id,),
    ).fetchone()


def criar_prontuario(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO prontuarios
            (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            dados["agendamento_id"],
            dados["paciente_id"],
            dados["usuario_id"],
            dados.get("conteudo", ""),
            dados["data_atendimento"],
        ),
    )
    return cur.lastrowid


def atualizar_conteudo(prontuario_id: int, conteudo: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE prontuarios SET conteudo = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (conteudo, prontuario_id),
    )


def assinar(
    prontuario_id: int,
    usuario_id: int,
    hash_assinatura: str,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """
        UPDATE prontuarios SET
            assinado = 1,
            assinado_em = CURRENT_TIMESTAMP,
            assinado_por = ?,
            hash_assinatura = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (usuario_id, hash_assinatura, prontuario_id),
    )


def contar_modelos(conn: sqlite3.Connection, busca: str | None = None) -> int:
    if busca:
        termo = f"%{busca}%"
        row = conn.execute(
            "SELECT COUNT(*) FROM prontuario_modelos WHERE normalize(titulo) LIKE normalize(?) "
            "OR normalize(descricao) LIKE normalize(?)",
            (termo, termo),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) FROM prontuario_modelos").fetchone()
    return row[0] if row else 0


def listar_modelos_paginado(
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    if busca:
        termo = f"%{busca}%"
        return conn.execute(
            """SELECT id, titulo, descricao, ativo FROM prontuario_modelos
               WHERE normalize(titulo) LIKE normalize(?) OR normalize(descricao) LIKE normalize(?)
               ORDER BY titulo, id DESC LIMIT ? OFFSET ?""",
            (termo, termo, limit, offset),
        ).fetchall()
    return conn.execute(
        """SELECT id, titulo, descricao, ativo FROM prontuario_modelos
           ORDER BY titulo, id DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()


def buscar_modelos_por_texto(q: str, conn: sqlite3.Connection):
    termo = f"%{q}%"
    return conn.execute(
        """SELECT id, titulo, descricao FROM prontuario_modelos
           WHERE ativo = 1 AND (normalize(titulo) LIKE normalize(?) OR normalize(descricao) LIKE normalize(?))
           ORDER BY titulo LIMIT 20""",
        (termo, termo),
    ).fetchall()


def buscar_modelo_por_id(modelo_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, titulo, descricao, conteudo, ativo FROM prontuario_modelos WHERE id = ?",
        (modelo_id,),
    ).fetchone()


def criar_modelo(titulo: str, descricao: str, conteudo: str, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "INSERT INTO prontuario_modelos (titulo, descricao, conteudo) VALUES (?, ?, ?)",
        (titulo, descricao, conteudo),
    )
    return cur.lastrowid


def atualizar_modelo(
    modelo_id: int,
    titulo: str,
    descricao: str,
    conteudo: str,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """UPDATE prontuario_modelos
           SET titulo = ?, descricao = ?, conteudo = ?, atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (titulo, descricao, conteudo, modelo_id),
    )


def definir_ativo_modelo(modelo_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    conn.execute(
        """UPDATE prontuario_modelos
           SET ativo = ?, atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (1 if ativo else 0, modelo_id),
    )


def buscar_modelos_por_titulos_normalizados(titulos: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    resultado: dict[str, dict] = {}
    for titulo in titulos:
        row = conn.execute(
            "SELECT id, ativo FROM prontuario_modelos WHERE normalize(titulo) = normalize(?)",
            (titulo,),
        ).fetchone()
        if row:
            resultado[titulo] = {"id": row["id"], "ativo": row["ativo"]}
    return resultado


def upsert_modelo(dados: dict, conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT id FROM prontuario_modelos WHERE normalize(titulo) = normalize(?)",
        (dados["titulo"],),
    ).fetchone()
    if row:
        atualizar_modelo(row["id"], dados["titulo"], dados.get("descricao", ""), dados["conteudo"], conn)
    else:
        criar_modelo(dados["titulo"], dados.get("descricao", ""), dados["conteudo"], conn)
