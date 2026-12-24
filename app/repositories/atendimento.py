import json
import logging
import sqlite3

from app.repositories import mensageria as repo_msg
from app.utils import agora as _agora
from app.whatsapp.finalidades import montar_componentes_finalidade

_log = logging.getLogger(__name__)


def listar_agendamentos(
    usuario_id: int | None,
    data_inicio: str,
    data_fim: str,
    conn: sqlite3.Connection,
):
    clausulas = ["ag.data_hora_inicio >= ?", "ag.data_hora_inicio <= ?"]
    params: list = [data_inicio, data_fim]
    if usuario_id is not None:
        clausulas.append("ag.usuario_id = ?")
        params.append(usuario_id)
    return conn.execute(
        f"""
        SELECT ag.id, ag.usuario_id, ag.paciente_id, ag.tipo,
               ag.data_hora_inicio, ag.data_hora_fim,
               ag.observacoes, ag.status,
               pe.nome_completo AS paciente_nome
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY ag.data_hora_inicio DESC
        """,
        params,
    ).fetchall()


def _filtros_relatorio(
    usuario_id: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list[str], list]:
    clausulas = [
        "ag.status = 'concluido'",
        "ag.tipo = 'atendimento'",
    ]
    params: list = []
    if usuario_id is not None:
        clausulas.append("ag.usuario_id = ?")
        params.append(usuario_id)
    if busca:
        clausulas.append("normalize(pe.nome_completo) LIKE normalize(?)")
        params.append(f"%{busca}%")
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    return clausulas, params


