import json
import sqlite3

from app.utils import MODIFICADOR_SQLITE_BRASIL, periodo_em_utc
from app.utils import agora as _agora
from app.whatsapp.phone_validator import chave_telefone, variantes_numero

_ORIGENS_DE_PROPOSITO = ("manual", "webhook")
# Item 25.2: o reforço das 8h não recria o lembrete que alguém cancelou na fila; os outros cancelamentos, sim.
MOTIVO_CANCELADA_A_MAO = "Cancelada na fila por um usuário."


def resumo_fila(conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT status, COUNT(*) AS total FROM mensagem_fila GROUP BY status").fetchall()


def buscar_mensagem_por_id(msg_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT mf.*, pe.nome_completo AS pessoa_nome, da.documento_id,
               pe_prof.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade
        FROM mensagem_fila mf
        LEFT JOIN pessoas pe ON pe.id = mf.pessoa_id
        LEFT JOIN documentos_arquivos da ON da.id = mf.doc_arquivo_id
        LEFT JOIN usuarios u_prof ON u_prof.id = mf.usuario_id
        LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE mf.id = ?
        """,
        (msg_id,),
    ).fetchone()


def buscar_mensagem_para_cancelar(msg_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, status, pessoa_id FROM mensagem_fila WHERE id = ?",
        (msg_id,),
    ).fetchone()


def cancelar_mensagem(msg_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP, erro_mensagem = ? "
        "WHERE id = ?",
        (MOTIVO_CANCELADA_A_MAO, msg_id),
    )


def existe_envio_ativo_para_arquivo(doc_arquivo_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM mensagem_fila
        WHERE doc_arquivo_id = ? AND status IN ('pendente', 'processando', 'enviado')
        LIMIT 1
        """,
        (doc_arquivo_id,),
    ).fetchone()
    return row is not None


def enfileirar(dados: dict, usuario_id: int, conn: sqlite3.Connection) -> int:
    agendado_para = dados.get("agendado_para") or _agora().strftime("%Y-%m-%dT%H:%M:%S")

    cursor = conn.execute(
        """
        INSERT INTO mensagem_fila
            (usuario_id, pessoa_id, corpo, tipo, template_nome, template_params,
             numero_destino, agendado_para, doc_arquivo_id, finalidade, bsuid_destino, pede_numero, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendente')
        """,
        (
            usuario_id,
            dados.get("pessoa_id"),
            dados.get("corpo", ""),
            dados.get("tipo", "texto"),
            dados.get("template_nome"),
            json.dumps(dados.get("template_params", {}), ensure_ascii=False),
            dados.get("numero_destino"),
            agendado_para,
            dados.get("doc_arquivo_id"),
            dados.get("finalidade"),
            dados.get("bsuid_destino"),
            int(bool(dados.get("pede_numero"))),
        ),
    )
    return cursor.lastrowid


def listar_templates(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT id, nome, idioma, categoria, status, finalidade, sincronizado_em, componentes
        FROM wapp_templates
        ORDER BY nome ASC
        """
    ).fetchall()


def buscar_template_por_finalidade(finalidade: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, nome, idioma, componentes, finalidade
        FROM wapp_templates
        WHERE finalidade = ? AND status = 'APPROVED'
        LIMIT 1
        """,
        (finalidade,),
    ).fetchone()


def listar_templates_aprovados(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT id, nome, idioma, categoria, finalidade
        FROM wapp_templates
        WHERE status = 'APPROVED'
        ORDER BY nome
        """
    ).fetchall()


# Mesmo nome em mais de um idioma: o idioma pedido, depois pt_BR, depois a ordem alfabética (item 2.4).
def buscar_template_aprovado(nome: str, idioma: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT nome, idioma, componentes, finalidade
        FROM wapp_templates
        WHERE nome = ? AND status = 'APPROVED'
        ORDER BY (idioma = ?) DESC, (idioma = 'pt_BR') DESC, idioma
        LIMIT 1
        """,
        (nome, idioma),
    ).fetchone()


def buscar_template_por_id(template_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, nome, status, componentes, finalidade FROM wapp_templates WHERE id = ?",
        (template_id,),
    ).fetchone()


def atualizar_finalidade_template(
    template_id: int,
    finalidade: str | None,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        "UPDATE wapp_templates SET finalidade = ? WHERE id = ?",
        (finalidade or None, template_id),
    )


def buscar_template_registro(template_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM wapp_templates WHERE id = ?", (template_id,)).fetchone()


def gravar_template_sincronizado(
    template_id_meta: str,
    nome: str,
    idioma: str,
    categoria: str,
    status: str,
    componentes: str,
    wapp_waba_id: str | None,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status,
             componentes, wapp_waba_id, sincronizado_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(nome, idioma)
        DO UPDATE SET
            template_id_meta = excluded.template_id_meta,
            categoria        = excluded.categoria,
            status           = excluded.status,
            componentes      = excluded.componentes,
            wapp_waba_id     = excluded.wapp_waba_id,
            sincronizado_em  = CURRENT_TIMESTAMP
        """,
        (template_id_meta, nome, idioma, categoria, status, componentes, wapp_waba_id),
    )


def listar_templates_sem_finalidade(conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT * FROM wapp_templates WHERE finalidade IS NULL ORDER BY id").fetchall()


def listar_templates_com_finalidade(conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT * FROM wapp_templates WHERE finalidade IS NOT NULL ORDER BY id").fetchall()


def excluir_template(template_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM wapp_templates WHERE id = ?", (template_id,))


def listar_pendentes_da_finalidade_com_template(nome: str, finalidade: str, conn: sqlite3.Connection) -> list:
    return conn.execute(
        "SELECT id FROM mensagem_fila WHERE template_nome = ? AND finalidade = ? AND status = 'pendente' "
        "AND wamid IS NULL ORDER BY id",
        (nome, finalidade),
    ).fetchall()


def cancelar_mensagem_com_motivo(msg_id: int, motivo: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP, erro_mensagem = ? "
        "WHERE id = ? AND status = 'pendente'",
        (motivo, msg_id),
    )


def listar_pendentes_com_numero_da_pessoa(pessoa_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        "SELECT id, numero_destino FROM mensagem_fila WHERE pessoa_id = ? AND status = 'pendente' AND wamid IS NULL "
        "AND numero_destino IS NOT NULL AND finalidade IS NOT 'mensagem_resposta' ORDER BY id",
        (pessoa_id,),
    ).fetchall()


def trocar_numero_da_pendente(msg_id: int, numero: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET numero_destino = ? WHERE id = ? AND status = 'pendente'",
        (numero, msg_id),
    )


def existe_mensagem_pendente_com_template(nome: str, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM mensagem_fila WHERE template_nome = ? AND status IN ('pendente', 'processando') LIMIT 1",
        (nome,),
    ).fetchone()
    return row is not None


def contar_templates(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM wapp_templates").fetchone()[0]


def _filtros_fila(
    busca: str | None,
    status_list: list,
    data_inicio: str | None,
    data_fim: str | None,
    pessoa_id: int | None,
    status_tocado: bool = False,
    busca_profissional: str | None = None,
) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(pe.nome_completo) LIKE normalize(?) OR normalize(mf.corpo) LIKE normalize(?) "
            "OR normalize(mf.template_nome) LIKE normalize(?))"
        )
        params.extend([termo, termo, termo])
    if status_list:
        placeholders = ",".join("?" * len(status_list))
        clausulas.append(f"mf.status IN ({placeholders})")
        params.extend(status_list)
    elif status_tocado:
        clausulas.append("1=0")
    if data_inicio or data_fim:
        col = "COALESCE(datetime(mf.enviado_em, ?), mf.agendado_para)"
        if data_inicio:
            clausulas.append(f"{col} >= ?")
            params.extend([MODIFICADOR_SQLITE_BRASIL, data_inicio])
        if data_fim:
            clausulas.append(f"{col} <= ?")
            params.extend([MODIFICADOR_SQLITE_BRASIL, data_fim + "T23:59:59" if "T" not in data_fim else data_fim])
    if pessoa_id:
        clausulas.append("mf.pessoa_id = ?")
        params.append(pessoa_id)
    if busca_profissional:
        termo_prof = f"%{busca_profissional}%"
        clausulas.append(
            "(normalize(pe_prof.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo_prof, termo_prof])
    return clausulas, params


def contar_fila(
    busca: str | None,
    status_list: list,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
    pessoa_id: int | None = None,
    status_tocado: bool = False,
    busca_profissional: str | None = None,
) -> int:
    clausulas, params = _filtros_fila(
        busca,
        status_list,
        data_inicio,
        data_fim,
        pessoa_id,
        status_tocado,
        busca_profissional,
    )
    row = conn.execute(
        f"""
        SELECT COUNT(*) FROM mensagem_fila mf
        LEFT JOIN pessoas pe ON pe.id = mf.pessoa_id
        LEFT JOIN usuarios u_prof ON u_prof.id = mf.usuario_id
        LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()
    return row[0]


def listar_fila_paginada(
    busca: str | None,
    status_list: list,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    pessoa_id: int | None = None,
    status_tocado: bool = False,
    busca_profissional: str | None = None,
) -> list:
    clausulas, params = _filtros_fila(
        busca,
        status_list,
        data_inicio,
        data_fim,
        pessoa_id,
        status_tocado,
        busca_profissional,
    )
    params.extend([limit, offset])
    return conn.execute(
        f"""
        SELECT mf.id, mf.pessoa_id, pe.nome_completo AS pessoa_nome, mf.tipo,
               mf.template_nome, mf.numero_destino, mf.status, mf.wamid,
               mf.tentativas, mf.agendado_para, mf.enviado_em, mf.erro_mensagem, mf.criado_em,
               mf.corpo, mf.finalidade, mf.entregue_em, mf.lido_em,
               pe_prof.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade
        FROM mensagem_fila mf
        LEFT JOIN pessoas pe ON pe.id = mf.pessoa_id
        LEFT JOIN usuarios u_prof ON u_prof.id = mf.usuario_id
        LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE {" AND ".join(clausulas)}
        ORDER BY mf.agendado_para DESC NULLS LAST, mf.criado_em DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()


def atualizar_agendamento(msg_id: int, agendado_para: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET agendado_para = ? WHERE id = ?",
        (agendado_para, msg_id),
    )


def listar_fila_wapp(
    status: str | None,
    pessoa_id: int | None,
    conn: sqlite3.Connection,
    offset: int = 0,
    limit: int = 100,
) -> list:
    clausulas = ["1=1"]
    params: list = []
    if status:
        clausulas.append("mf.status = ?")
        params.append(status)
    if pessoa_id:
        clausulas.append("mf.pessoa_id = ?")
        params.append(pessoa_id)
    return conn.execute(
        f"""
        SELECT mf.id, mf.pessoa_id, mf.tipo, mf.template_nome,
               mf.numero_destino, mf.status, mf.tentativas,
               mf.agendado_para, mf.enviado_em, mf.erro_mensagem,
               mf.criado_em, mf.wamid
        FROM mensagem_fila mf
        WHERE {" AND ".join(clausulas)}
        ORDER BY mf.criado_em DESC, mf.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def buscar_optin_por_pessoa(pessoa_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT numero_telefone, optin, origem,
               data_consentimento, data_revogacao, motivo_revogacao
        FROM wapp_optin
        WHERE pessoa_id = ?
        ORDER BY criado_em DESC
        """,
        (pessoa_id,),
    ).fetchall()


# Item 25.2: a revogação vale para a pessoa, em qualquer número, até um consentimento dado de propósito depois dela.
def _revogacao_da_pessoa(linhas: list) -> dict | None:
    revogadas = [linha for linha in linhas if linha["optin"] == 0]
    if not revogadas:
        return None
    ultima = max(revogadas, key=lambda linha: linha["data_revogacao"] or linha["data_consentimento"])
    de_proposito = [
        linha["data_consentimento"]
        for linha in linhas
        if linha["optin"] == 1 and linha["origem"] in _ORIGENS_DE_PROPOSITO
    ]
    # Item 25.18: as datas têm precisão de segundo; a revogação zera o que havia, então no empate o consentimento vale.
    if max(de_proposito, default="") >= (ultima["data_revogacao"] or ultima["data_consentimento"]):
        return None
    return dict(ultima)


# O mesmo telefone pode estar gravado com máscara, sem "+" ou sem o nono dígito: compara pela chave do número.
def buscar_optin_status(pessoa_id: int, numero_telefone: str, conn: sqlite3.Connection) -> dict | None:
    chave = chave_telefone(numero_telefone)
    linhas = conn.execute(
        """
        SELECT id, numero_telefone, optin, origem, data_consentimento, data_revogacao, motivo_revogacao
        FROM wapp_optin
        WHERE pessoa_id = ?
        ORDER BY MAX(data_consentimento, COALESCE(data_revogacao, '')) DESC, id DESC
        """,
        (pessoa_id,),
    ).fetchall()
    do_numero = next((linha for linha in linhas if chave_telefone(linha["numero_telefone"]) == chave), None)
    if do_numero and do_numero["optin"] == 0:
        return dict(do_numero)
    return _revogacao_da_pessoa(linhas) or (dict(do_numero) if do_numero else None)


def _filtros_optin(
    busca: str | None,
    situacao_list: list[str] | None,
    situacao_tocado: bool = False,
) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if busca:
        termo = f"%{busca}%"
        clausulas.append("(normalize(pe.nome_completo) LIKE normalize(?) OR wo.numero_telefone LIKE ?)")
        params.extend([termo, termo])
    if situacao_list:
        valores = {1 if s == "ativo" else 0 for s in situacao_list}
        placeholders = ",".join("?" * len(valores))
        clausulas.append(f"wo.optin IN ({placeholders})")
        params.extend(valores)
    elif situacao_tocado:
        clausulas.append("1=0")
    return clausulas, params


def contar_optin_paginada(
    busca: str | None,
    situacao_list: list[str] | None,
    conn: sqlite3.Connection,
    situacao_tocado: bool = False,
) -> int:
    clausulas, params = _filtros_optin(busca, situacao_list, situacao_tocado)
    row = conn.execute(
        f"""
        SELECT COUNT(*) FROM wapp_optin wo
        JOIN pessoas pe ON pe.id = wo.pessoa_id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()
    return row[0]


def listar_optin_paginada(
    busca: str | None,
    situacao_list: list[str] | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    situacao_tocado: bool = False,
) -> list:
    clausulas, params = _filtros_optin(busca, situacao_list, situacao_tocado)
    params.extend([limit, offset])
    return conn.execute(
        f"""
        SELECT wo.id, wo.pessoa_id, wo.numero_telefone, wo.optin, wo.origem,
               wo.data_consentimento, wo.data_revogacao, pe.nome_completo, pe.cpf
        FROM wapp_optin wo
        JOIN pessoas pe ON pe.id = wo.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY wo.data_consentimento DESC, wo.id DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()


def listar_optin(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT wo.pessoa_id, pe.nome_completo AS pessoa_nome,
               wo.numero_telefone, wo.optin, wo.origem,
               wo.data_consentimento, wo.data_revogacao
        FROM wapp_optin wo
        JOIN pessoas pe ON pe.id = wo.pessoa_id
        ORDER BY pe.nome_completo ASC
        """
    ).fetchall()


def _filtros_audit_log(
    acao: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    mensagem_fila_id: int | None,
) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if acao:
        clausulas.append("al.acao = ?")
        params.append(acao)
    inicio_utc, fim_utc = periodo_em_utc(data_inicio, data_fim)
    if inicio_utc:
        clausulas.append("al.criado_em >= ?")
        params.append(inicio_utc)
    if fim_utc:
        clausulas.append("al.criado_em < ?")
        params.append(fim_utc)
    if mensagem_fila_id is not None:
        clausulas.append("al.mensagem_fila_id = ?")
        params.append(mensagem_fila_id)
    return clausulas, params


def contar_audit_log(
    acao: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
    mensagem_fila_id: int | None = None,
) -> int:
    clausulas, params = _filtros_audit_log(acao, data_inicio, data_fim, mensagem_fila_id)
    row = conn.execute(
        f"SELECT COUNT(*) FROM wapp_audit_log al WHERE {' AND '.join(clausulas)}",
        params,
    ).fetchone()
    return row[0]


def listar_audit_log_paginado(
    acao: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    mensagem_fila_id: int | None = None,
) -> list:
    clausulas, params = _filtros_audit_log(acao, data_inicio, data_fim, mensagem_fila_id)
    params.extend([limit, offset])
    return conn.execute(
        f"""
        SELECT al.id, al.acao, al.pessoa_id, al.mensagem_fila_id, al.wamid,
               al.http_status, al.detalhe, al.criado_em,
               pe.nome_completo AS pessoa_nome
        FROM wapp_audit_log al
        LEFT JOIN pessoas pe ON pe.id = al.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY al.criado_em DESC, al.id DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()


def _filtros_mensagens_recebidas(
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    inicio_utc, fim_utc = periodo_em_utc(data_inicio, data_fim)
    if inicio_utc:
        clausulas.append("mr.criado_em >= ?")
        params.append(inicio_utc)
    if fim_utc:
        clausulas.append("mr.criado_em < ?")
        params.append(fim_utc)
    return clausulas, params


def contar_mensagens_recebidas(
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    clausulas, params = _filtros_mensagens_recebidas(data_inicio, data_fim)
    row = conn.execute(
        f"SELECT COUNT(*) FROM wapp_mensagens_recebidas mr WHERE {' AND '.join(clausulas)}",
        params,
    ).fetchone()
    return row[0]


def listar_mensagens_recebidas_paginada(
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
) -> list:
    clausulas, params = _filtros_mensagens_recebidas(data_inicio, data_fim)
    params.extend([limit, offset])
    # Item 3.65: o aviso do WhatsApp (tipo system) não é a pessoa escrevendo e não abre a resposta na lista.
    return conn.execute(
        f"""
        SELECT mr.id, mr.wamid, mr.de_numero, mr.pessoa_id, mr.tipo_mensagem,
               mr.conteudo, mr.timestamp_wapp, mr.processado, mr.criado_em, mr.perfil_nome,
               pe.nome_completo AS pessoa_nome,
               (mr.tipo_mensagem != 'system' AND mr.criado_em >= datetime('now', '-24 hours')) AS dentro_da_janela
        FROM wapp_mensagens_recebidas mr
        LEFT JOIN pessoas pe ON pe.id = mr.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY mr.criado_em DESC, mr.id DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()


# Item 3.45: o link leva o id da mensagem recebida, e o telefone vem daqui, não da URL.
def buscar_numero_da_recebida(recebida_id: int | None, conn: sqlite3.Connection) -> str:
    if not recebida_id:
        return ""
    row = conn.execute("SELECT de_numero FROM wapp_mensagens_recebidas WHERE id = ?", (recebida_id,)).fetchone()
    return (row["de_numero"] or "") if row else ""


def existe_mensagem_recebida_na_janela(numero: str, conn: sqlite3.Connection) -> bool:
    """Janela de atendimento de 24h da Meta (§4.5): true se a pessoa contatou
    o número da clínica (com/sem prefixo '+', como em repositories/pessoas.
    buscar_id_por_numero) nas últimas 24h."""
    variantes = variantes_numero(numero)
    if not variantes:
        return False
    marcadores = ", ".join("?" for _ in variantes)
    # Item 3.28: o aviso do WhatsApp (tipo system) não é a pessoa escrevendo e não abre a janela.
    row = conn.execute(
        f"""
        SELECT 1 FROM wapp_mensagens_recebidas
        WHERE de_numero IN ({marcadores})
          AND tipo_mensagem != 'system'
          AND criado_em >= datetime('now', '-24 hours')
        LIMIT 1
        """,
        variantes,
    ).fetchone()
    return row is not None


# Item 3.28: janela de 24 h de quem escreveu sem número, pelo BSUID.
# Item 3.64: só as recebidas sem número, as mesmas do histórico; quem tem número responde pelo número.
def existe_mensagem_recebida_na_janela_bsuid(bsuid: str, conn: sqlite3.Connection) -> bool:
    if not bsuid:
        return False
    row = conn.execute(
        """
        SELECT 1 FROM wapp_mensagens_recebidas
        WHERE bsuid = ?
          AND de_numero = ''
          AND tipo_mensagem != 'system'
          AND criado_em >= datetime('now', '-24 hours')
        LIMIT 1
        """,
        (bsuid,),
    ).fetchone()
    return row is not None


def vincular_recebidas_sem_pessoa(pessoa_id: int, telefone: str, conn: sqlite3.Connection) -> int:
    variantes = variantes_numero(telefone)
    if not variantes:
        return 0
    marcadores = ", ".join("?" for _ in variantes)
    cur = conn.execute(
        f"UPDATE wapp_mensagens_recebidas SET pessoa_id = ? WHERE pessoa_id IS NULL AND de_numero IN ({marcadores})",
        [pessoa_id, *variantes],
    )
    return cur.rowcount


# Item 3.22: a mensagem ainda na fila fica sem pessoa; com pessoa, o despachante passaria a exigir consentimento.
def vincular_enviadas_sem_pessoa(pessoa_id: int, telefone: str, conn: sqlite3.Connection) -> int:
    variantes = variantes_numero(telefone)
    if not variantes:
        return 0
    marcadores = ", ".join("?" for _ in variantes)
    cur = conn.execute(
        "UPDATE mensagem_fila SET pessoa_id = ? "
        "WHERE pessoa_id IS NULL AND status NOT IN ('pendente', 'processando') "
        f"AND numero_destino IN ({marcadores})",
        [pessoa_id, *variantes],
    )
    return cur.rowcount


def vincular_conversa_sem_pessoa(pessoa_id: int, telefone: str, conn: sqlite3.Connection) -> int:
    recebidas = vincular_recebidas_sem_pessoa(pessoa_id, telefone, conn)
    return recebidas + vincular_enviadas_sem_pessoa(pessoa_id, telefone, conn)


def buscar_perfil_nome(numero: str, conn: sqlite3.Connection) -> str | None:
    variantes = variantes_numero(numero)
    if not variantes:
        return None
    marcadores = ", ".join("?" for _ in variantes)
    row = conn.execute(
        f"""
        SELECT perfil_nome FROM wapp_mensagens_recebidas
        WHERE de_numero IN ({marcadores}) AND perfil_nome IS NOT NULL
        ORDER BY id DESC
        LIMIT 1
        """,
        variantes,
    ).fetchone()
    return row["perfil_nome"] if row else None


# ── Conversas (WhatsApp Web — D1/E1) ────────────────────────────────────────

# Item 3.41: o chat esconde a enviada agendada para o futuro ou cancelada antes de sair; a fila mostra tudo.
_ENVIADA_VISIVEL_NO_CHAT_SQL = """NOT (
    (status = 'cancelado' AND cancelado_em IS NOT NULL AND tentativas = 0)
    OR (status IN ('pendente', 'processando') AND tentativas = 0 AND datetime(agendado_para) > datetime(?))
)"""


# agendado_para fica na hora local, como no despachante (dispatcher.py:61); criado_em e enviado_em ficam em UTC.
def _agora_local() -> str:
    return _agora().strftime("%Y-%m-%d %H:%M:%S")


# Item 3.25: quem chega sem número (nome de usuário no WhatsApp) tem conversa própria pelo BSUID (chave u:).
# Item 3.28: a resposta enviada pelo BSUID (sem pessoa e sem número) entra na mesma conversa u: de quem escreveu.
_EVENTOS_CONVERSA_SQL = f"""
    SELECT
        CASE WHEN pessoa_id IS NULL AND numero_destino IS NULL AND bsuid_destino IS NOT NULL
             THEN 'u:' || bsuid_destino
             ELSE COALESCE('p:' || pessoa_id, 'n:' || numero_destino) END AS chave,
        pessoa_id,
        CASE WHEN pessoa_id IS NULL AND numero_destino IS NULL AND bsuid_destino IS NOT NULL
             THEN '' ELSE numero_destino END AS numero,
        CASE WHEN pessoa_id IS NULL AND numero_destino IS NULL THEN bsuid_destino END AS bsuid,
        corpo AS previa, NULL AS tipo,
        COALESCE(enviado_em, criado_em) AS criado_em
    FROM mensagem_fila
    WHERE {_ENVIADA_VISIVEL_NO_CHAT_SQL}
    UNION ALL
    SELECT
        COALESCE(
            'p:' || pessoa_id,
            CASE WHEN de_numero = '' AND bsuid IS NOT NULL THEN 'u:' || bsuid ELSE 'n:' || de_numero END
        ) AS chave,
        pessoa_id, de_numero AS numero, CASE WHEN de_numero = '' THEN bsuid END AS bsuid,
        conteudo AS previa, tipo_mensagem AS tipo, criado_em
    FROM wapp_mensagens_recebidas
"""

# Item 3.21: o mesmo nome de perfil que a lista mostra ("~nome") também entra na busca de conversas.
_PERFIL_NOME_CONVERSA_SQL = """(
    SELECT r.perfil_nome FROM wapp_mensagens_recebidas r
    WHERE e.pessoa_id IS NULL AND r.de_numero = e.numero AND r.perfil_nome IS NOT NULL
      AND (e.bsuid IS NULL OR r.bsuid = e.bsuid)
    ORDER BY r.id DESC
    LIMIT 1
)"""


def _filtros_conversas(busca: str | None) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if busca:
        termo = f"%{busca}%"
        clausulas.append(
            "(normalize(pe.nome_completo) LIKE normalize(?) OR e.numero LIKE ?"
            f" OR normalize({_PERFIL_NOME_CONVERSA_SQL}) LIKE normalize(?))"
        )
        params.extend([termo, termo, termo])
    return clausulas, params


def contar_conversas(busca: str | None, conn: sqlite3.Connection) -> int:
    clausulas, params = _filtros_conversas(busca)
    row = conn.execute(
        f"""
        WITH eventos AS ({_EVENTOS_CONVERSA_SQL}),
             ultimos AS (SELECT chave, MAX(criado_em) AS criado_em FROM eventos GROUP BY chave)
        SELECT COUNT(*) FROM (
            SELECT e.chave
            FROM eventos e
            JOIN ultimos u ON u.chave = e.chave AND u.criado_em = e.criado_em
            LEFT JOIN pessoas pe ON pe.id = e.pessoa_id
            WHERE {" AND ".join(clausulas)}
            GROUP BY e.chave
        )
        """,
        [_agora_local(), *params],
    ).fetchone()
    return row[0]


def listar_conversas(busca: str | None, offset: int, limit: int, conn: sqlite3.Connection) -> list:
    clausulas, params = _filtros_conversas(busca)
    params = [_agora_local(), *params, limit, offset]
    return conn.execute(
        f"""
        WITH eventos AS ({_EVENTOS_CONVERSA_SQL}),
             ultimos AS (SELECT chave, MAX(criado_em) AS criado_em FROM eventos GROUP BY chave)
        SELECT e.chave, e.pessoa_id, e.numero, e.bsuid, e.previa, e.tipo, e.criado_em,
               pe.nome_completo AS pessoa_nome,
               {_PERFIL_NOME_CONVERSA_SQL} AS perfil_nome,
               (
                   SELECT COUNT(*) FROM wapp_mensagens_recebidas r
                   WHERE r.lida_em IS NULL
                     AND COALESCE(
                         'p:' || r.pessoa_id,
                         CASE WHEN r.de_numero = '' AND r.bsuid IS NOT NULL THEN 'u:' || r.bsuid
                              ELSE 'n:' || r.de_numero END
                     ) = e.chave
               ) AS nao_lidas
        FROM eventos e
        JOIN ultimos u ON u.chave = e.chave AND u.criado_em = e.criado_em
        LEFT JOIN pessoas pe ON pe.id = e.pessoa_id
        WHERE {" AND ".join(clausulas)}
        GROUP BY e.chave
        ORDER BY e.criado_em DESC, e.chave DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()


def buscar_historico_conversa(pessoa_id: int | None, numero: str, conn: sqlite3.Connection, limite: int = 50) -> list:
    """Histórico combinado (enviadas + recebidas) de uma conversa, mais recente
    primeiro — o chamador (service) reordena para exibição cronológica (D5)."""
    if pessoa_id:
        filtro_saida = "pessoa_id = ?"
        params_saida: list = [pessoa_id]
    else:
        filtro_saida = "numero_destino = ?"
        params_saida = [numero]
    # Mesmas variantes de existe_mensagem_recebida_na_janela (com e sem "+" e o nono dígito).
    params_entrada = variantes_numero(numero) or [numero]
    marcadores = ", ".join("?" for _ in params_entrada)
    filtro_entrada = f"de_numero IN ({marcadores})"
    if pessoa_id:
        # Item 3.24: a lista junta a conversa pela pessoa; as recebidas de um número antigo dela também entram.
        filtro_entrada = f"(pessoa_id = ? OR {filtro_entrada})"
        params_entrada = [pessoa_id, *params_entrada]
    # Item 3.41: a ordem segue a hora de envio, a mesma da bolha (lembrete criado dias antes entra quando saiu).
    return conn.execute(
        f"""
        SELECT id, 'saida' AS direcao, corpo, tipo, template_nome, template_params,
               status, wamid, finalidade, criado_em, enviado_em, entregue_em, lido_em,
               COALESCE(enviado_em, criado_em) AS momento,
               NULL AS midia_situacao, NULL AS midia_mime, NULL AS midia_nome
        FROM mensagem_fila
        WHERE {filtro_saida} AND {_ENVIADA_VISIVEL_NO_CHAT_SQL}
        UNION ALL
        SELECT id, 'entrada' AS direcao, conteudo AS corpo, tipo_mensagem AS tipo,
               NULL AS template_nome, NULL AS template_params,
               NULL AS status, NULL AS wamid, NULL AS finalidade, criado_em, NULL AS enviado_em,
               NULL AS entregue_em, NULL AS lido_em, criado_em AS momento,
               midia_situacao, midia_mime, midia_nome
        FROM wapp_mensagens_recebidas
        WHERE {filtro_entrada}
        ORDER BY momento DESC
        LIMIT ?
        """,
        params_saida + [_agora_local()] + params_entrada + [limite],
    ).fetchall()


# Item 3.25: conversa de quem chega sem número; desde o item 3.28 entram também as respostas enviadas pelo BSUID.
def buscar_historico_sem_numero(bsuid: str, conn: sqlite3.Connection, limite: int = 50) -> list:
    return conn.execute(
        f"""
        SELECT id, 'saida' AS direcao, corpo, tipo, template_nome, template_params,
               status, wamid, finalidade, criado_em, enviado_em, entregue_em, lido_em,
               COALESCE(enviado_em, criado_em) AS momento,
               NULL AS midia_situacao, NULL AS midia_mime, NULL AS midia_nome
        FROM mensagem_fila
        WHERE pessoa_id IS NULL AND numero_destino IS NULL AND bsuid_destino = ?
          AND {_ENVIADA_VISIVEL_NO_CHAT_SQL}
        UNION ALL
        SELECT id, 'entrada' AS direcao, conteudo AS corpo, tipo_mensagem AS tipo,
               NULL AS template_nome, NULL AS template_params,
               NULL AS status, NULL AS wamid, NULL AS finalidade, criado_em, NULL AS enviado_em,
               NULL AS entregue_em, NULL AS lido_em, criado_em AS momento,
               midia_situacao, midia_mime, midia_nome
        FROM wapp_mensagens_recebidas
        WHERE de_numero = '' AND bsuid = ?
        ORDER BY momento DESC, direcao DESC, id DESC
        LIMIT ?
        """,
        (bsuid, _agora_local(), bsuid, limite),
    ).fetchall()


# Item 3.28: último número que a pessoa compartilhou pelo botão de pedido (a recebida pode já vir com o número).
def buscar_numero_compartilhado(bsuid: str, conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT numero_compartilhado FROM wapp_mensagens_recebidas "
        "WHERE bsuid = ? AND numero_compartilhado IS NOT NULL ORDER BY id DESC LIMIT 1",
        (bsuid,),
    ).fetchone()
    return row["numero_compartilhado"] if row else None


def buscar_perfil_nome_sem_numero(bsuid: str, conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT perfil_nome FROM wapp_mensagens_recebidas "
        "WHERE de_numero = '' AND bsuid = ? AND perfil_nome IS NOT NULL ORDER BY id DESC LIMIT 1",
        (bsuid,),
    ).fetchone()
    return row["perfil_nome"] if row else None


_STATUS_FILA_ZERADO = {"pendente": 0, "processando": 0, "enviado": 0, "falhou": 0, "cancelado": 0}


def contar_por_status(
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> dict[str, int]:
    # Quando há filtro de período, usa `agendado_para` como campo de data
    # (NOT NULL desde a migration 040 — sem necessidade de excluir NULL aqui).
    clausulas = ["1=1"]
    params: list = []
    if data_inicio:
        clausulas.append("date(agendado_para) >= ?")
        params.append(data_inicio)
    if data_fim:
        clausulas.append("date(agendado_para) <= ?")
        params.append(data_fim)
    rows = conn.execute(
        f"""
        SELECT status, COUNT(*) AS total
        FROM mensagem_fila
        WHERE {" AND ".join(clausulas)}
        GROUP BY status
        """,
        params,
    ).fetchall()
    resultado = dict(_STATUS_FILA_ZERADO)
    for row in rows:
        if row["status"] in resultado:
            resultado[row["status"]] = row["total"]
    return resultado


# Avisos da Meta chegam fora de ordem: só grava em mensagem "enviado" e nunca volta atrás.
def registrar_status_entrega(msg_id: int, status: str, momento: str, erro: str, conn: sqlite3.Connection) -> int:
    if status == "delivered":
        cur = conn.execute(
            "UPDATE mensagem_fila SET entregue_em = ? "
            "WHERE id = ? AND status = 'enviado' AND entregue_em IS NULL AND lido_em IS NULL",
            (momento, msg_id),
        )
    elif status == "read":
        cur = conn.execute(
            "UPDATE mensagem_fila SET entregue_em = COALESCE(entregue_em, ?), lido_em = ? "
            "WHERE id = ? AND status = 'enviado' AND lido_em IS NULL",
            (momento, momento, msg_id),
        )
    elif status == "failed":
        cur = conn.execute(
            "UPDATE mensagem_fila SET status = 'falhou', erro_mensagem = ? "
            "WHERE id = ? AND status = 'enviado' AND entregue_em IS NULL AND lido_em IS NULL",
            (erro, msg_id),
        )
    else:
        return 0
    return cur.rowcount


# Item 3.28: gravado só uma vez; o envio por número também recebe o BSUID nos avisos de entrega.
def gravar_bsuid_destino(msg_id: int, bsuid: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET bsuid_destino = ? WHERE id = ? AND bsuid_destino IS NULL",
        (bsuid, msg_id),
    )


# Item 3.28: a Meta troca o BSUID da pessoa; recebidas e pendentes da fila passam ao novo.
# Item 3.63: as respostas já enviadas pelo BSUID (sem pessoa e sem número) também, para a conversa não se dividir.
def trocar_bsuid(antigo: str, novo: str, conn: sqlite3.Connection) -> tuple[int, int, int]:
    recebidas = conn.execute("UPDATE wapp_mensagens_recebidas SET bsuid = ? WHERE bsuid = ?", (novo, antigo)).rowcount
    pendentes = conn.execute(
        "UPDATE mensagem_fila SET bsuid_destino = ? WHERE bsuid_destino = ? AND status = 'pendente'",
        (novo, antigo),
    ).rowcount
    respostas = conn.execute(
        "UPDATE mensagem_fila SET bsuid_destino = ? WHERE bsuid_destino = ? AND status != 'pendente' "
        "AND pessoa_id IS NULL AND numero_destino IS NULL",
        (novo, antigo),
    ).rowcount
    return recebidas, pendentes, respostas


def marcar_recebidas_lidas(pessoa_id: int | None, numero: str, conn: sqlite3.Connection) -> int:
    if pessoa_id:
        cur = conn.execute(
            "UPDATE wapp_mensagens_recebidas SET lida_em = CURRENT_TIMESTAMP WHERE lida_em IS NULL AND pessoa_id = ?",
            (pessoa_id,),
        )
        return cur.rowcount
    variantes = variantes_numero(numero)
    if not variantes:
        return 0
    marcadores = ", ".join("?" for _ in variantes)
    cur = conn.execute(
        "UPDATE wapp_mensagens_recebidas SET lida_em = CURRENT_TIMESTAMP "
        f"WHERE lida_em IS NULL AND pessoa_id IS NULL AND de_numero IN ({marcadores})",
        variantes,
    )
    return cur.rowcount


def marcar_recebidas_sem_numero_lidas(bsuid: str, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "UPDATE wapp_mensagens_recebidas SET lida_em = CURRENT_TIMESTAMP "
        "WHERE lida_em IS NULL AND de_numero = '' AND bsuid = ?",
        (bsuid,),
    )
    return cur.rowcount


# A Meta só aceita marcar como lida a recebida há até 30 dias (item 3.16).
# Item 3.65: o aviso do WhatsApp (tipo system) não vai à Meta como lido; vai a última mensagem da pessoa.
def buscar_wamid_ultima_nao_lida(pessoa_id: int | None, numero: str, conn: sqlite3.Connection) -> str | None:
    if pessoa_id:
        row = conn.execute(
            "SELECT wamid FROM wapp_mensagens_recebidas WHERE lida_em IS NULL AND pessoa_id = ? "
            "AND tipo_mensagem != 'system' AND criado_em >= datetime('now', '-30 days') ORDER BY id DESC LIMIT 1",
            (pessoa_id,),
        ).fetchone()
        return row["wamid"] if row else None
    variantes = variantes_numero(numero)
    if not variantes:
        return None
    marcadores = ", ".join("?" for _ in variantes)
    row = conn.execute(
        "SELECT wamid FROM wapp_mensagens_recebidas WHERE lida_em IS NULL AND pessoa_id IS NULL "
        f"AND de_numero IN ({marcadores}) AND tipo_mensagem != 'system' "
        "AND criado_em >= datetime('now', '-30 days') ORDER BY id DESC LIMIT 1",
        variantes,
    ).fetchone()
    return row["wamid"] if row else None


def buscar_wamid_ultima_nao_lida_sem_numero(bsuid: str, conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT wamid FROM wapp_mensagens_recebidas WHERE lida_em IS NULL AND de_numero = '' AND bsuid = ? "
        "AND tipo_mensagem != 'system' AND criado_em >= datetime('now', '-30 days') ORDER BY id DESC LIMIT 1",
        (bsuid,),
    ).fetchone()
    return row["wamid"] if row else None


# Item 3.65: o aviso do WhatsApp conta como não lida de propósito: a clínica precisa ver a troca de número.
def contar_recebidas_nao_lidas(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM wapp_mensagens_recebidas WHERE lida_em IS NULL").fetchone()[0]


def listar_recebidas_midia_sem_situacao(limite: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT id, wamid, tipo_mensagem, payload_raw
        FROM wapp_mensagens_recebidas
        WHERE tipo_mensagem IN ('image', 'audio', 'video', 'document')
          AND midia_situacao IS NULL
          AND criado_em >= datetime('now', '-7 days')
        ORDER BY id
        LIMIT ?
        """,
        (limite,),
    ).fetchall()


def gravar_midia_pendente(recebida_id: int, midia_id: str, mime: str | None, nome: str | None, conn) -> None:
    conn.execute(
        "UPDATE wapp_mensagens_recebidas "
        "SET midia_id = ?, midia_mime = ?, midia_nome = ?, midia_situacao = 'pendente' WHERE id = ?",
        (midia_id, mime, nome, recebida_id),
    )


def marcar_midia_falhou(recebida_id: int, erro: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE wapp_mensagens_recebidas SET midia_situacao = 'falhou', midia_erro = ? WHERE id = ?",
        (erro, recebida_id),
    )


def marcar_midias_expiradas(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "UPDATE wapp_mensagens_recebidas SET midia_situacao = 'expirada' "
        "WHERE midia_situacao = 'pendente' AND criado_em < datetime('now', '-7 days')"
    ).rowcount


def listar_midias_pendentes(limite: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT id, midia_id, midia_mime, midia_nome, midia_tentativas
        FROM wapp_mensagens_recebidas
        WHERE midia_situacao = 'pendente'
          AND (midia_proxima_em IS NULL OR midia_proxima_em <= datetime('now'))
        ORDER BY criado_em, id
        LIMIT ?
        """,
        (limite,),
    ).fetchall()


def registrar_midia_baixada(recebida_id: int, caminho: str, mime: str, tamanho: int, conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "UPDATE wapp_mensagens_recebidas "
            "SET midia_situacao = 'baixada', midia_caminho = ?, midia_mime = ?, midia_tamanho = ?, "
            "midia_erro = NULL, midia_proxima_em = NULL WHERE id = ? AND midia_situacao = 'pendente'",
            (caminho, mime, tamanho, recebida_id),
        ).rowcount
        == 1
    )


def registrar_falha_de_midia(recebida_id: int, tentativas: int, minutos: int, erro: str, conn) -> None:
    conn.execute(
        "UPDATE wapp_mensagens_recebidas "
        "SET midia_tentativas = ?, midia_erro = ?, midia_proxima_em = datetime('now', ?) "
        "WHERE id = ? AND midia_situacao = 'pendente' AND midia_tentativas = ?",
        (tentativas, erro, f"+{minutos} minutes", recebida_id, tentativas - 1),
    )


def buscar_midia_baixada(recebida_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, midia_mime, midia_nome, midia_caminho FROM wapp_mensagens_recebidas "
        "WHERE id = ? AND midia_situacao = 'baixada' AND midia_caminho IS NOT NULL",
        (recebida_id,),
    ).fetchone()
