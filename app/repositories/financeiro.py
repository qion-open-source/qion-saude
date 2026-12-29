import sqlite3

from app.repositories import _categorias

# ----------------------------------------------------------------------------
# Agendamento (leitura mínima para o fluxo financeiro)
# ----------------------------------------------------------------------------


def buscar_agendamento_basico(agendamento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, tipo, status, operadora_id, usuario_id, paciente_id FROM agendamentos WHERE id = ?",
        (agendamento_id,),
    ).fetchone()


# ----------------------------------------------------------------------------
# Operadoras
# ----------------------------------------------------------------------------

_SELECT_OPERADORA = "SELECT id, nome, ativo, criado_em, atualizado_em FROM operadoras"


def _filtros_operadoras(busca: str | None, apenas_ativos: bool) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativos:
        filtros.append("ativo = 1")
    if busca:
        termo = f"%{busca}%"
        filtros.append("normalize(nome) LIKE normalize(?)")
        params.append(termo)
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_operadoras(conn: sqlite3.Connection, busca: str | None = None, apenas_ativos: bool = False) -> int:
    where, params = _filtros_operadoras(busca, apenas_ativos)
    return conn.execute(f"SELECT COUNT(*) FROM operadoras {where}", params).fetchone()[0]


def listar_operadoras(
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
    apenas_ativos: bool = False,
):
    where, params = _filtros_operadoras(busca, apenas_ativos)
    return conn.execute(
        f"{_SELECT_OPERADORA} {where} ORDER BY nome, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def buscar_operadora_por_id(operadora_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_OPERADORA} WHERE id = ?", (operadora_id,)).fetchone()