def contar_relatorio(
    usuario_id: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    clausulas, params = _filtros_relatorio(usuario_id, busca, data_inicio, data_fim)
    return conn.execute(
        f"""
        SELECT COUNT(*)
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()[0]


def listar_relatorio_paginado(
    usuario_id: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
):
    clausulas, params = _filtros_relatorio(usuario_id, busca, data_inicio, data_fim)
    return conn.execute(
        f"""
        SELECT ag.id, ag.data_hora_inicio, ag.data_hora_fim,
               pe.nome_completo AS paciente_nome
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY ag.data_hora_inicio DESC, ag.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def buscar_agendamento_por_id(agendamento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT ag.id, ag.usuario_id, ag.paciente_id, ag.tipo,
               ag.data_hora_inicio, ag.data_hora_fim,
               ag.observacoes, ag.status, ag.criado_em,
               ag.operadora_id, op.nome AS operadora_nome,
               pe.nome_completo AS paciente_nome,
               pe.telefone AS paciente_telefone,
               pe.id AS pessoa_id,
               pa.codigo AS paciente_codigo,
               pe_prof.nome_completo AS profissional_nome,
               prof.identidade AS profissional_identidade
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas pe ON pe.id = pa.pessoa_id
        JOIN usuarios u_prof ON u_prof.id = ag.usuario_id
        JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        LEFT JOIN operadoras op ON op.id = ag.operadora_id
        WHERE ag.id = ?
        """,
        (agendamento_id,),
    ).fetchone()


def criar_agendamento(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, observacoes, operadora_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["usuario_id"],
            dados.get("paciente_id"),
            dados.get("tipo", "atendimento"),
            dados["data_hora_inicio"],
            dados["data_hora_fim"],
            dados.get("observacoes"),
            dados.get("operadora_id"),
        ),
    )
    return cur.lastrowid


def atualizar_agendamento(agendamento_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE agendamentos SET
            data_hora_inicio = ?, data_hora_fim = ?, observacoes = ?, operadora_id = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["data_hora_inicio"],
            dados["data_hora_fim"],
            dados.get("observacoes"),
            dados.get("operadora_id"),
            agendamento_id,
        ),
    )


def atualizar_tipo_e_paciente(
    agendamento_id: int,
    tipo: str,
    paciente_id: int | None,
    observacoes: str | None,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """
        UPDATE agendamentos
        SET tipo = ?, paciente_id = ?, observacoes = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (tipo, paciente_id, observacoes, agendamento_id),
    )


def atualizar_status(agendamento_id: int, status: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE agendamentos SET status = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (status, agendamento_id),
    )


def contar_servicos(agendamento_id: int, conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM agendamento_servicos WHERE agendamento_id = ?",
        (agendamento_id,),
    ).fetchone()
    return row[0] if row else 0


def listar_servicos_agendamento(agendamento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT ags.id, ags.servico_id, ags.quantidade, ags.valor_unitario,
               sv.codigo, sv.descricao
        FROM agendamento_servicos ags
        JOIN servicos sv ON sv.id = ags.servico_id
        WHERE ags.agendamento_id = ?
        """,
        (agendamento_id,),
    ).fetchall()


def adicionar_servico(
    agendamento_id: int,
    servico_id: int,
    quantidade: int,
    valor: float,
    conn: sqlite3.Connection,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO agendamento_servicos
            (agendamento_id, servico_id, quantidade, valor_unitario)
        VALUES (?, ?, ?, ?)
        """,
        (agendamento_id, servico_id, quantidade, valor),
    )
    return cur.lastrowid


def upsert_servico_agendamento(
    agendamento_id: int,
    servico_id: int,
    quantidade: int,
    valor: float,
    conn: sqlite3.Connection,
) -> None:
    """Insere o serviço ou, se já existir no agendamento, soma a quantidade.

    SELECT + INSERT/UPDATE: atomicidade garantida pelo BEGIN IMMEDIATE do caller."""
    existente = conn.execute(
        "SELECT id FROM agendamento_servicos WHERE agendamento_id = ? AND servico_id = ?",
        (agendamento_id, servico_id),
    ).fetchone()
    if existente:
        conn.execute(
            "UPDATE agendamento_servicos SET quantidade = quantidade + ? WHERE id = ?",
            (quantidade, existente["id"]),
        )
    else:
        conn.execute(
            """INSERT INTO agendamento_servicos
                   (agendamento_id, servico_id, quantidade, valor_unitario)
               VALUES (?, ?, ?, ?)""",
            (agendamento_id, servico_id, quantidade, valor),
        )


def atualizar_servico_agendamento(
    rel_id: int, agendamento_id: int, quantidade: int, valor: float, conn: sqlite3.Connection
) -> None:
    conn.execute(
        "UPDATE agendamento_servicos SET quantidade = ?, valor_unitario = ? WHERE id = ? AND agendamento_id = ?",
        (quantidade, valor, rel_id, agendamento_id),
    )


def remover_servico(rel_id: int, agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM agendamento_servicos WHERE id = ? AND agendamento_id = ?", (rel_id, agendamento_id))


def remover_todos_servicos(agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "DELETE FROM agendamento_servicos WHERE agendamento_id = ?",
        (agendamento_id,),
    )


def zerar_valores_servicos(agendamento_id: int, conn: sqlite3.Connection) -> None:
    """Zera o valor lançado de todas as linhas de serviço do agendamento.

    Usado na transição particular → convênio: convênio não deve carregar
    preço particular residual."""
    conn.execute(
        "UPDATE agendamento_servicos SET valor_unitario = 0 WHERE agendamento_id = ?",
        (agendamento_id,),
    )


def propagar_valores_catalogo_pendentes(agendamento_id: int, conn: sqlite3.Connection) -> None:
    """Propaga servicos.valor_unitario para linhas de agendamento_servicos ainda
    zeradas (valor_unitario = 0). Usado na transição convênio → particular; não
    sobrescreve linhas com valor já diferente de zero."""
    conn.execute(
        """
        UPDATE agendamento_servicos
        SET valor_unitario = (
            SELECT s.valor_unitario FROM servicos s WHERE s.id = agendamento_servicos.servico_id
        )
        WHERE agendamento_id = ?
          AND valor_unitario = 0
          AND (SELECT s.valor_unitario FROM servicos s WHERE s.id = agendamento_servicos.servico_id) > 0
        """,
        (agendamento_id,),
    )


def verificar_conflito_usuario(
    usuario_id: int,
    inicio: str,
    fim: str,
    excluir_id: int | None,
    conn: sqlite3.Connection,
) -> bool:
    sql = """
        SELECT 1 FROM agendamentos
        WHERE usuario_id = ?
          AND status NOT IN ('cancelado', 'remarcado', 'desmarcado', 'concluido', 'faltou')
          AND data_hora_inicio < ?
          AND data_hora_fim > ?
    """
    params: list = [usuario_id, fim, inicio]
    if excluir_id is not None:
        sql += " AND id != ?"
        params.append(excluir_id)
    return conn.execute(sql, params).fetchone() is not None


def verificar_conflito_paciente(
    paciente_id: int,
    inicio: str,
    fim: str,
    excluir_id: int | None,
    conn: sqlite3.Connection,
) -> bool:
    sql = """
        SELECT 1 FROM agendamentos
        WHERE paciente_id = ?
          AND tipo = 'atendimento'
          AND status NOT IN ('cancelado', 'remarcado', 'desmarcado', 'concluido', 'faltou')
          AND data_hora_inicio < ?
          AND data_hora_fim > ?
    """
    params: list = [paciente_id, fim, inicio]
    if excluir_id is not None:
        sql += " AND id != ?"
        params.append(excluir_id)
    return conn.execute(sql, params).fetchone() is not None


def verificar_horario_trabalho(usuario_id: int, inicio: str, fim: str, conn: sqlite3.Connection) -> bool:
    """Retorna True se o slot está completamente dentro de algum horário de trabalho do usuário.

    Mapeamento: strftime('%w') retorna 0=Dom…6=Sáb; a tabela usa 1=Dom…7=Sáb,
    portanto dia_semana = strftime('%w') + 1.
    """
    hora_ini = inicio[11:16]  # HH:MM
    hora_fim = fim[11:16]
    row = conn.execute(
        """
        SELECT 1 FROM usuario_horarios
        WHERE usuario_id = ?
          AND dia_semana = CAST(strftime('%w', ?) AS INTEGER) + 1
          AND hora_inicio <= ?
          AND hora_fim >= ?
          AND ativo = 1
        """,
        (usuario_id, inicio[:10], hora_ini, hora_fim),
    ).fetchone()
    return row is not None


def buscar_horarios_dia(usuario_id: int, data: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT hora_inicio, hora_fim
        FROM usuario_horarios
        WHERE usuario_id = ?
          AND dia_semana = CAST(strftime('%w', ?) AS INTEGER) + 1
          AND ativo = 1
        """,
        (usuario_id, data),
    ).fetchall()


def buscar_agendamentos_por_data(usuario_id: int, data: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT data_hora_inicio, data_hora_fim
        FROM agendamentos
        WHERE usuario_id = ?
          AND date(data_hora_inicio) = ?
          AND status NOT IN ('cancelado', 'remarcado', 'desmarcado', 'concluido', 'faltou')
        ORDER BY data_hora_inicio
        """,
        (usuario_id, data),
    ).fetchall()


def enfileirar_mensagem(
    usuario_id: int,
    pessoa_id: int,
    numero_destino: str,
    tipo: str,
    agendamento_id: int,
    agendado_para: str | None,
    conn: sqlite3.Connection,
    variaveis: list[str],
) -> bool:
    finalidade = "confirmacao_agendamento" if tipo == "agendamento" else "lembrete_consulta"
    template = repo_msg.buscar_template_por_finalidade(finalidade, conn)
    if template is None:
        _log.warning(
            "[wapp] template para finalidade='%s' não configurado — mensagem não enfileirada",
            finalidade,
        )
        return False
    componentes = montar_componentes_finalidade(template["componentes"], variaveis)
    params = json.dumps(
        {"agendamento_id": agendamento_id, "idioma": template["idioma"] or "pt_BR", "componentes": componentes},
        ensure_ascii=False,
    )
    conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, template_nome, template_params,
             numero_destino, agendado_para, finalidade, status)
        VALUES (?, ?, '', 'template', ?, ?, ?, ?, ?, 'pendente')
        """,
        (
            usuario_id,
            pessoa_id,
            template["nome"],
            params,
            numero_destino,
            agendado_para or _agora().strftime("%Y-%m-%dT%H:%M:%S"),
            finalidade,
        ),
    )
    return True


def listar_agenda_dia(usuario_id: int, data: str, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT ag.id, ag.data_hora_inicio, ag.data_hora_fim, ag.status,
               pe.nome_completo AS paciente_nome, pe.telefone
        FROM agendamentos ag
        LEFT JOIN pacientes pa ON pa.id = ag.paciente_id
        LEFT JOIN pessoas   pe ON pe.id = pa.pessoa_id
        WHERE ag.usuario_id = ?
          AND date(ag.data_hora_inicio) = ?
          AND ag.status NOT IN ('cancelado', 'faltou', 'remarcado')
        ORDER BY ag.data_hora_inicio
        """,
        (usuario_id, data),
    ).fetchall()


def cancelar_mensagens_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE mensagem_fila
        SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP
        WHERE status = 'pendente'
          AND json_extract(template_params, '$.agendamento_id') = ?
        """,
        (agendamento_id,),
    )


def listar_anexos(agendamento_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT id, nome_arquivo_original, mime_type, tamanho_bytes, criado_em, caminho_preview
        FROM agendamento_anexos WHERE agendamento_id = ? ORDER BY criado_em
        """,
        (agendamento_id,),
    ).fetchall()


