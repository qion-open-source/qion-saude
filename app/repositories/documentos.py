import sqlite3

from app.utils import periodo_em_utc

# Importado guarda a data do sistema anterior em hora local (UTC-3 fixo, como TZ_BRASIL de app/utils.py).
_DATA_REFERENCIA = "CASE WHEN d.importado = 1 THEN datetime(d.data_hora_emissao, '+3 hours') ELSE d.criado_em END"


def buscar_por_id(documento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        f"""
        SELECT d.id, d.usuario_id, d.pessoa_id, d.titulo, d.tipos_compativeis,
               d.conteudo, d.status, d.assinado, d.assinado_em, d.assinado_por,
               d.hash_assinatura, d.codigo_verificacao_qr, d.numero_documento,
               d.criado_em, d.atualizado_em,
               d.fonte_cabecalho, d.importado, {_DATA_REFERENCIA} AS data_referencia,
               pe.nome_completo AS pessoa_nome,
               pe.cpf AS pessoa_cpf,
               pe.sexo AS pessoa_sexo,
               pe.data_nascimento AS pessoa_data_nascimento,
               pe.telefone AS pessoa_telefone,
               pe.email AS pessoa_email,
               pe.logradouro AS pessoa_logradouro,
               pe.numero AS pessoa_numero,
               pe.complemento AS pessoa_complemento,
               pe.bairro AS pessoa_bairro,
               pe.cidade AS pessoa_cidade,
               pe.estado AS pessoa_estado,
               pe.cep AS pessoa_cep,
               pe_prof.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade
        FROM documentos d
        LEFT JOIN pessoas pe ON pe.id = d.pessoa_id
        JOIN usuarios u_prof ON u_prof.id = d.usuario_id
        JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE d.id = ?
        """,
        (documento_id,),
    ).fetchone()


def criar_documento(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO documentos
            (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status,
             fonte_cabecalho)
        VALUES (?, ?, ?, ?, ?, 'rascunho', ?)
        """,
        (
            dados["usuario_id"],
            dados.get("pessoa_id"),
            dados["titulo"],
            dados.get("tipos_compativeis", ""),
            dados.get("conteudo", ""),
            dados.get("fonte_cabecalho", "auto") or "auto",
        ),
    )
    return cur.lastrowid


def proximo_numero_documento(ano: str, conn: sqlite3.Connection) -> str:
    # MAX em vez de COUNT: robusto contra gaps na sequência (docs excluídos após reaber)
    row = conn.execute(
        """SELECT MAX(CAST(SUBSTR(numero_documento, 6) AS INTEGER))
           FROM documentos WHERE numero_documento LIKE ?""",
        (f"{ano}/%",),
    ).fetchone()
    seq = (row[0] if row and row[0] is not None else 0) + 1
    return f"{ano}/{seq:04d}"


def assinar(
    documento_id: int,
    usuario_id: int,
    hash_assinatura: str,
    numero_documento: str,
    codigo_verificacao_qr: str,
    conn: sqlite3.Connection,
) -> None:
    # status='finalizado': finalização interna (hash SHA-256). Colunas assinado*
    # pertencem a esta etapa (D3 — nomes mantidos para evitar ripple em repo/serviço).
    conn.execute(
        """
        UPDATE documentos SET
            status = 'finalizado',
            assinado = 1,
            assinado_em = CURRENT_TIMESTAMP,
            assinado_por = ?,
            hash_assinatura = ?,
            codigo_verificacao_qr = ?,
            numero_documento = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (usuario_id, hash_assinatura, codigo_verificacao_qr, numero_documento, documento_id),
    )


def limpar_assinatura(documento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE documentos SET
            status = 'rascunho',
            assinado = 0,
            assinado_em = NULL,
            assinado_por = NULL,
            hash_assinatura = NULL,
            codigo_verificacao_qr = NULL,
            numero_documento = NULL,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (documento_id,),
    )


def cancelar(documento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE documentos SET
            status = 'cancelado',
            assinado = 0,
            assinado_em = NULL,
            assinado_por = NULL,
            hash_assinatura = NULL,
            codigo_verificacao_qr = NULL,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (documento_id,),
    )


def marcar_assinado_icp(documento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE documentos SET status = 'assinado', atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (documento_id,),
    )


