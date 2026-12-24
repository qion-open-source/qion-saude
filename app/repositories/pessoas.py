import sqlite3

from app.whatsapp.phone_validator import variantes_numero


def contar_pessoas(busca: str | None, conn: sqlite3.Connection) -> int:
    if busca:
        termo = f"%{busca}%"
        return conn.execute(
            "SELECT COUNT(*) FROM pessoas WHERE mesclada_em_id IS NULL"
            " AND (normalize(nome_completo) LIKE normalize(?) OR cpf LIKE ?)",
            (termo, termo),
        ).fetchone()[0]
    return conn.execute("SELECT COUNT(*) FROM pessoas WHERE mesclada_em_id IS NULL").fetchone()[0]


def listar_pessoas(busca: str | None, conn: sqlite3.Connection, offset: int = 0, limit: int = 10):
    params: list = []
    where = "WHERE pe.mesclada_em_id IS NULL"
    if busca:
        termo = f"%{busca}%"
        where += " AND (normalize(pe.nome_completo) LIKE normalize(?) OR pe.cpf LIKE ?)"
        params = [termo, termo]
    return conn.execute(
        f"""
        SELECT pe.id, pe.nome_completo, pe.cpf, pe.telefone, pe.email, pe.ativo,
               CASE WHEN pa.id IS NOT NULL THEN 1 ELSE 0 END AS eh_paciente
        FROM pessoas pe
        LEFT JOIN pacientes pa ON pa.pessoa_id = pe.id
        {where}
        ORDER BY pe.nome_completo, pe.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def buscar_paciente_por_pessoa_id(pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT id FROM pacientes WHERE pessoa_id = ?", (pessoa_id,)).fetchone()


def contar_pacientes(busca: str | None, conn: sqlite3.Connection) -> int:
    if busca:
        termo = f"%{busca}%"
        return conn.execute(
            """
            SELECT COUNT(*) FROM pacientes pa
            JOIN pessoas pe ON pe.id = pa.pessoa_id
            WHERE pa.mesclado_em_id IS NULL
              AND (normalize(pe.nome_completo) LIKE normalize(?) OR pe.cpf LIKE ? OR pa.codigo LIKE ?)
            """,
            (termo, termo, termo),
        ).fetchone()[0]
    return conn.execute("SELECT COUNT(*) FROM pacientes WHERE mesclado_em_id IS NULL").fetchone()[0]


def listar_pacientes(busca: str | None, conn: sqlite3.Connection, offset: int = 0, limit: int = 10):
    params: list = []
    where = "WHERE pa.mesclado_em_id IS NULL"
    if busca:
        termo = f"%{busca}%"
        where += " AND (normalize(pe.nome_completo) LIKE normalize(?) OR pe.cpf LIKE ? OR pa.codigo LIKE ?)"
        params = [termo, termo, termo]
    return conn.execute(
        f"""
        SELECT pa.id, pa.pessoa_id, pe.nome_completo, pe.cpf, pe.telefone,
               pe.email, pe.data_nascimento, pa.ativo, pa.codigo
        FROM pacientes pa
        JOIN pessoas pe ON pe.id = pa.pessoa_id
        {where}
        ORDER BY pe.nome_completo, pa.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def buscar_paciente_por_id(paciente_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pa.id, pa.pessoa_id, pa.observacoes, pa.ativo, pa.codigo,
               pe.nome_completo, pe.cpf, pe.data_nascimento,
               pe.sexo, pe.telefone, pe.email,
               pe.logradouro, pe.numero, pe.complemento, pe.bairro,
               pe.cidade, pe.estado, pe.cep
        FROM pacientes pa
        JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE pa.id = ?
        """,
        (paciente_id,),
    ).fetchone()


def buscar_pessoa_por_id(pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, cpf, nome_completo, data_nascimento, sexo, email, telefone,
               cep, logradouro, numero, complemento, bairro, cidade, estado,
               pais, idioma, logomarca_foto, ativo, criado_em, atualizado_em
        FROM pessoas WHERE id = ?
        """,
        (pessoa_id,),
    ).fetchone()


def buscar_telefone_por_pessoa_id(pessoa_id: int, conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT telefone FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    return row["telefone"] if row else None


# Com e sem "+" e, no celular brasileiro, com e sem o nono dígito (phone_validator.variantes_numero).
def buscar_id_por_numero(numero: str, conn: sqlite3.Connection) -> int | None:
    variantes = variantes_numero(numero)
    if not variantes:
        return None
    marcadores = ", ".join("?" for _ in variantes)
    row = conn.execute(
        f"SELECT id FROM pessoas WHERE telefone IN ({marcadores}) AND mesclada_em_id IS NULL ORDER BY id LIMIT 1",
        variantes,
    ).fetchone()
    return row["id"] if row else None


# Item 3.27: o telefone não é único (mãe e filho, casal); quem mais tem o mesmo número, pelas mesmas variantes.
def listar_outras_pessoas_com_numero(numero: str, pessoa_id: int | None, conn: sqlite3.Connection) -> list:
    variantes = variantes_numero(numero)
    if not variantes:
        return []
    marcadores = ", ".join("?" for _ in variantes)
    return conn.execute(
        f"SELECT id, nome_completo FROM pessoas WHERE telefone IN ({marcadores}) AND id != ?"
        " AND mesclada_em_id IS NULL ORDER BY id",
        [*variantes, pessoa_id or 0],
    ).fetchall()


# Item 3.31: o mesmo aviso nas listas, com uma consulta só para todas as linhas (excluir = pessoa fora do aviso).
def anexar_outras_pessoas_com_numero(
    linhas: list[dict],
    campo_pessoa: str,
    conn: sqlite3.Connection,
    excluir: int | None = None,
    campo_telefone: str = "telefone",
) -> list[dict]:
    variantes = sorted({v for linha in linhas for v in variantes_numero(linha[campo_telefone] or "")})
    candidatos = []
    if variantes:
        marcadores = ", ".join("?" for _ in variantes)
        candidatos = conn.execute(
            f"SELECT id, nome_completo, telefone FROM pessoas WHERE telefone IN ({marcadores})"
            " AND mesclada_em_id IS NULL ORDER BY id",
            variantes,
        ).fetchall()
    for linha in linhas:
        proprias = set(variantes_numero(linha[campo_telefone] or ""))
        fora = {linha[campo_pessoa], excluir}
        linha["outras_pessoas_numero"] = [
            {"id": c["id"], "nome_completo": c["nome_completo"]}
            for c in candidatos
            if c["telefone"] in proprias and c["id"] not in fora
        ]
    return linhas


def listar_candidatas_duplicidade(
    cpf: str | None,
    email: str | None,
    primeiro_nome: str | None,
    telefones: list[str],
    ignorar_pessoa_id: int | None,
    conn: sqlite3.Connection,
) -> list:
    criterios: list[str] = []
    params: list = [ignorar_pessoa_id or 0]
    if cpf:
        criterios.append("p.cpf = ?")
        params.append(cpf)
    if email:
        criterios.append("lower(p.email) = ?")
        params.append(email)
    if primeiro_nome:
        criterios.append("normalize(p.nome_completo) LIKE normalize(?)")
        params.append(f"{primeiro_nome}%")
    if telefones:
        criterios.append(f"p.telefone IN ({', '.join('?' for _ in telefones)})")
        params.extend(telefones)
    if not criterios:
        return []
    return conn.execute(
        f"""
        SELECT p.id, p.nome_completo, p.cpf, p.email, p.telefone, p.data_nascimento,
               pa.id AS paciente_id, u.papel AS usuario_papel,
               EXISTS (
                   SELECT 1 FROM paciente_responsaveis r WHERE r.pessoa_id = p.id AND r.ativo = 1
               ) AS responsavel
        FROM pessoas p
        LEFT JOIN pacientes pa ON pa.pessoa_id = p.id
        LEFT JOIN usuarios u ON u.pessoa_id = p.id
        WHERE p.ativo = 1 AND p.id != ? AND ({" OR ".join(criterios)})
        ORDER BY p.nome_completo, p.id
        """,
        params,
    ).fetchall()


# Item 3.6: todos os cadastros que a lista de possíveis duplicidades compara entre si.
def listar_cadastros_para_duplicidade(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT p.id, p.nome_completo, p.cpf, p.email, p.telefone, p.data_nascimento,
               pa.id AS paciente_id, u.papel AS usuario_papel
        FROM pessoas p
        LEFT JOIN pacientes pa ON pa.pessoa_id = p.id
        LEFT JOIN usuarios u ON u.pessoa_id = p.id
        WHERE p.ativo = 1 AND p.mesclada_em_id IS NULL
        ORDER BY p.id
        """
    ).fetchall()


def listar_pares_nao_duplicados(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    linhas = conn.execute("SELECT pessoa_a_id, pessoa_b_id FROM pessoas_nao_duplicadas")
    return {(r["pessoa_a_id"], r["pessoa_b_id"]) for r in linhas}


def listar_marcas_nao_duplicidade(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT n.id, n.criado_em,
               a.id AS a_id, a.nome_completo AS a_nome_completo, a.data_nascimento AS a_data_nascimento,
               paa.id AS a_paciente_id, ua.papel AS a_usuario_papel,
               b.id AS b_id, b.nome_completo AS b_nome_completo, b.data_nascimento AS b_data_nascimento,
               pab.id AS b_paciente_id, ub.papel AS b_usuario_papel
        FROM pessoas_nao_duplicadas n
        JOIN pessoas a ON a.id = n.pessoa_a_id
        JOIN pessoas b ON b.id = n.pessoa_b_id
        LEFT JOIN pacientes paa ON paa.pessoa_id = a.id
        LEFT JOIN usuarios ua ON ua.pessoa_id = a.id
        LEFT JOIN pacientes pab ON pab.pessoa_id = b.id
        LEFT JOIN usuarios ub ON ub.pessoa_id = b.id
        ORDER BY n.criado_em DESC, n.id DESC
        """
    ).fetchall()


def buscar_marca_nao_duplicidade(marca_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM pessoas_nao_duplicadas WHERE id = ?", (marca_id,)).fetchone()


# Par já marcado não grava de novo e devolve None.
def inserir_nao_duplicidade(
    pessoa_a_id: int, pessoa_b_id: int, usuario_id: int | None, conn: sqlite3.Connection
) -> int | None:
    cursor = conn.execute(
        "INSERT INTO pessoas_nao_duplicadas (pessoa_a_id, pessoa_b_id, usuario_id) VALUES (?, ?, ?)"
        " ON CONFLICT (pessoa_a_id, pessoa_b_id) DO NOTHING",
        (pessoa_a_id, pessoa_b_id, usuario_id),
    )
    return cursor.lastrowid if cursor.rowcount else None


def apagar_nao_duplicidade(marca_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM pessoas_nao_duplicadas WHERE id = ?", (marca_id,))


# Item 25.6: pessoas que o profissional atende — pacientes com agendamento dele e responsáveis ativos desses pacientes.
_ATENDIDAS_PELO_USUARIO = """
    SELECT pa.pessoa_id FROM agendamentos ag JOIN pacientes pa ON pa.id = ag.paciente_id
    WHERE ag.usuario_id = :uid
    UNION
    SELECT pr.pessoa_id FROM agendamentos ag JOIN paciente_responsaveis pr ON pr.paciente_id = ag.paciente_id
    WHERE ag.usuario_id = :uid AND pr.ativo = 1
"""


def pessoa_atendida_por_usuario(pessoa_id: int, usuario_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        f"SELECT 1 WHERE :pid IN ({_ATENDIDAS_PELO_USUARIO})", {"pid": pessoa_id, "uid": usuario_id}
    ).fetchone()
    return row is not None


# Item 25.6: com profissional_id, o CPF só acha e só aparece (com o telefone) em quem ele atende; o nome acha todos.
def buscar_pessoas_autocomplete(termo: str, conn: sqlite3.Connection, profissional_id: int | None = None):
    return conn.execute(
        f"""
        SELECT p.id, p.nome_completo,
               CASE WHEN :uid IS NULL OR p.id IN ({_ATENDIDAS_PELO_USUARIO}) THEN p.cpf END AS cpf,
               CASE WHEN :uid IS NULL OR p.id IN ({_ATENDIDAS_PELO_USUARIO}) THEN p.telefone END AS telefone
        FROM pessoas p
        WHERE (
            normalize(p.nome_completo) LIKE normalize(:t)
            OR (p.cpf LIKE :t AND (:uid IS NULL OR p.id IN ({_ATENDIDAS_PELO_USUARIO})))
        ) AND p.ativo = 1
        ORDER BY p.nome_completo
        LIMIT 10
        """,
        {"t": f"%{termo}%", "uid": profissional_id},
    ).fetchall()


def criar_pessoa(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO pessoas
            (nome_completo, cpf, data_nascimento, sexo,
             telefone, email, logradouro, numero, complemento,
             bairro, cidade, estado, cep)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados.get("nome_completo"),
            dados.get("cpf") or None,
            dados.get("data_nascimento"),
            dados.get("sexo"),
            dados.get("telefone"),
            dados.get("email") or None,
            dados.get("logradouro"),
            dados.get("numero"),
            dados.get("complemento"),
            dados.get("bairro"),
            dados.get("cidade"),
            dados.get("estado"),
            dados.get("cep"),
        ),
    )
    return cur.lastrowid


def completar_campos_vazios(
    pessoa_id: int, cpf: str | None, telefone: str | None, email: str | None, conn: sqlite3.Connection
) -> None:
    conn.execute(
        """
        UPDATE pessoas SET
            cpf = COALESCE(NULLIF(cpf, ''), ?),
            telefone = COALESCE(NULLIF(telefone, ''), ?),
            email = COALESCE(NULLIF(email, ''), ?),
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (cpf, telefone, email, pessoa_id),
    )


def criar_paciente(pessoa_id: int, observacoes: str | None, conn: sqlite3.Connection, codigo: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO pacientes (pessoa_id, observacoes, codigo) VALUES (?, ?, ?)",
        (pessoa_id, observacoes, codigo),
    )
    return cur.lastrowid


def atualizar_pessoa(pessoa_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    # Atomicidade garantida pelo BEGIN IMMEDIATE do caller (services/pessoas.py).
    conn.execute(
        """
        UPDATE pessoas SET
            nome_completo = ?, cpf = ?, data_nascimento = ?,
            sexo = ?, telefone = ?, email = ?,
            logradouro = ?, numero = ?, complemento = ?,
            bairro = ?, cidade = ?, estado = ?, cep = ?,
            atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados.get("nome_completo"),
            dados.get("cpf") or None,
            dados.get("data_nascimento"),
            dados.get("sexo"),
            dados.get("telefone"),
            dados.get("email") or None,
            dados.get("logradouro"),
            dados.get("numero"),
            dados.get("complemento"),
            dados.get("bairro"),
            dados.get("cidade"),
            dados.get("estado"),
            dados.get("cep"),
            pessoa_id,
        ),
    )


def atualizar_telefone(pessoa_id: int, telefone: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pessoas SET telefone = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (telefone, pessoa_id),
    )


def atualizar_observacoes_paciente(
    paciente_id: int, observacoes: str | None, conn: sqlite3.Connection, codigo: str | None = None
) -> None:
    conn.execute(
        "UPDATE pacientes SET observacoes = ?, codigo = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (observacoes, codigo, paciente_id),
    )


def desativar_paciente(paciente_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pacientes SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (paciente_id,),
    )


def reativar_paciente(paciente_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pacientes SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (paciente_id,),
    )


def listar_responsaveis(paciente_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pr.id, pr.pessoa_id, pr.grau_proximidade, pr.principal,
               pe.nome_completo, pe.telefone, pe.email
        FROM paciente_responsaveis pr
        JOIN pessoas pe ON pe.id = pr.pessoa_id
        WHERE pr.paciente_id = ? AND pr.ativo = 1
        ORDER BY pr.principal DESC, pe.nome_completo
        """,
        (paciente_id,),
    ).fetchall()


def adicionar_responsavel(
    paciente_id: int,
    pessoa_id: int,
    grau: str,
    principal: bool,
    conn: sqlite3.Connection,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO paciente_responsaveis
            (paciente_id, pessoa_id, grau_proximidade, principal)
        VALUES (?, ?, ?, ?)
        """,
        (paciente_id, pessoa_id, grau, 1 if principal else 0),
    )
    return cur.lastrowid


def remover_responsavel(rel_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE paciente_responsaveis SET ativo = 0 WHERE id = ?", (rel_id,))


def buscar_vinculo_responsavel(paciente_id: int, pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, pessoa_id, grau_proximidade, principal, ativo
        FROM paciente_responsaveis
        WHERE paciente_id = ? AND pessoa_id = ?
        """,
        (paciente_id, pessoa_id),
    ).fetchone()


def reativar_responsavel(rel_id: int, grau: str, principal: bool, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE paciente_responsaveis
        SET ativo = 1, grau_proximidade = ?, principal = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (grau, 1 if principal else 0, rel_id),
    )


def tem_responsavel_principal(paciente_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM paciente_responsaveis
        WHERE paciente_id = ? AND principal = 1 AND ativo = 1
        """,
        (paciente_id,),
    ).fetchone()
    return row is not None


def buscar_responsavel_principal(paciente_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT pe.nome_completo, pe.cpf
        FROM paciente_responsaveis pr
        JOIN pessoas pe ON pe.id = pr.pessoa_id
        WHERE pr.paciente_id = ? AND pr.principal = 1 AND pr.ativo = 1
        """,
        (paciente_id,),
    ).fetchone()


def listar_pacientes_ativos_resumo(conn: sqlite3.Connection, usuario_id: int | None = None) -> list:
    clausulas = ["pa.ativo = 1"]
    params: list = []
    if usuario_id is not None:
        clausulas.append("EXISTS (SELECT 1 FROM agendamentos ag WHERE ag.paciente_id = pa.id AND ag.usuario_id = ?)")
        params.append(usuario_id)
    return conn.execute(
        f"""
        SELECT pa.id, pe.nome_completo, pe.telefone, pe.email
        FROM pacientes pa
        JOIN pessoas pe ON pe.id = pa.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY pe.nome_completo
        LIMIT 500
        """,
        params,
    ).fetchall()


def listar_anexos_paciente(paciente_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, data_aquisicao, nome_arquivo_original, mime_type, tamanho_bytes, caminho_preview
        FROM paciente_anexos WHERE paciente_id = ? ORDER BY data_aquisicao DESC, id DESC
        """,
        (paciente_id,),
    ).fetchall()


def inserir_anexo_paciente(dados: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO paciente_anexos
            (paciente_id, data_aquisicao, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
             caminho_arquivo, mime_type, tamanho_bytes, caminho_preview)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dados["paciente_id"],
            dados["data_aquisicao"],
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


def buscar_anexo_paciente_por_id(anexo_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, paciente_id, data_aquisicao, nome_arquivo_original, nome_arquivo_armazenado,
               caminho_arquivo, mime_type, tamanho_bytes, caminho_preview, criado_por, criado_em, atualizado_em
        FROM paciente_anexos WHERE id = ?
        """,
        (anexo_id,),
    ).fetchone()


def atualizar_data_aquisicao_anexo_paciente(anexo_id: int, data_aquisicao: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE paciente_anexos SET data_aquisicao = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (data_aquisicao, anexo_id),
    )


def remover_anexo_paciente(anexo_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM paciente_anexos WHERE id = ?", (anexo_id,))


def definir_principal(paciente_id: int, rel_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE paciente_responsaveis SET principal = 0 WHERE paciente_id = ?",
        (paciente_id,),
    )
    conn.execute(
        "UPDATE paciente_responsaveis SET principal = 1 WHERE id = ? AND paciente_id = ?",
        (rel_id, paciente_id),
    )
