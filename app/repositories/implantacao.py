import sqlite3

# Item 24.45: entidades com chave permanente por origem, e como achar o registro atual (segue a mesclagem).
_SQL_REGISTRO_ATUAL = {
    "pessoas": "SELECT id, mesclada_em_id AS destino FROM pessoas WHERE id = ?",
    "pacientes": "SELECT id, mesclado_em_id AS destino FROM pacientes WHERE id = ?",
    "operadoras": "SELECT id, NULL AS destino FROM operadoras WHERE id = ?",
    "agendamentos": "SELECT id, NULL AS destino FROM agendamentos WHERE id = ?",
    "prontuarios": "SELECT id, NULL AS destino FROM prontuarios WHERE id = ?",
    "documentos": "SELECT id, NULL AS destino FROM documentos WHERE id = ?",
}


def criar_lote(modo: str, pacote_hash: str, conn: sqlite3.Connection, origem_id: int | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, origem_id) VALUES (?, ?, ?)",
        (modo, pacote_hash, origem_id),
    )
    return cur.lastrowid


def buscar_ou_criar_origem(nome: str, conn: sqlite3.Connection) -> int:
    # Item 24.122: a origem é a mesma sem diferenciar maiúsculas nem acentos (o COLLATE NOCASE não iguala acentos).
    existente = conn.execute(
        "SELECT id FROM implantacao_origens WHERE normalize(nome) = normalize(?) ORDER BY id", (nome,)
    ).fetchone()
    if existente:
        return existente["id"]
    return conn.execute("INSERT INTO implantacao_origens (nome) VALUES (?)", (nome,)).lastrowid


