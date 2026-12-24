import sqlite3

_STATUS_VALIDOS = frozenset(
    {
        "agendado",
        "confirmado",
        "em_espera",
        "em_atendimento",
        "concluido",
        "faltou",
        "remarcado",
        "desmarcado",
        "cancelado",
    }
)

_STATUS_ZERADO = {s: 0 for s in _STATUS_VALIDOS}


def paciente_pertence_a_usuario(paciente_id: int, usuario_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM agendamentos WHERE paciente_id = ? AND usuario_id = ? LIMIT 1",
        (paciente_id, usuario_id),
    ).fetchone()
    return row is not None


def pessoa_paciente_pertence_a_usuario(pessoa_id: int, usuario_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM agendamentos ag JOIN pacientes pa ON pa.id = ag.paciente_id "
        "WHERE pa.pessoa_id = ? AND ag.usuario_id = ? LIMIT 1",
        (pessoa_id, usuario_id),
    ).fetchone()
    return row is not None


def contar_por_status(
    usuario_id: int | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> dict[str, int]:
    # clausulas e params são listas paralelas: cada append em clausulas deve ter
    # um append correspondente em params, mantendo a correspondência com os '?'.
    clausulas = ["tipo = 'atendimento'"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("usuario_id = ?")
        params.append(usuario_id)
    if data_inicio:
        clausulas.append("date(data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(data_hora_inicio) <= ?")
        params.append(data_fim)

    rows = conn.execute(
        f"""
        SELECT status, COUNT(*) AS total
        FROM agendamentos
        WHERE {" AND ".join(clausulas)}
        GROUP BY status
        """,
        params,
    ).fetchall()

    contagens = dict(_STATUS_ZERADO)
    for row in rows:
        if row["status"] in contagens:
            contagens[row["status"]] = row["total"]
    return contagens


def contar_lista(
    usuario_id: int | None,
    busca: str | None,
    status_list: list[str],
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
    status_tocado: bool = False,
    busca_profissional: str | None = None,
) -> int:
    clausulas = ["ag.tipo = 'atendimento'"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("ag.usuario_id = ?")
        params.append(usuario_id)
    if busca:
        termo = f"%{busca}%"
        clausulas.append("normalize(pe.nome_completo) LIKE normalize(?)")
        params.append(termo)
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    if status_list:
        placeholders = ",".join("?" * len(status_list))
        clausulas.append(f"ag.status IN ({placeholders})")
        params.extend(status_list)
    elif status_tocado:
        clausulas.append("1=0")
    if busca_profissional:
        termo_prof = f"%{busca_profissional}%"
        clausulas.append(
            "(normalize(pe_prof.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo_prof, termo_prof])

    return conn.execute(
        f"""
        SELECT COUNT(*)
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        LEFT JOIN usuarios u_prof ON u_prof.id = ag.usuario_id
        LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()[0]


def listar_paginado(
    usuario_id: int | None,
    busca: str | None,
    status_list: list[str],
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    status_tocado: bool = False,
    busca_profissional: str | None = None,
):
    clausulas = ["ag.tipo = 'atendimento'"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("ag.usuario_id = ?")
        params.append(usuario_id)
    if busca:
        termo = f"%{busca}%"
        clausulas.append("normalize(pe.nome_completo) LIKE normalize(?)")
        params.append(termo)
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    if status_list:
        placeholders = ",".join("?" * len(status_list))
        clausulas.append(f"ag.status IN ({placeholders})")
        params.extend(status_list)
    elif status_tocado:
        clausulas.append("1=0")
    if busca_profissional:
        termo_prof = f"%{busca_profissional}%"
        clausulas.append(
            "(normalize(pe_prof.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo_prof, termo_prof])

    return conn.execute(
        f"""
        SELECT ag.id, ag.tipo, ag.data_hora_inicio, ag.data_hora_fim, ag.status,
               pe.nome_completo  AS paciente_nome,
               resp.nome_completo AS responsavel_nome,
               pe_prof.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        LEFT JOIN (
            SELECT paciente_id, MIN(pessoa_id) AS pessoa_id
            FROM paciente_responsaveis
            WHERE principal = 1 AND ativo = 1
            GROUP BY paciente_id
        ) pr ON pr.paciente_id = ag.paciente_id
        LEFT JOIN pessoas resp ON resp.id = pr.pessoa_id
        LEFT JOIN usuarios u_prof ON u_prof.id = ag.usuario_id
        LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE {" AND ".join(clausulas)}
        ORDER BY ag.data_hora_inicio DESC, ag.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def _clausulas_agendamentos_paciente(
    paciente_id: int,
    busca: str | None,
    status_list: list[str] | None,
    data_inicio: str | None,
    data_fim: str | None,
    status_tocado: bool = False,
) -> tuple[list, list]:
    clausulas = ["ag.paciente_id = ?"]
    params: list = [paciente_id]
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(ag.observacoes) LIKE normalize(?) OR normalize(pe.nome_completo) LIKE normalize(?) "
            "OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo, termo, termo])
    if status_list:
        placeholders = ",".join("?" * len(status_list))
        clausulas.append(f"ag.status IN ({placeholders})")
        params.extend(status_list)
    elif status_tocado:
        clausulas.append("1=0")
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    return clausulas, params


def contar_por_paciente(
    paciente_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
) -> int:
    clausulas, params = _clausulas_agendamentos_paciente(
        paciente_id, busca, status_list, data_inicio, data_fim, status_tocado
    )
    row = conn.execute(
        f"""
        SELECT COUNT(*)
        FROM agendamentos ag
        JOIN usuarios u ON u.id = ag.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u.id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()
    return row[0] if row else 0


def listar_por_paciente(
    paciente_id: int,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
):
    clausulas, params = _clausulas_agendamentos_paciente(
        paciente_id, busca, status_list, data_inicio, data_fim, status_tocado
    )
    return conn.execute(
        f"""
        SELECT ag.id, ag.data_hora_inicio, ag.data_hora_fim, ag.status, ag.observacoes,
               pe.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade
        FROM agendamentos ag
        JOIN usuarios u ON u.id = ag.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u.id
        WHERE {" AND ".join(clausulas)}
        ORDER BY ag.data_hora_inicio DESC, ag.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()