def buscar_operadora_por_nome(nome: str, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM operadoras WHERE nome = ?", (nome,)).fetchone()


def buscar_operadora_por_nome_normalizado(nome: str, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM operadoras WHERE normalize(nome) = normalize(?)", (nome,)).fetchone()


def criar_operadora(nome: str, conn: sqlite3.Connection) -> int:
    cur = conn.execute("INSERT INTO operadoras (nome) VALUES (?)", (nome,))
    return cur.lastrowid


def atualizar_operadora(operadora_id: int, nome: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE operadoras SET nome = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (nome, operadora_id),
    )


def ativar_operadora(operadora_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE operadoras SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (operadora_id,),
    )


def desativar_operadora(operadora_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE operadoras SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (operadora_id,),
    )


# ----------------------------------------------------------------------------
# Categorias financeiras
# ----------------------------------------------------------------------------

_SELECT_CATEGORIA = "SELECT id, nome, tipo, sistema, ativo, criado_em, atualizado_em FROM categorias_financeiras"


def _filtros_categorias(busca: str | None, tipo: str | None, apenas_ativos: bool) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativos:
        filtros.append("ativo = 1")
    if tipo:
        filtros.append("tipo IN (?, 'ambos')")
        params.append(tipo)
    if busca:
        termo = f"%{busca}%"
        filtros.append("normalize(nome) LIKE normalize(?)")
        params.append(termo)
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_categorias(
    conn: sqlite3.Connection, busca: str | None = None, tipo: str | None = None, apenas_ativos: bool = False
) -> int:
    where, params = _filtros_categorias(busca, tipo, apenas_ativos)
    return conn.execute(f"SELECT COUNT(*) FROM categorias_financeiras {where}", params).fetchone()[0]


def listar_categorias(
    conn: sqlite3.Connection,
    busca: str | None = None,
    tipo: str | None = None,
    offset: int = 0,
    limit: int = 10,
    apenas_ativos: bool = False,
):
    where, params = _filtros_categorias(busca, tipo, apenas_ativos)
    return _categorias.listar_paginado(_SELECT_CATEGORIA, where, params, conn, offset, limit)


def buscar_categoria_por_id(categoria_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_CATEGORIA} WHERE id = ?", (categoria_id,)).fetchone()


def buscar_categoria_por_nome(nome: str, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM categorias_financeiras WHERE nome = ?", (nome,)).fetchone()


def buscar_categorias_por_nomes_normalizados(nomes: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    resultado: dict[str, dict] = {}
    for nome in nomes:
        row = conn.execute(
            "SELECT id, ativo, sistema FROM categorias_financeiras WHERE normalize(nome) = normalize(?)",
            (nome,),
        ).fetchone()
        if row:
            resultado[nome] = {"id": row["id"], "ativo": row["ativo"], "sistema": row["sistema"]}
    return resultado


def criar_categoria(nome: str, tipo: str, conn: sqlite3.Connection) -> int:
    cur = conn.execute("INSERT INTO categorias_financeiras (nome, tipo, sistema) VALUES (?, ?, 0)", (nome, tipo))
    return cur.lastrowid


def atualizar_categoria(categoria_id: int, nome: str, tipo: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE categorias_financeiras SET nome = ?, tipo = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (nome, tipo, categoria_id),
    )


def ativar_categoria(categoria_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE categorias_financeiras SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (categoria_id,),
    )


def desativar_categoria(categoria_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE categorias_financeiras SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (categoria_id,),
    )


# ----------------------------------------------------------------------------
# Transações financeiras
# ----------------------------------------------------------------------------

_SELECT_TRANSACAO = """
    SELECT t.id, t.tipo, t.categoria_id, c.nome AS categoria_nome, t.operadora_id,
           o.nome AS operadora_nome, t.pessoa_id, p.nome_completo AS pessoa_nome,
           t.usuario_id, t.transacao_origem_id, t.criado_por, t.descricao, t.valor,
           t.data_vencimento, t.data_pagamento, t.forma_pagamento, t.parcela_numero,
           t.parcela_total, t.grupo_parcela, t.status, t.criado_em, t.atualizado_em,
           t.gateway_nome, t.gateway_cobranca_id, t.gateway_link_pagamento,
           t.gateway_link_token, t.gateway_status_bruto, t.emissor_tipo
    FROM transacoes_financeiras t
    JOIN categorias_financeiras c ON c.id = t.categoria_id
    LEFT JOIN operadoras o ON o.id = t.operadora_id
    LEFT JOIN pessoas p ON p.id = t.pessoa_id
"""


def _filtros_transacoes(
    tipo: str | None,
    status: str | None,
    categoria_id: int | None,
    data_inicio: str | None,
    data_fim: str | None,
    busca: str | None,
) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if tipo:
        filtros.append("t.tipo = ?")
        params.append(tipo)
    if status:
        filtros.append("t.status = ?")
        params.append(status)
    if categoria_id:
        filtros.append("t.categoria_id = ?")
        params.append(categoria_id)
    if data_inicio:
        filtros.append("t.data_vencimento >= ?")
        params.append(data_inicio)
    if data_fim:
        filtros.append("t.data_vencimento <= ?")
        params.append(data_fim)
    if busca:
        termo = f"%{busca}%"
        filtros.append("normalize(t.descricao) LIKE normalize(?)")
        params.append(termo)
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_transacoes(
    conn: sqlite3.Connection,
    tipo: str | None = None,
    status: str | None = None,
    categoria_id: int | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    busca: str | None = None,
) -> int:
    where, params = _filtros_transacoes(tipo, status, categoria_id, data_inicio, data_fim, busca)
    return conn.execute(f"SELECT COUNT(*) FROM transacoes_financeiras t {where}", params).fetchone()[0]


def listar_transacoes(
    conn: sqlite3.Connection,
    tipo: str | None = None,
    status: str | None = None,
    categoria_id: int | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    where, params = _filtros_transacoes(tipo, status, categoria_id, data_inicio, data_fim, busca)
    return conn.execute(
        f"{_SELECT_TRANSACAO} {where} ORDER BY t.data_vencimento DESC, t.id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()


def buscar_transacao_por_id(transacao_id: int, conn: sqlite3.Connection):
    return conn.execute(f"{_SELECT_TRANSACAO} WHERE t.id = ?", (transacao_id,)).fetchone()


def criar_transacao(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO transacoes_financeiras
            (tipo, categoria_id, operadora_id, pessoa_id, usuario_id, transacao_origem_id,
             criado_por, descricao, valor, data_vencimento, data_pagamento, forma_pagamento,
             parcela_numero, parcela_total, grupo_parcela, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["tipo"],
            dados["categoria_id"],
            dados.get("operadora_id"),
            dados.get("pessoa_id"),
            dados.get("usuario_id"),
            dados.get("transacao_origem_id"),
            dados.get("criado_por"),
            dados["descricao"],
            dados["valor"],
            dados["data_vencimento"],
            dados.get("data_pagamento"),
            dados.get("forma_pagamento"),
            dados.get("parcela_numero"),
            dados.get("parcela_total"),
            dados.get("grupo_parcela"),
            dados.get("status", "pendente"),
        ),
    )
    return cur.lastrowid


def atualizar_transacao(transacao_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE transacoes_financeiras SET
            categoria_id = ?, pessoa_id = ?, descricao = ?, valor = ?,
            data_vencimento = ?, forma_pagamento = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["categoria_id"],
            dados.get("pessoa_id"),
            dados["descricao"],
            dados["valor"],
            dados["data_vencimento"],
            dados.get("forma_pagamento"),
            transacao_id,
        ),
    )


def dar_baixa(transacao_id: int, data_pagamento: str, forma_pagamento: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE transacoes_financeiras SET
            status = 'pago', data_pagamento = ?,
            forma_pagamento = COALESCE(?, forma_pagamento),
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (data_pagamento, forma_pagamento, transacao_id),
    )


def estornar(transacao_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE transacoes_financeiras SET
            status = 'pendente', data_pagamento = NULL, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (transacao_id,),
    )


def cancelar(transacao_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE transacoes_financeiras SET status = 'cancelado', atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (transacao_id,),
    )


def listar_parcelas_futuras(grupo_parcela: str, parcela_numero: int, conn: sqlite3.Connection):
    return conn.execute(
        f"""{_SELECT_TRANSACAO} WHERE t.grupo_parcela = ? AND t.parcela_numero > ?
        AND t.status != 'cancelado' ORDER BY t.parcela_numero""",
        (grupo_parcela, parcela_numero),
    ).fetchall()


# ----------------------------------------------------------------------------
# Vínculo transação ↔ agendamentos (D2)
# ----------------------------------------------------------------------------


def vincular_agendamento(transacao_id: int, agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO transacao_agendamentos (transacao_id, agendamento_id) VALUES (?, ?)",
        (transacao_id, agendamento_id),
    )


def buscar_transacao_ativa_por_agendamento(agendamento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT t.id, t.status FROM transacao_agendamentos ta
        JOIN transacoes_financeiras t ON t.id = ta.transacao_id
        WHERE ta.agendamento_id = ? AND t.status != 'cancelado'
        """,
        (agendamento_id,),
    ).fetchone()


def listar_agendamentos_da_transacao(transacao_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT ta.agendamento_id, a.usuario_id,
               COALESCE((SELECT SUM(quantidade * valor_unitario) FROM agendamento_servicos
                         WHERE agendamento_id = a.id), 0) AS valor_servicos
        FROM transacao_agendamentos ta
        JOIN agendamentos a ON a.id = ta.agendamento_id
        WHERE ta.transacao_id = ?
        """,
        (transacao_id,),
    ).fetchall()


def contar_nao_concluidos_da_transacao(transacao_id: int, conn: sqlite3.Connection) -> int:
    return conn.execute(
        """
        SELECT COUNT(*) FROM transacao_agendamentos ta
        JOIN agendamentos a ON a.id = ta.agendamento_id
        WHERE ta.transacao_id = ? AND a.status != 'concluido'
        """,
        (transacao_id,),
    ).fetchone()[0]


def listar_agendamentos_elegiveis_lote(
    operadora_id: int,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
    excluir_ids: list[int] | None = None,
):
    filtros = [
        "a.operadora_id = ?",
        "a.tipo = 'atendimento'",
        "a.status = 'concluido'",
        """NOT EXISTS (
            SELECT 1 FROM transacao_agendamentos ta
            JOIN transacoes_financeiras t ON t.id = ta.transacao_id
            WHERE ta.agendamento_id = a.id AND t.status != 'cancelado'
        )""",
    ]
    params: list = [operadora_id]
    if data_inicio:
        filtros.append("date(a.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        filtros.append("date(a.data_hora_inicio) <= ?")
        params.append(data_fim)
    if excluir_ids:
        placeholders = ",".join("?" * len(excluir_ids))
        filtros.append(f"a.id NOT IN ({placeholders})")
        params.extend(excluir_ids)
    where = " AND ".join(filtros)
    return conn.execute(
        f"""
        SELECT a.id, a.data_hora_inicio, a.paciente_id, pe.nome_completo AS paciente_nome,
               a.usuario_id, pu.nome_completo AS profissional_nome,
               COALESCE((SELECT SUM(quantidade * valor_unitario) FROM agendamento_servicos
                         WHERE agendamento_id = a.id), 0) AS valor_servicos
        FROM agendamentos a
        JOIN pacientes pac ON pac.id = a.paciente_id
        JOIN pessoas pe ON pe.id = pac.pessoa_id
        JOIN usuarios u ON u.id = a.usuario_id
        JOIN pessoas pu ON pu.id = u.pessoa_id
        WHERE {where}
        ORDER BY a.data_hora_inicio
        """,
        params,
    ).fetchall()


def somar_valor_servicos_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(quantidade * valor_unitario), 0) FROM agendamento_servicos WHERE agendamento_id = ?",
        (agendamento_id,),
    ).fetchone()
    return row[0]


def somar_valor_catalogo_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> float:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(ags.quantidade * s.valor_unitario), 0)
        FROM agendamento_servicos ags
        JOIN servicos s ON s.id = ags.servico_id
        WHERE ags.agendamento_id = ?
        """,
        (agendamento_id,),
    ).fetchone()
    return row[0]


def resolver_pessoa_pagadora(agendamento_id: int, conn: sqlite3.Connection):
    row = conn.execute(
        """
        SELECT pe.id
        FROM paciente_responsaveis pr
        JOIN pessoas pe ON pe.id = pr.pessoa_id
        JOIN agendamentos a ON a.paciente_id = pr.paciente_id
        WHERE a.id = ? AND pr.principal = 1 AND pr.ativo = 1
        """,
        (agendamento_id,),
    ).fetchone()
    if row:
        return row["id"]
    row = conn.execute(
        """
        SELECT pac.pessoa_id AS id
        FROM agendamentos a
        JOIN pacientes pac ON pac.id = a.paciente_id
        WHERE a.id = ?
        """,
        (agendamento_id,),
    ).fetchone()
    return row["id"] if row else None


# ----------------------------------------------------------------------------
# Comissões
# ----------------------------------------------------------------------------


def buscar_percentuais_comissao(usuario_ids: list[int], conn: sqlite3.Connection) -> dict[int, float]:
    if not usuario_ids:
        return {}
    placeholders = ",".join("?" * len(usuario_ids))
    rows = conn.execute(
        f"SELECT usuario_id, percentual_comissao FROM profissional WHERE usuario_id IN ({placeholders})",
        usuario_ids,
    ).fetchall()
    return {row["usuario_id"]: row["percentual_comissao"] for row in rows}


def buscar_nome_usuario(usuario_id: int, conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT pe.nome_completo FROM usuarios u JOIN pessoas pe ON pe.id = u.pessoa_id WHERE u.id = ?",
        (usuario_id,),
    ).fetchone()
    return row["nome_completo"] if row else None


def buscar_comissoes_derivadas(transacao_id: int, conn: sqlite3.Connection):
    return conn.execute(
        f"{_SELECT_TRANSACAO} WHERE t.transacao_origem_id = ? AND t.status != 'cancelado'",
        (transacao_id,),
    ).fetchall()


def cancelar_comissoes_pendentes_derivadas(transacao_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE transacoes_financeiras SET status = 'cancelado', atualizado_em = CURRENT_TIMESTAMP
        WHERE transacao_origem_id = ? AND status = 'pendente'
        """,
        (transacao_id,),
    )


_CATEGORIA_COMISSOES = "SELECT id FROM categorias_financeiras WHERE nome = 'Comissões' AND sistema = 1"


def buscar_categoria_comissoes_id(conn: sqlite3.Connection) -> int:
    row = conn.execute(_CATEGORIA_COMISSOES).fetchone()
    return row["id"]


_CATEGORIA_ATENDIMENTOS = "SELECT id FROM categorias_financeiras WHERE nome = 'Atendimentos' AND sistema = 1"


def buscar_categoria_atendimentos_id(conn: sqlite3.Connection) -> int:
    row = conn.execute(_CATEGORIA_ATENDIMENTOS).fetchone()
    return row["id"]


def listar_comissoes_pendentes_agrupadas(conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT t.usuario_id, pe.nome_completo AS profissional_nome,
               COUNT(*) AS quantidade, SUM(t.valor) AS total
        FROM transacoes_financeiras t
        JOIN usuarios u ON u.id = t.usuario_id
        JOIN pessoas pe ON pe.id = u.pessoa_id
        JOIN categorias_financeiras c ON c.id = t.categoria_id
        WHERE c.nome = 'Comissões' AND t.status = 'pendente'
        GROUP BY t.usuario_id, pe.nome_completo
        ORDER BY pe.nome_completo
        """,
    ).fetchall()


def listar_comissoes_pendentes_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        f"""{_SELECT_TRANSACAO}
        JOIN categorias_financeiras cc ON cc.id = t.categoria_id
        WHERE cc.nome = 'Comissões' AND t.usuario_id = ? AND t.status = 'pendente'
        ORDER BY t.data_vencimento
        """,
        (usuario_id,),
    ).fetchall()


def contar_comissoes_usuario(conn: sqlite3.Connection, usuario_id: int, status: str | None = None) -> int:
    filtros = ["cc.nome = 'Comissões'", "t.usuario_id = ?"]
    params: list = [usuario_id]
    if status:
        filtros.append("t.status = ?")
        params.append(status)
    where = " AND ".join(filtros)
    return conn.execute(
        f"""
        SELECT COUNT(*) FROM transacoes_financeiras t
        JOIN categorias_financeiras cc ON cc.id = t.categoria_id
        WHERE {where}
        """,
        params,
    ).fetchone()[0]


def listar_comissoes_usuario(
    conn: sqlite3.Connection,
    usuario_id: int,
    status: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    filtros = ["cc.nome = 'Comissões'", "t.usuario_id = ?"]
    params: list = [usuario_id]
    if status:
        filtros.append("t.status = ?")
        params.append(status)
    where = " AND ".join(filtros)
    return conn.execute(
        f"""{_SELECT_TRANSACAO}
        JOIN categorias_financeiras cc ON cc.id = t.categoria_id
        WHERE {where}
        ORDER BY t.data_vencimento DESC, t.id DESC LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


# ----------------------------------------------------------------------------
# Painel
# ----------------------------------------------------------------------------


def somar_pendentes_por_tipo(
    tipo: str, data_inicio: str | None, data_fim: str | None, conn: sqlite3.Connection
) -> float:
    filtros = ["tipo = ?", "status = 'pendente'"]
    params: list = [tipo]
    if data_inicio:
        filtros.append("data_vencimento >= ?")
        params.append(data_inicio)
    if data_fim:
        filtros.append("data_vencimento <= ?")
        params.append(data_fim)
    where = " AND ".join(filtros)
    row = conn.execute(f"SELECT COALESCE(SUM(valor), 0) FROM transacoes_financeiras WHERE {where}", params).fetchone()
    return row[0]


def listar_vencimentos_dia(tipo: str, hoje: str, conn: sqlite3.Connection):
    return conn.execute(
        f"""{_SELECT_TRANSACAO}
        WHERE t.tipo = ? AND t.status = 'pendente' AND t.data_vencimento <= ?
        ORDER BY t.data_vencimento
        """,
        (tipo, hoje),
    ).fetchall()