def remover_documento(documento_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM documentos WHERE id = ?", (documento_id,))


def contar_modelos(conn: sqlite3.Connection, busca: str | None = None) -> int:
    if busca:
        termo = f"%{busca}%"
        row = conn.execute(
            "SELECT COUNT(*) FROM documento_modelos WHERE normalize(titulo) LIKE normalize(?) "
            "OR normalize(tipos_compativeis) LIKE normalize(?)",
            (termo, termo),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) FROM documento_modelos").fetchone()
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
            """SELECT id, titulo, descricao, tipos_compativeis, ativo,
                      COALESCE(fonte_cabecalho, 'auto') AS fonte_cabecalho
               FROM documento_modelos
               WHERE normalize(titulo) LIKE normalize(?) OR normalize(tipos_compativeis) LIKE normalize(?)
               ORDER BY titulo, id DESC LIMIT ? OFFSET ?""",
            (termo, termo, limit, offset),
        ).fetchall()
    return conn.execute(
        """SELECT id, titulo, descricao, tipos_compativeis, ativo,
                  COALESCE(fonte_cabecalho, 'auto') AS fonte_cabecalho
           FROM documento_modelos
           ORDER BY titulo, id DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    ).fetchall()


def _filtros_documentos(
    q: str | None,
    status: list[str] | None,
    data_inicio: str | None,
    data_fim: str | None,
    pessoa_id: int | None,
    status_tocado: bool = False,
    incluir_nome_pessoa: bool = True,
    usuario_id: int | None = None,
    busca_profissional: str | None = None,
) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("d.usuario_id = ?")
        params.append(usuario_id)
    if q:
        termo = f"%{q}%"
        if incluir_nome_pessoa:
            clausulas.append(
                "(normalize(d.titulo) LIKE normalize(?) OR normalize(pe.nome_completo) LIKE normalize(?)"
                " OR d.numero_documento LIKE ? OR normalize(d.tipos_compativeis) LIKE normalize(?))"
            )
            params.extend([termo, termo, termo, termo])
        else:
            clausulas.append(
                "(normalize(d.titulo) LIKE normalize(?)"
                " OR d.numero_documento LIKE ? OR normalize(d.tipos_compativeis) LIKE normalize(?))"
            )
            params.extend([termo, termo, termo])
    if status:
        nativos = [s for s in status if s != "importado"]
        partes = []
        if nativos:
            placeholders = ",".join("?" * len(nativos))
            partes.append(f"(d.importado = 0 AND d.status IN ({placeholders}))")
            params.extend(nativos)
        if "importado" in status:
            partes.append("d.importado = 1")
        clausulas.append("(" + " OR ".join(partes) + ")")
    elif status_tocado:
        clausulas.append("1=0")
    inicio_utc, fim_utc = periodo_em_utc(data_inicio, data_fim)
    if inicio_utc:
        clausulas.append(f"{_DATA_REFERENCIA} >= ?")
        params.append(inicio_utc)
    if fim_utc:
        clausulas.append(f"{_DATA_REFERENCIA} < ?")
        params.append(fim_utc)
    if pessoa_id:
        clausulas.append("d.pessoa_id = ?")
        params.append(pessoa_id)
    if busca_profissional:
        termo_prof = f"%{busca_profissional}%"
        clausulas.append(
            "(normalize(pe_prof.nome_completo) LIKE normalize(?) OR normalize(prof.identidade) LIKE normalize(?))"
        )
        params.extend([termo_prof, termo_prof])
    return clausulas, params


def contar_documentos(
    conn: sqlite3.Connection,
    q: str | None = None,
    status: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    pessoa_id: int | None = None,
    status_tocado: bool = False,
    incluir_nome_pessoa: bool = True,
    usuario_id: int | None = None,
    busca_profissional: str | None = None,
) -> int:
    clausulas, params = _filtros_documentos(
        q,
        status,
        data_inicio,
        data_fim,
        pessoa_id,
        status_tocado,
        incluir_nome_pessoa,
        usuario_id,
        busca_profissional,
    )
    row = conn.execute(
        f"""SELECT COUNT(*) FROM documentos d
            LEFT JOIN pessoas pe ON pe.id = d.pessoa_id
            LEFT JOIN usuarios u_prof ON u_prof.id = d.usuario_id
            LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
            LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
            WHERE {" AND ".join(clausulas)}""",
        params,
    ).fetchone()
    return row[0] if row else 0


def listar_documentos_paginado(
    conn: sqlite3.Connection,
    q: str | None = None,
    status: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    offset: int = 0,
    limit: int = 10,
    pessoa_id: int | None = None,
    status_tocado: bool = False,
    incluir_nome_pessoa: bool = True,
    usuario_id: int | None = None,
    busca_profissional: str | None = None,
):
    clausulas, params = _filtros_documentos(
        q,
        status,
        data_inicio,
        data_fim,
        pessoa_id,
        status_tocado,
        incluir_nome_pessoa,
        usuario_id,
        busca_profissional,
    )
    params.extend([limit, offset])
    return conn.execute(
        f"""SELECT d.id, d.usuario_id, d.titulo, d.status, d.importado, d.criado_em,
                   {_DATA_REFERENCIA} AS data_referencia,
                   pe.nome_completo AS pessoa_nome,
                   pe_prof.nome_completo AS profissional_nome, prof.identidade AS profissional_identidade,
                   EXISTS (
                       SELECT 1 FROM documentos_arquivos da
                       WHERE da.documento_id = d.id AND da.tipo = 'assinado_icp'
                   ) AS tem_assinatura_icp
            FROM documentos d
            LEFT JOIN pessoas pe ON pe.id = d.pessoa_id
            LEFT JOIN usuarios u_prof ON u_prof.id = d.usuario_id
            LEFT JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
            LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
            WHERE {" AND ".join(clausulas)}
            ORDER BY data_referencia DESC, d.id DESC
            LIMIT ? OFFSET ?""",
        params,
    ).fetchall()


def atualizar_documento(documento_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """UPDATE documentos SET
               titulo = ?, conteudo = ?, pessoa_id = ?,
               tipos_compativeis = ?, fonte_cabecalho = ?, atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (
            dados["titulo"],
            dados.get("conteudo", ""),
            dados.get("pessoa_id"),
            dados.get("tipos_compativeis", ""),
            dados.get("fonte_cabecalho", "auto") or "auto",
            documento_id,
        ),
    )