def listar_origens(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT nome FROM implantacao_origens ORDER BY nome COLLATE NOCASE").fetchall()
    return [row["nome"] for row in rows]


def finalizar_lote(lote_id: int, status: str, resumo_json: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """UPDATE implantacao_lotes
           SET status = ?, resumo_json = ?, finalizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (status, resumo_json, lote_id),
    )


def registrar_mapa(lote_id: int, entidade: str, chave_legada: str, id_qion: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        """INSERT INTO implantacao_mapa (lote_id, entidade, chave_legada, id_qion)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(lote_id, entidade, chave_legada) DO UPDATE SET id_qion = excluded.id_qion""",
        (lote_id, entidade, chave_legada, id_qion),
    )
    if entidade in _SQL_REGISTRO_ATUAL:
        # A primeira importação da chave vale: as seguintes da mesma origem não mudam o registro guardado.
        conn.execute(
            """INSERT OR IGNORE INTO implantacao_chaves (origem_id, entidade, chave_legada, id_qion, lote_id)
               SELECT origem_id, ?, ?, ?, id FROM implantacao_lotes WHERE id = ? AND origem_id IS NOT NULL""",
            (entidade, chave_legada, id_qion, lote_id),
        )


def resolver_id_qion(entidade: str, chave_legada: str, lote_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        """SELECT id_qion FROM implantacao_mapa
           WHERE lote_id = ? AND entidade = ? AND chave_legada = ?""",
        (lote_id, entidade, chave_legada),
    ).fetchone()
    if row:
        return row["id_qion"]
    anterior = buscar_chave_anterior(entidade, chave_legada, lote_id, conn)
    return anterior["id_qion"] if anterior else None


def existe_anexo_paciente(paciente_id: int, nome_original: str, tamanho_bytes: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        """SELECT 1 FROM paciente_anexos
           WHERE paciente_id = ? AND nome_arquivo_original = ? AND tamanho_bytes = ? LIMIT 1""",
        (paciente_id, nome_original, tamanho_bytes),
    ).fetchone()
    return row is not None


def buscar_chave_anterior(entidade: str, chave_legada: str, lote_id: int, conn: sqlite3.Connection) -> dict | None:
    # None: a origem do lote nunca importou a chave. {"id_qion": None}: importou, e o registro foi apagado depois.
    sql_atual = _SQL_REGISTRO_ATUAL.get(entidade)
    if sql_atual is None:
        return None
    row = conn.execute(
        """SELECT c.id_qion FROM implantacao_chaves c
           JOIN implantacao_lotes l ON l.origem_id = c.origem_id
           WHERE l.id = ? AND c.entidade = ? AND c.chave_legada = ? AND c.lote_id <> l.id""",
        (lote_id, entidade, chave_legada),
    ).fetchone()
    if row is None:
        return None
    id_qion = row["id_qion"]
    vistos: set[int] = set()
    while id_qion not in vistos:
        vistos.add(id_qion)
        atual = conn.execute(sql_atual, (id_qion,)).fetchone()
        if atual is None:
            return {"id_qion": None}
        if atual["destino"] is None:
            return {"id_qion": atual["id"]}
        id_qion = atual["destino"]
    return {"id_qion": None}


def registrar_ocorrencia(
    lote_id: int,
    entidade: str,
    severidade: str,
    mensagem: str,
    conn: sqlite3.Connection,
    linha: int | None = None,
    campo: str | None = None,
    tipo: str | None = None,
) -> None:
    conn.execute(
        """INSERT INTO implantacao_ocorrencias (lote_id, entidade, linha, severidade, campo, mensagem, tipo)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (lote_id, entidade, linha, severidade, campo, mensagem, tipo),
    )


def listar_ocorrencias_por_lote(lote_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """SELECT id, entidade, linha, severidade, campo, mensagem, tipo, criado_em
           FROM implantacao_ocorrencias WHERE lote_id = ?
           ORDER BY id""",
        (lote_id,),
    ).fetchall()


def buscar_ultimo_lote_por_hash(pacote_hash: str, modo: str, conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        """SELECT l.id, l.status, o.nome AS origem FROM implantacao_lotes l
           LEFT JOIN implantacao_origens o ON o.id = l.origem_id
           WHERE l.pacote_hash = ? AND l.modo = ?
           ORDER BY l.id DESC LIMIT 1""",
        (pacote_hash, modo),
    ).fetchone()
    return dict(row) if row else None


def buscar_lote_por_id(lote_id: int, conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        """SELECT l.id, l.modo, l.status, l.pacote_hash, l.resumo_json, l.iniciado_em, l.finalizado_em,
                  l.etapa_nome, l.etapa_indice, l.etapa_total, o.nome AS origem
           FROM implantacao_lotes l LEFT JOIN implantacao_origens o ON o.id = l.origem_id
           WHERE l.id = ?""",
        (lote_id,),
    ).fetchone()
    return dict(row) if row else None


def atualizar_progresso(
    lote_id: int, etapa_nome: str, etapa_indice: int, etapa_total: int, conn: sqlite3.Connection
) -> None:
    conn.execute(
        """UPDATE implantacao_lotes
           SET etapa_nome = ?, etapa_indice = ?, etapa_total = ?
           WHERE id = ?""",
        (etapa_nome, etapa_indice, etapa_total, lote_id),
    )


def contar_ocorrencias_por_severidade(lote_id: int, severidade: str, conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM implantacao_ocorrencias WHERE lote_id = ? AND severidade = ?",
        (lote_id, severidade),
    ).fetchone()
    return row[0]


def buscar_autoatendimento_habilitado(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT autoatendimento_habilitado FROM implantacao_config WHERE id = 1").fetchone()
    return bool(row and row[0])


def gravar_autoatendimento_habilitado(habilitado: bool, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE implantacao_config SET autoatendimento_habilitado = ? WHERE id = 1", (int(habilitado),))


def existe_lote_executar_em_andamento(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM implantacao_lotes WHERE modo = 'executar' AND status = 'em_andamento' LIMIT 1"
    ).fetchone()
    return row is not None


def listar_ids_lotes_em_andamento(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute("SELECT id FROM implantacao_lotes WHERE status = 'em_andamento' ORDER BY id").fetchall()
    return [row[0] for row in rows]


def buscar_usuarios_ativos(busca: str, conn: sqlite3.Connection) -> list:
    termo = f"%{busca}%"
    return conn.execute(
        """SELECT u.id, u.email, p.nome_completo
           FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id
           WHERE u.ativo = 1
             AND (normalize(p.nome_completo) LIKE normalize(?) OR normalize(u.email) LIKE normalize(?))
           ORDER BY p.nome_completo
           LIMIT 10""",
        (termo, termo),
    ).fetchall()


def criar_descarte(
    lote_id: int,
    pacote_hash_antes: str,
    pacote_hash_depois: str,
    autorizado_por: str,
    usuario_id: int,
    linhas_erro: int,
    linhas_cascata: int,
    conn: sqlite3.Connection,
) -> int:
    cur = conn.execute(
        """INSERT INTO implantacao_descartes
               (lote_id, pacote_hash_antes, pacote_hash_depois, autorizado_por, usuario_id, linhas_erro, linhas_cascata)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (lote_id, pacote_hash_antes, pacote_hash_depois, autorizado_por, usuario_id, linhas_erro, linhas_cascata),
    )
    return cur.lastrowid


def registrar_linha_descartada(
    descarte_id: int,
    arquivo: str,
    linha: int,
    motivo: str,
    tipo: str,
    cabecalho: str,
    registro: str,
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        """INSERT INTO implantacao_descarte_linhas (descarte_id, arquivo, linha, motivo, tipo, cabecalho, registro)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (descarte_id, arquivo, linha, motivo, tipo, cabecalho, registro),
    )


def listar_descartes_do_pacote(pacote_hash: str, conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """WITH RECURSIVE cadeia(id, hash_antes) AS (
               SELECT id, pacote_hash_antes FROM implantacao_descartes WHERE pacote_hash_depois = ?
               UNION
               SELECT d.id, d.pacote_hash_antes
               FROM implantacao_descartes d JOIN cadeia c ON d.pacote_hash_depois = c.hash_antes
           )
           SELECT d.id, d.lote_id, d.autorizado_por, d.linhas_erro, d.linhas_cascata, d.criado_em,
                  p.nome_completo AS registrado_por
           FROM implantacao_descartes d
           JOIN cadeia c ON c.id = d.id
           JOIN usuarios u ON u.id = d.usuario_id
           JOIN pessoas p ON p.id = u.pessoa_id
           ORDER BY d.id""",
        (pacote_hash,),
    ).fetchall()
    return [dict(row) for row in rows]


def listar_linhas_descartadas(descarte_id: int, conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT arquivo, linha, motivo, tipo, cabecalho, registro
           FROM implantacao_descarte_linhas WHERE descarte_id = ?
           ORDER BY id""",
        (descarte_id,),
    ).fetchall()
    return [dict(row) for row in rows]
