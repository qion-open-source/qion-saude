import sqlite3

from app.utils import periodo_em_utc


def inserir(registro: dict, conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        INSERT INTO log_auditoria
            (usuario_id, acao, entidade, entidade_id, dados_antes, dados_depois, origem)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            registro["usuario_id"],
            registro["acao"],
            registro["entidade"],
            registro["entidade_id"],
            registro["dados_antes"],
            registro["dados_depois"],
            registro["origem"],
        ),
    )
    return cur.lastrowid


def _filtros_auditoria(filtros: dict) -> tuple[list[str], list]:
    clausulas = ["1=1"]
    params: list = []
    if filtros.get("usuario_id"):
        clausulas.append("l.usuario_id = ?")
        params.append(filtros["usuario_id"])
    if filtros.get("entidade"):
        clausulas.append("l.entidade = ?")
        params.append(filtros["entidade"])
    if filtros.get("acao"):
        clausulas.append("l.acao = ?")
        params.append(filtros["acao"])
    if filtros.get("origem"):
        clausulas.append("l.origem = ?")
        params.append(filtros["origem"])
    inicio_utc, fim_utc = periodo_em_utc(filtros.get("data_inicio"), filtros.get("data_fim"))
    if inicio_utc:
        clausulas.append("l.criado_em >= ?")
        params.append(inicio_utc)
    if fim_utc:
        clausulas.append("l.criado_em < ?")
        params.append(fim_utc)
    return clausulas, params


def contar(filtros: dict, conn: sqlite3.Connection) -> int:
    clausulas, params = _filtros_auditoria(filtros)
    return conn.execute(
        f"""
        SELECT COUNT(*)
        FROM log_auditoria l
        WHERE {" AND ".join(clausulas)}
        """,
        params,
    ).fetchone()[0]


def listar(filtros: dict, conn: sqlite3.Connection, offset: int = 0, limit: int = 10) -> list:
    clausulas, params = _filtros_auditoria(filtros)
    return conn.execute(
        f"""
        SELECT l.id, l.usuario_id, l.acao, l.entidade, l.entidade_id,
               l.dados_antes, l.dados_depois, l.origem, l.criado_em,
               p.nome_completo AS usuario_nome
        FROM log_auditoria l
        LEFT JOIN usuarios u ON u.id = l.usuario_id
        LEFT JOIN pessoas p ON p.id = u.pessoa_id
        WHERE {" AND ".join(clausulas)}
        ORDER BY l.criado_em DESC, l.id DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()