def buscar_modelos_por_texto(q: str, conn: sqlite3.Connection):
    termo = f"%{q}%"
    return conn.execute(
        """SELECT id, titulo, descricao FROM documento_modelos
           WHERE ativo = 1 AND (normalize(titulo) LIKE normalize(?) OR normalize(descricao) LIKE normalize(?))
           ORDER BY titulo LIMIT 20""",
        (termo, termo),
    ).fetchall()


def buscar_modelo_por_id(modelo_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """SELECT id, titulo, descricao, tipos_compativeis, conteudo, ativo,
                  COALESCE(fonte_cabecalho, 'auto') AS fonte_cabecalho
           FROM documento_modelos WHERE id = ?""",
        (modelo_id,),
    ).fetchone()


def criar_modelo(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO documento_modelos
            (criado_por, titulo, descricao, tipos_compativeis, conteudo, fonte_cabecalho)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            dados["criado_por"],
            dados["titulo"],
            dados.get("descricao", "") or "",
            dados.get("tipos_compativeis", "") or "",
            dados.get("conteudo", ""),
            dados.get("fonte_cabecalho", "auto") or "auto",
        ),
    )
    return cur.lastrowid


def atualizar_modelo(modelo_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE documento_modelos SET
            titulo = ?, descricao = ?, tipos_compativeis = ?, conteudo = ?,
            fonte_cabecalho = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["titulo"],
            dados.get("descricao", "") or "",
            dados.get("tipos_compativeis", "") or "",
            dados.get("conteudo", ""),
            dados.get("fonte_cabecalho", "auto") or "auto",
            modelo_id,
        ),
    )


def definir_ativo_modelo(modelo_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    conn.execute(
        """UPDATE documento_modelos
           SET ativo = ?, atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (1 if ativo else 0, modelo_id),
    )


def buscar_modelos_por_titulos_normalizados(titulos: list[str], conn: sqlite3.Connection) -> dict[str, dict]:
    resultado: dict[str, dict] = {}
    for titulo in titulos:
        row = conn.execute(
            "SELECT id, ativo FROM documento_modelos WHERE normalize(titulo) = normalize(?)",
            (titulo,),
        ).fetchone()
        if row:
            resultado[titulo] = {"id": row["id"], "ativo": row["ativo"]}
    return resultado


def upsert_modelo(dados: dict, conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT id, fonte_cabecalho FROM documento_modelos WHERE normalize(titulo) = normalize(?)",
        (dados["titulo"],),
    ).fetchone()
    if row:
        # Item 1.105: a planilha não tem fonte_cabecalho; o modelo que já existe mantém a gravada.
        atualizar_modelo(row["id"], {"fonte_cabecalho": row["fonte_cabecalho"], **dados}, conn)
    else:
        criar_modelo(dados, conn)


_STATUS_DOCS_ZERADO = {"rascunho": 0, "finalizado": 0, "assinado": 0, "cancelado": 0, "importado": 0}


def contar_por_status(
    usuario_id: int | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> dict[str, int]:
    clausulas = ["1=1"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("d.usuario_id = ?")
        params.append(usuario_id)
    inicio_utc, fim_utc = periodo_em_utc(data_inicio, data_fim)
    if inicio_utc:
        clausulas.append(f"{_DATA_REFERENCIA} >= ?")
        params.append(inicio_utc)
    if fim_utc:
        clausulas.append(f"{_DATA_REFERENCIA} < ?")
        params.append(fim_utc)
    # Mesmo critério das listas (_filtros_documentos): importado conta à parte, pela data de emissão original.
    rows = conn.execute(
        f"""
        SELECT CASE WHEN d.importado = 1 THEN 'importado' ELSE d.status END AS status, COUNT(*) AS total
        FROM documentos d
        WHERE {" AND ".join(clausulas)}
        GROUP BY 1
        """,
        params,
    ).fetchall()
    resultado = dict(_STATUS_DOCS_ZERADO)
    for row in rows:
        if row["status"] in resultado:
            resultado[row["status"]] = row["total"]
    return resultado
