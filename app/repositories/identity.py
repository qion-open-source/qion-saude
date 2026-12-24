import secrets
import sqlite3

import bcrypt

# E-mail fixo e reservado que identifica o usuário técnico do sistema (ator de
# auditoria de ações automatizadas — ver decisão D8 da integração de pagamentos).
# A identidade é resolvida por este e-mail, nunca por um id constante (o id do
# SQLite varia por ambiente conforme a ordem das migrations).
EMAIL_USUARIO_SISTEMA = "sistema@qion.local"


def contar_usuarios_ativos(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM usuarios WHERE ativo = 1").fetchone()[0]


def codigo_primeiro_acesso_usado(hash_codigo: str, conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT 1 FROM primeiro_acesso_codigos_usados WHERE hash_codigo = ?", (hash_codigo,)).fetchone()
    return row is not None


def registrar_uso_codigo_primeiro_acesso(hash_codigo: str, usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO primeiro_acesso_codigos_usados (hash_codigo, usuario_id) VALUES (?, ?)",
        (hash_codigo, usuario_id),
    )


def buscar_papel_por_id(usuario_id: int, conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    return row["papel"] if row else None


def buscar_pj_ativa_id(usuario_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT pj_ativa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    return row["pj_ativa_id"] if row else None


def buscar_id_administrador_ativo(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT id FROM usuarios WHERE papel = 'administrador' AND ativo = 1 LIMIT 1").fetchone()
    return row["id"] if row else None


def buscar_usuario_por_email(email: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT u.id, u.pessoa_id, u.email, u.senha_hash,
               u.ativo, u.requer_troca_senha,
               p.nome_completo, p.telefone
        FROM usuarios u
        JOIN pessoas p ON p.id = u.pessoa_id
        WHERE u.email = ?
        """,
        (email.strip().lower(),),
    ).fetchone()


def buscar_usuario_por_pessoa_id(pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT u.id, u.pessoa_id, u.email, u.papel, u.ativo, u.requer_troca_senha
        FROM usuarios u
        WHERE u.pessoa_id = ?
        """,
        (pessoa_id,),
    ).fetchone()


def criar_usuario_para_pessoa(pessoa_id: int, email: str, senha_hash: str, papel: str, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO usuarios (pessoa_id, email, senha_hash, papel, requer_troca_senha)
        VALUES (?, ?, ?, ?, 1)
        """,
        (pessoa_id, email, senha_hash, papel),
    )
    return cur.lastrowid


def buscar_usuario_por_id(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT u.id, u.pessoa_id, u.email, u.senha_hash,
               u.ativo, u.requer_troca_senha,
               p.nome_completo
        FROM usuarios u
        JOIN pessoas p ON p.id = u.pessoa_id
        WHERE u.id = ?
        """,
        (usuario_id,),
    ).fetchone()


def criar_pessoa_e_usuario(
    cpf: str,
    nome_completo: str,
    email: str,
    telefone: str,
    senha_hash: str,
    conn: sqlite3.Connection,
) -> int:
    # Duas escritas atômicas: atomicidade garantida pelo BEGIN IMMEDIATE do caller.
    cur = conn.execute(
        "INSERT INTO pessoas (cpf, nome_completo, email, telefone) VALUES (?, ?, ?, ?)",
        (cpf, nome_completo, email, telefone),
    )
    pessoa_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, ?, 'administrador')",
        (pessoa_id, email, senha_hash),
    )
    return cur2.lastrowid


def atualizar_senha(usuario_id: int, senha_hash: str, conn: sqlite3.Connection) -> None:
    # Campos de segurança atualizados juntos (exige BEGIN IMMEDIATE do caller); a versão derruba as outras sessões.
    conn.execute(
        """
        UPDATE usuarios
        SET senha_hash = ?, sessao_versao = sessao_versao + 1
        WHERE id = ?
        """,
        (senha_hash, usuario_id),
    )


def marcar_requer_troca_senha(usuario_id: int, valor: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET requer_troca_senha = ? WHERE id = ?",
        (valor, usuario_id),
    )


def buscar_sessao_versao(usuario_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT sessao_versao FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    return row["sessao_versao"] if row else None


def incrementar_sessao_versao(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE usuarios SET sessao_versao = sessao_versao + 1 WHERE id = ?", (usuario_id,))


def buscar_perfil_usuario(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT u.id, u.email,
               p.id AS pessoa_id, p.cpf, p.email AS email_pessoa, p.nome_completo, p.data_nascimento,
               p.sexo, p.telefone, p.cep, p.logradouro, p.numero,
               p.complemento, p.bairro, p.cidade, p.estado, p.logomarca_foto
        FROM usuarios u
        JOIN pessoas p ON p.id = u.pessoa_id
        WHERE u.id = ?
        """,
        (usuario_id,),
    ).fetchone()


def atualizar_perfil_usuario(usuario_id: int, pessoa_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    # Dois UPDATEs atômicos: atomicidade garantida pelo BEGIN IMMEDIATE do caller.
    conn.execute(
        """
        UPDATE pessoas SET
            nome_completo = ?, data_nascimento = ?, sexo = ?,
            email = ?, telefone = ?, cep = ?, logradouro = ?,
            numero = ?, complemento = ?, bairro = ?, cidade = ?,
            estado = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            dados["nome_completo"],
            dados.get("data_nascimento") or None,
            dados.get("sexo") or None,
            dados.get("email_pessoa") or dados["email"],
            dados.get("telefone") or None,
            dados.get("cep") or None,
            dados.get("logradouro") or None,
            dados.get("numero") or None,
            dados.get("complemento") or None,
            dados.get("bairro") or None,
            dados.get("cidade") or None,
            dados.get("estado") or None,
            pessoa_id,
        ),
    )
    conn.execute(
        "UPDATE usuarios SET email = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (dados["email"], usuario_id),
    )


def atualizar_logomarca_pf(usuario_id: int, caminho: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        UPDATE pessoas SET logomarca_foto = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)
        """,
        (caminho, usuario_id),
    )


def listar_horarios(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id, usuario_id, dia_semana, hora_inicio, hora_fim,
               duracao_padrao_minutos, ativo
        FROM usuario_horarios
        WHERE usuario_id = ?
        ORDER BY dia_semana
        """,
        (usuario_id,),
    ).fetchall()


def listar_horarios_ativos(usuario_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos
        FROM usuario_horarios
        WHERE usuario_id = ? AND ativo = 1
        ORDER BY dia_semana, hora_inicio
        """,
        (usuario_id,),
    ).fetchall()


def _filtros_usuarios(busca: str | None) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if busca:
        termo = f"%{busca}%"
        clausulas.append("(normalize(p.nome_completo) LIKE normalize(?) OR normalize(u.email) LIKE normalize(?))")
        params.extend([termo, termo])
    return clausulas, params


def contar_usuarios(conn: sqlite3.Connection, busca: str | None = None) -> int:
    clausulas, params = _filtros_usuarios(busca)
    return conn.execute(
        f"""
        SELECT COUNT(*) FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()[0]


def listar_usuarios(conn: sqlite3.Connection, busca: str | None = None, offset: int = 0, limit: int = 10) -> list:
    clausulas, params = _filtros_usuarios(busca)
    return conn.execute(
        f"""
        SELECT u.id, u.email, u.papel, u.ativo, p.nome_completo
        FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY p.nome_completo, u.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()


def buscar_usuario_com_papel_por_id(usuario_id: int, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT u.id, u.pessoa_id, u.email, u.papel, u.ativo, p.nome_completo, p.telefone
        FROM usuarios u JOIN pessoas p ON p.id = u.pessoa_id
        WHERE u.id = ?
        """,
        (usuario_id,),
    ).fetchone()


def ativar_usuario(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET ativo = 1, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (usuario_id,),
    )


def desativar_usuario(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET ativo = 0, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (usuario_id,),
    )


def transferir_administrador(atual_id: int, alvo_id: int, conn: sqlite3.Connection) -> None:
    # Ordem obrigatória — rebaixar antes de promover — para não violar
    # uq_usuarios_administrador_unico mesmo momentaneamente (migration 051).
    conn.execute(
        "UPDATE usuarios SET papel = 'colaborador', atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (atual_id,),
    )
    conn.execute(
        "UPDATE usuarios SET papel = 'administrador', atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (alvo_id,),
    )


def alterar_papel(usuario_id: int, papel: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE usuarios SET papel = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (papel, usuario_id),
    )


def listar_convites_pendentes(conn: sqlite3.Connection) -> list:
    return conn.execute(
        """
        SELECT c.id, c.email, c.papel, c.telefone, c.token, c.expira_em, c.criado_em,
               p.nome_completo AS pessoa_nome
        FROM convites_usuario c
        LEFT JOIN pessoas p ON p.id = c.pessoa_id
        WHERE c.usado_em IS NULL AND c.revogado_em IS NULL
        ORDER BY c.criado_em DESC
        """,
    ).fetchall()


def buscar_convite_pendente_por_email(email: str, conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT * FROM convites_usuario
        WHERE email = ? AND usado_em IS NULL AND revogado_em IS NULL
        ORDER BY criado_em DESC LIMIT 1
        """,
        (email,),
    ).fetchone()


def criar_convite(
    token: str,
    email: str,
    papel: str,
    telefone: str | None,
    criado_por: int,
    expira_em: str,
    conn: sqlite3.Connection,
    pessoa_id: int | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO convites_usuario (token, email, papel, telefone, criado_por, expira_em, pessoa_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (token, email, papel, telefone, criado_por, expira_em, pessoa_id),
    )
    return cur.lastrowid


def buscar_convite_por_token(token: str, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM convites_usuario WHERE token = ?", (token,)).fetchone()


def buscar_convite_por_id(convite_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM convites_usuario WHERE id = ?", (convite_id,)).fetchone()


def marcar_convite_usado(convite_id: int, usuario_criado_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE convites_usuario SET usado_em = CURRENT_TIMESTAMP, usuario_criado_id = ? WHERE id = ?",
        (usuario_criado_id, convite_id),
    )


def revogar_convite(convite_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE convites_usuario SET revogado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (convite_id,),
    )


def apagar_codigo_verificacao(token: str, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM codigos_verificacao_whatsapp WHERE token = ?", (token,))


def criar_codigo_verificacao(
    usuario_id: int,
    finalidade: str,
    token: str,
    codigo_hash: str,
    expira_em: str,
    conn: sqlite3.Connection,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO codigos_verificacao_whatsapp
            (usuario_id, finalidade, token, codigo_hash, expira_em)
        VALUES (?, ?, ?, ?, ?)
        """,
        (usuario_id, finalidade, token, codigo_hash, expira_em),
    )
    return cur.lastrowid


def buscar_tentativas_login(chave: str, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM tentativas_login WHERE chave = ?", (chave,)).fetchone()


def gravar_tentativas_login(chave: str, tentativas: int, bloqueado_ate: str | None, conn: sqlite3.Connection) -> None:
    conn.execute(
        """INSERT INTO tentativas_login (chave, tentativas, bloqueado_ate) VALUES (?, ?, ?)
           ON CONFLICT(chave) DO UPDATE SET tentativas = excluded.tentativas,
               bloqueado_ate = excluded.bloqueado_ate, atualizado_em = CURRENT_TIMESTAMP""",
        (chave, tentativas, bloqueado_ate),
    )


def apagar_tentativas_login(chave: str, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM tentativas_login WHERE chave = ?", (chave,))


def apagar_tentativas_login_antigas(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM tentativas_login WHERE atualizado_em < datetime('now', '-1 day')")


def contar_codigos_verificacao_na_ultima_hora(usuario_id: int, finalidade: str, conn: sqlite3.Connection) -> int:
    return conn.execute(
        """SELECT COUNT(*) FROM codigos_verificacao_whatsapp
           WHERE usuario_id = ? AND finalidade = ? AND criado_em >= datetime('now', '-1 hour')""",
        (usuario_id, finalidade),
    ).fetchone()[0]


def invalidar_codigos_verificacao_pendentes(usuario_id: int, agora: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE codigos_verificacao_whatsapp SET expira_em = ? WHERE usuario_id = ? AND usado_em IS NULL",
        (agora, usuario_id),
    )


def apagar_codigos_verificacao_antigos(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM codigos_verificacao_whatsapp WHERE criado_em < datetime('now', '-1 day')")


def buscar_codigo_verificacao_por_token(token: str, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM codigos_verificacao_whatsapp WHERE token = ?", (token,)).fetchone()


def buscar_codigo_verificacao_por_id(codigo_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM codigos_verificacao_whatsapp WHERE id = ?", (codigo_id,)).fetchone()


def buscar_ultimo_codigo_verificacao_por_email(email: str, conn: sqlite3.Connection):
    return conn.execute(
        """SELECT c.* FROM codigos_verificacao_whatsapp c
           JOIN usuarios u ON u.id = c.usuario_id
           WHERE lower(u.email) = lower(?) AND c.usado_em IS NULL
           ORDER BY c.id DESC LIMIT 1""",
        (email.strip(),),
    ).fetchone()


def reservar_tentativa_codigo_verificacao(codigo_id: int, maximo: int, conn: sqlite3.Connection) -> bool:
    cur = conn.execute(
        """UPDATE codigos_verificacao_whatsapp SET tentativas = tentativas + 1
           WHERE id = ? AND usado_em IS NULL AND tentativas < ?""",
        (codigo_id, maximo),
    )
    return cur.rowcount == 1


def marcar_codigo_verificacao_usado(codigo_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE codigos_verificacao_whatsapp SET usado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (codigo_id,),
    )


def criar_pessoa_e_usuario_com_papel(
    cpf: str,
    nome_completo: str,
    email: str,
    telefone: str,
    senha_hash: str,
    papel: str,
    conn: sqlite3.Connection,
) -> int:
    cur = conn.execute(
        "INSERT INTO pessoas (cpf, nome_completo, email, telefone) VALUES (?, ?, ?, ?)",
        (cpf, nome_completo, email, telefone),
    )
    pessoa_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, ?, ?)",
        (pessoa_id, email, senha_hash, papel),
    )
    return cur2.lastrowid


def hash_bcrypt_inutilizavel() -> str:
    # Hash de uma senha aleatória descartada: nunca corresponde a nenhuma senha
    # real. rounds=4 (mínimo do bcrypt) porque este hash jamais é verificado —
    # o login barrado antes da checagem de senha (usuário técnico por ativo=0;
    # usuário recém-criado por requer_troca_senha + fluxo de código de
    # verificação). Custo de verificação é irrelevante aqui.
    return bcrypt.hashpw(secrets.token_hex(32).encode(), bcrypt.gensalt(rounds=4)).decode()


def obter_usuario_sistema(conn: sqlite3.Connection) -> int:
    # Provisionamento tardio (get-or-create idempotente): a linha do usuário
    # técnico só passa a existir em ambientes que de fato disparam uma ação
    # automatizada (webhook de pagamento) — nenhuma migration a semeia, então
    # nenhum banco de teste é afetado. papel='colaborador' (menor privilégio,
    # não colide com o índice único de administrador) + ativo=0 (login barrado).
    row = conn.execute("SELECT id FROM usuarios WHERE email = ?", (EMAIL_USUARIO_SISTEMA,)).fetchone()
    if row:
        return row["id"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Relê dentro da trava: evita corrida entre dois webhooks concorrentes
        # criando o mesmo usuário técnico (colidiria no UNIQUE de usuarios.email).
        row = conn.execute("SELECT id FROM usuarios WHERE email = ?", (EMAIL_USUARIO_SISTEMA,)).fetchone()
        if row:
            conn.commit()
            return row["id"]
        cur = conn.execute(
            "INSERT INTO pessoas (cpf, nome_completo, email, telefone, ativo) VALUES (?, ?, ?, NULL, 1)",
            ("SISTEMA-QION", "Sistema automático", EMAIL_USUARIO_SISTEMA),
        )
        cur2 = conn.execute(
            "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel, ativo) VALUES (?, ?, ?, 'colaborador', 0)",
            (cur.lastrowid, EMAIL_USUARIO_SISTEMA, hash_bcrypt_inutilizavel()),
        )
        conn.commit()
        return cur2.lastrowid
    except Exception:
        conn.rollback()
        raise


def salvar_horarios(usuario_id: int, horarios: list[dict], conn: sqlite3.Connection) -> None:
    # DELETE + INSERTs atômicos: atomicidade garantida pelo BEGIN IMMEDIATE do caller.
    conn.execute("DELETE FROM usuario_horarios WHERE usuario_id = ?", (usuario_id,))
    for h in horarios:
        conn.execute(
            """
            INSERT INTO usuario_horarios
                (usuario_id, dia_semana, hora_inicio, hora_fim,
                 duracao_padrao_minutos, ativo)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                usuario_id,
                h["dia_semana"],
                h["hora_inicio"],
                h["hora_fim"],
                h.get("duracao_padrao_minutos", 30),
                1 if h.get("ativo", True) else 0,
            ),
        )
