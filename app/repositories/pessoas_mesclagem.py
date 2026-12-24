import json
import sqlite3

# Nomes de tabela e coluna vêm só das constantes de app/services/pessoas_mesclagem.py, nunca de entrada do usuário.


def buscar_pessoa_completa(pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()


def buscar_paciente_completo_por_pessoa(pessoa_id: int, conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM pacientes WHERE pessoa_id = ?", (pessoa_id,)).fetchone()


def buscar_destino_da_pessoa(pessoa_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT mesclada_em_id FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    return row["mesclada_em_id"] if row else None


def buscar_destino_do_paciente(paciente_id: int, conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT mesclado_em_id FROM pacientes WHERE id = ?", (paciente_id,)).fetchone()
    return row["mesclado_em_id"] if row else None


def contar_vinculo(tabela: str, coluna: str, valor: int, conn: sqlite3.Connection) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {tabela} WHERE {coluna} = ?", (valor,)).fetchone()[0]


def listar_ids_vinculo(tabela: str, coluna: str, valor: int, conn: sqlite3.Connection) -> list[int]:
    return [r["id"] for r in conn.execute(f"SELECT id FROM {tabela} WHERE {coluna} = ? ORDER BY id", (valor,))]


def trocar_dono(tabela: str, coluna: str, de: int, para: int, conn: sqlite3.Connection) -> None:
    conn.execute(f"UPDATE {tabela} SET {coluna} = ? WHERE {coluna} = ?", (para, de))


def listar_responsaveis_envolvidos(pessoa_id: int, paciente_id: int | None, conn: sqlite3.Connection) -> list:
    return conn.execute(
        "SELECT * FROM paciente_responsaveis WHERE pessoa_id = ? OR paciente_id = ? ORDER BY id",
        (pessoa_id, paciente_id),
    ).fetchall()


def buscar_responsavel_do_par(paciente_id: int, pessoa_id: int, ignorar_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT * FROM paciente_responsaveis WHERE paciente_id = ? AND pessoa_id = ? AND id != ?",
        (paciente_id, pessoa_id, ignorar_id),
    ).fetchone()


def tem_outra_principal(paciente_id: int, ignorar_id: int, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM paciente_responsaveis WHERE paciente_id = ? AND principal = 1 AND ativo = 1 AND id != ?",
        (paciente_id, ignorar_id),
    ).fetchone()
    return row is not None


def gravar_responsavel(
    rel_id: int, paciente_id: int, pessoa_id: int, principal: int, ativo: int, conn: sqlite3.Connection
) -> None:
    conn.execute(
        """
        UPDATE paciente_responsaveis
        SET paciente_id = ?, pessoa_id = ?, principal = ?, ativo = ?, atualizado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (paciente_id, pessoa_id, principal, ativo, rel_id),
    )


def apagar_responsavel(rel_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM paciente_responsaveis WHERE id = ?", (rel_id,))


def listar_consentimentos(pessoa_id: int, conn: sqlite3.Connection) -> list:
    return conn.execute("SELECT * FROM wapp_optin WHERE pessoa_id = ? ORDER BY id", (pessoa_id,)).fetchall()


def apagar_consentimento(optin_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM wapp_optin WHERE id = ?", (optin_id,))


def apagar_nao_duplicidades_da_pessoa(pessoa_id: int, conn: sqlite3.Connection) -> list[dict]:
    filtro = "WHERE pessoa_a_id = ? OR pessoa_b_id = ?"
    consulta = f"SELECT * FROM pessoas_nao_duplicadas {filtro} ORDER BY id"
    apagadas = [dict(r) for r in conn.execute(consulta, (pessoa_id, pessoa_id))]
    conn.execute(f"DELETE FROM pessoas_nao_duplicadas {filtro}", (pessoa_id, pessoa_id))
    return apagadas


def apagar_clientes_gateway_da_pessoa(pessoa_id: int, conn: sqlite3.Connection) -> list[dict]:
    consulta = "SELECT * FROM pessoa_gateway_clientes WHERE pessoa_id = ? ORDER BY id"
    apagados = [dict(r) for r in conn.execute(consulta, (pessoa_id,))]
    conn.execute("DELETE FROM pessoa_gateway_clientes WHERE pessoa_id = ?", (pessoa_id,))
    return apagados


def mudar_pessoa_do_paciente(paciente_id: int, pessoa_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pacientes SET pessoa_id = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (pessoa_id, paciente_id),
    )


def gravar_paciente_mantido(paciente_id: int, observacoes: str | None, ativo: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pacientes SET observacoes = ?, ativo = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (observacoes, ativo, paciente_id),
    )


def marcar_paciente_mesclado(paciente_id: int, mantido_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pacientes SET ativo = 0, mesclado_em_id = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (mantido_id, paciente_id),
    )


def limpar_cpf(pessoa_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE pessoas SET cpf = NULL WHERE id = ?", (pessoa_id,))


def gravar_pessoa_mantida(pessoa_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    # As chaves de dados são os campos de pessoas definidos no serviço.
    atribuicoes = ", ".join(f"{campo} = ?" for campo in dados)
    conn.execute(
        f"UPDATE pessoas SET {atribuicoes}, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (*dados.values(), pessoa_id),
    )


def marcar_pessoa_mesclada(pessoa_id: int, mantida_id: int, conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE pessoas SET ativo = 0, mesclada_em_id = ?, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?",
        (mantida_id, pessoa_id),
    )


def listar_chaves_quebradas(conn: sqlite3.Connection) -> list:
    return conn.execute("PRAGMA foreign_key_check").fetchall()


def buscar_marca_da_mesclagem(pessoa_id: int, conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        "SELECT dados_depois FROM log_auditoria WHERE acao = 'SOFT_DELETE' AND entidade = 'pessoas' "
        "AND entidade_id = ? ORDER BY id DESC LIMIT 1",
        (pessoa_id,),
    ).fetchone()
    return json.loads(row["dados_depois"]) if row and row["dados_depois"] else None