def mover_anexo(anexo_id: int, agendamento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE agendamento_anexos SET agendamento_id = ? WHERE id = ?", (agendamento_id, anexo_id))


def inserir_anexo(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO agendamento_anexos
            (agendamento_id, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
             caminho_arquivo, mime_type, tamanho_bytes, caminho_preview)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["agendamento_id"],
            dados.get("criado_por"),
            dados["nome_arquivo_original"],
            dados["nome_arquivo_armazenado"],
            dados["caminho_arquivo"],
            dados["mime_type"],
            dados["tamanho_bytes"],
            dados.get("caminho_preview"),
        ),
    )
    return cur.lastrowid


def _clausulas_arquivos_agendamento(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list, list]:
    # Filtro de status é fixo (só atendimentos concluídos entram em Arquivos clínico) — ramo
    # agendamento_anexos do UNION ALL com paciente_anexos (Decisão D3).
    clausulas = ["ag.paciente_id = ?", "ag.status = 'concluido'"]
    params: list = [paciente_id]
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(pe.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo, termo])
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    return clausulas, params


def _clausulas_arquivos_direto(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list, list]:
    # paciente_anexos não tem agendamento nem status — sempre incluído, sem filtro de status (Decisão D3).
    clausulas = ["pa.paciente_id = ?"]
    params: list = [paciente_id]
    if busca:
        clausulas.append("normalize(pe2.nome_completo) LIKE normalize(?)")
        params.append(f"%{busca}%")
    if data_inicio:
        clausulas.append("pa.data_aquisicao >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("pa.data_aquisicao <= ?")
        params.append(data_fim)
    return clausulas, params


_SELECT_ARQUIVOS_AGENDAMENTO = """
    SELECT aa.id AS id, 'agendamento' AS origem, aa.agendamento_id AS agendamento_id,
           aa.nome_arquivo_original, aa.mime_type, aa.tamanho_bytes, aa.caminho_preview,
           ag.data_hora_inicio AS data_referencia, ag.status AS status,
           pe.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade,
           ag.usuario_id AS agendamento_usuario_id
    FROM agendamento_anexos aa
    JOIN agendamentos ag ON ag.id = aa.agendamento_id
    JOIN usuarios u ON u.id = ag.usuario_id
    JOIN pessoas pe ON pe.id = u.pessoa_id
    LEFT JOIN profissional prof ON prof.usuario_id = u.id
    WHERE {clausulas_ag}
"""

_SELECT_ARQUIVOS_DIRETO = """
    SELECT pa.id AS id, 'paciente' AS origem, NULL AS agendamento_id,
           pa.nome_arquivo_original, pa.mime_type, pa.tamanho_bytes, pa.caminho_preview,
           pa.data_aquisicao AS data_referencia, NULL AS status,
           pe2.nome_completo AS profissional_nome, NULL AS profissional_identidade,
           NULL AS agendamento_usuario_id
    FROM paciente_anexos pa
    LEFT JOIN usuarios u2 ON u2.id = pa.criado_por
    LEFT JOIN pessoas pe2 ON pe2.id = u2.pessoa_id
    WHERE {clausulas_pa}
"""


def contar_arquivos_por_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    clausulas_ag, params_ag = _clausulas_arquivos_agendamento(paciente_id, busca, data_inicio, data_fim)
    clausulas_pa, params_pa = _clausulas_arquivos_direto(paciente_id, busca, data_inicio, data_fim)
    row = conn.execute(
        f"""
        SELECT COUNT(*) FROM (
            SELECT aa.id FROM agendamento_anexos aa
            JOIN agendamentos ag ON ag.id = aa.agendamento_id
            JOIN usuarios u ON u.id = ag.usuario_id
            JOIN pessoas pe ON pe.id = u.pessoa_id
            LEFT JOIN profissional prof ON prof.usuario_id = u.id
            WHERE {" AND ".join(clausulas_ag)}
            UNION ALL
            SELECT pa.id FROM paciente_anexos pa
            LEFT JOIN usuarios u2 ON u2.id = pa.criado_por
            LEFT JOIN pessoas pe2 ON pe2.id = u2.pessoa_id
            WHERE {" AND ".join(clausulas_pa)}
        )
        """,
        params_ag + params_pa,
    ).fetchone()
    return row[0] if row else 0


def listar_arquivos_por_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
) -> list:
    clausulas_ag, params_ag = _clausulas_arquivos_agendamento(paciente_id, busca, data_inicio, data_fim)
    clausulas_pa, params_pa = _clausulas_arquivos_direto(paciente_id, busca, data_inicio, data_fim)
    select_ag = _SELECT_ARQUIVOS_AGENDAMENTO.format(clausulas_ag=" AND ".join(clausulas_ag))
    select_pa = _SELECT_ARQUIVOS_DIRETO.format(clausulas_pa=" AND ".join(clausulas_pa))
    return conn.execute(
        f"""
        SELECT * FROM ({select_ag} UNION ALL {select_pa})
        ORDER BY data_referencia DESC, id DESC
        LIMIT ? OFFSET ?
        """,
        params_ag + params_pa + [limit, offset],
    ).fetchall()


def _clausulas_imagens_agendamento(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list, list]:
    # Filtro de status é fixo (só atendimentos concluídos entram na Galeria clínica) — ramo
    # agendamento_anexos do UNION ALL com paciente_anexos (Decisão D3, D5 no diagnóstico original).
    # Itens 1.32 e 3.47: a Galeria mostra imagens, PDFs e vídeos .mp4.
    clausulas = [
        "ag.paciente_id = ?",
        "(aa.mime_type LIKE 'image/%' OR aa.mime_type IN ('application/pdf', 'video/mp4'))",
        "ag.status = 'concluido'",
    ]
    params: list = [paciente_id]
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(pe.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo, termo])
    if data_inicio:
        clausulas.append("date(ag.data_hora_inicio) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(ag.data_hora_inicio) <= ?")
        params.append(data_fim)
    return clausulas, params


def _clausulas_imagens_direto(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list, list]:
    clausulas = [
        "pa.paciente_id = ?",
        "(pa.mime_type LIKE 'image/%' OR pa.mime_type IN ('application/pdf', 'video/mp4'))",
    ]
    params: list = [paciente_id]
    if busca:
        clausulas.append("normalize(pe2.nome_completo) LIKE normalize(?)")
        params.append(f"%{busca}%")
    if data_inicio:
        clausulas.append("pa.data_aquisicao >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("pa.data_aquisicao <= ?")
        params.append(data_fim)
    return clausulas, params


def contar_galeria_por_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    clausulas_ag, params_ag = _clausulas_imagens_agendamento(paciente_id, busca, data_inicio, data_fim)
    clausulas_pa, params_pa = _clausulas_imagens_direto(paciente_id, busca, data_inicio, data_fim)
    row = conn.execute(
        f"""
        SELECT COUNT(*) FROM (
            SELECT aa.id FROM agendamento_anexos aa
            JOIN agendamentos ag ON ag.id = aa.agendamento_id
            JOIN usuarios u ON u.id = ag.usuario_id
            JOIN pessoas pe ON pe.id = u.pessoa_id
            LEFT JOIN profissional prof ON prof.usuario_id = u.id
            WHERE {" AND ".join(clausulas_ag)}
            UNION ALL
            SELECT pa.id FROM paciente_anexos pa
            LEFT JOIN usuarios u2 ON u2.id = pa.criado_por
            LEFT JOIN pessoas pe2 ON pe2.id = u2.pessoa_id
            WHERE {" AND ".join(clausulas_pa)}
        )
        """,
        params_ag + params_pa,
    ).fetchone()
    return row[0] if row else 0


def listar_galeria_por_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
) -> list:
    clausulas_ag, params_ag = _clausulas_imagens_agendamento(paciente_id, busca, data_inicio, data_fim)
    clausulas_pa, params_pa = _clausulas_imagens_direto(paciente_id, busca, data_inicio, data_fim)
    select_ag = _SELECT_ARQUIVOS_AGENDAMENTO.format(clausulas_ag=" AND ".join(clausulas_ag))
    select_pa = _SELECT_ARQUIVOS_DIRETO.format(clausulas_pa=" AND ".join(clausulas_pa))
    return conn.execute(
        f"""
        SELECT * FROM ({select_ag} UNION ALL {select_pa})
        ORDER BY data_referencia DESC, id DESC
        LIMIT ? OFFSET ?
        """,
        params_ag + params_pa + [limit, offset],
    ).fetchall()


def buscar_anexo_por_id(anexo_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, agendamento_id, nome_arquivo_original, nome_arquivo_armazenado,
               caminho_arquivo, mime_type, tamanho_bytes, caminho_preview
        FROM agendamento_anexos WHERE id = ?
        """,
        (anexo_id,),
    ).fetchone()


def remover_anexo(anexo_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM agendamento_anexos WHERE id = ?", (anexo_id,))
