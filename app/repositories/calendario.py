import sqlite3
import time
from datetime import date, timedelta

_cache_datas: dict[tuple, tuple[set, float]] = {}
_CACHE_TTL = 300  # 5 minutos


def _invalidar_cache() -> None:
    _cache_datas.clear()


def _pascoa(ano: int) -> date:
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    L = (32 + 2 * e + 2 * i - h - k) % 7  # nome canônico do algoritmo de Meeus/Jones/Butcher
    m = (a + 11 * h + 22 * L) // 451
    month, day = divmod(114 + h + L - 7 * m, 31)
    return date(ano, month, day + 1)


def _expandir_fixo(padrao: str, ano_inicio: int, ano_fim: int) -> list[str]:
    mes, dia = (int(p) for p in padrao.split("-"))
    resultado = []
    for ano in range(ano_inicio, ano_fim + 1):
        try:
            resultado.append(date(ano, mes, dia).isoformat())
        except ValueError:
            pass  # 29/02 em ano não bissexto
    return resultado


def _expandir_movel(padrao: str, ano_inicio: int, ano_fim: int) -> list[str]:
    # formato: PASCOA, PASCOA+N ou PASCOA-N
    resto = padrao.upper().replace("PASCOA", "").strip()
    offset = int(resto) if resto else 0
    resultado = []
    for ano in range(ano_inicio, ano_fim + 1):
        resultado.append((_pascoa(ano) + timedelta(days=offset)).isoformat())
    return resultado


def _filtros_eventos(apenas_ativos: bool, busca: str | None) -> tuple[str, list]:
    filtros: list[str] = []
    params: list = []
    if apenas_ativos:
        filtros.append("ativo = 1")
    if busca:
        termo = f"%{busca}%"
        filtros.append("(normalize(titulo) LIKE normalize(?) OR padrao LIKE ? OR data_programada LIKE ?)")
        params.extend([termo, termo, termo])
    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    return where, params


def contar_eventos(apenas_ativos: bool, conn: sqlite3.Connection, busca: str | None = None) -> int:
    where, params = _filtros_eventos(apenas_ativos, busca)
    return conn.execute(f"SELECT COUNT(*) FROM calendario {where}", params).fetchone()[0]


def listar_eventos(
    apenas_ativos: bool,
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    _ORDER = """
        ORDER BY
            CASE tipo WHEN 'FIXO' THEN 0 WHEN 'MOVEL' THEN 1 ELSE 2 END,
            CASE WHEN padrao IS NULL THEN 1 ELSE 0 END,
            padrao,
            data_programada
    """
    _SELECT = "SELECT id, titulo, tipo, padrao, data_programada, ativo, criado_em FROM calendario"
    where, params = _filtros_eventos(apenas_ativos, busca)
    return conn.execute(f"{_SELECT} {where} {_ORDER} LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()


def buscar_por_id(evento_id: int, conn: sqlite3.Connection):
    return conn.execute(
        "SELECT id, titulo, tipo, padrao, data_programada, ativo FROM calendario WHERE id = ?",
        (evento_id,),
    ).fetchone()


def criar_evento(
    criado_por: int,
    titulo: str,
    tipo: str,
    padrao: str | None,
    data_programada: str,
    conn: sqlite3.Connection,
) -> int:
    _invalidar_cache()
    cur = conn.execute(
        "INSERT INTO calendario (criado_por, titulo, tipo, padrao, data_programada) VALUES (?, ?, ?, ?, ?)",
        (criado_por, titulo, tipo, padrao, data_programada),
    )
    return cur.lastrowid


def atualizar_evento(
    evento_id: int,
    titulo: str,
    tipo: str,
    padrao: str | None,
    data_programada: str,
    conn: sqlite3.Connection,
) -> None:
    _invalidar_cache()
    conn.execute(
        """UPDATE calendario
           SET titulo = ?, tipo = ?, padrao = ?, data_programada = ?,
               atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (titulo, tipo, padrao, data_programada, evento_id),
    )


def definir_ativo(evento_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    _invalidar_cache()
    conn.execute(
        """UPDATE calendario
           SET ativo = ?, atualizado_em = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (1 if ativo else 0, evento_id),
    )


def buscar_eventos_por_titulo_e_data(
    chaves: list[tuple[str, str]], conn: sqlite3.Connection
) -> dict[tuple[str, str], dict]:
    resultado: dict[tuple[str, str], dict] = {}
    for titulo, data_programada in chaves:
        row = conn.execute(
            "SELECT id, ativo FROM calendario WHERE normalize(titulo) = normalize(?) AND data_programada = ?",
            (titulo, data_programada),
        ).fetchone()
        if row:
            resultado[(titulo, data_programada)] = {"id": row["id"], "ativo": row["ativo"]}
    return resultado


def upsert_evento(dados: dict, conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT id FROM calendario WHERE normalize(titulo) = normalize(?) AND data_programada = ?",
        (dados["titulo"], dados["data_programada"]),
    ).fetchone()
    if row:
        atualizar_evento(
            row["id"],
            dados["titulo"],
            dados["tipo"],
            dados.get("padrao") or None,
            dados["data_programada"],
            conn,
        )
    else:
        criar_evento(
            dados.get("criado_por"),
            dados["titulo"],
            dados["tipo"],
            dados.get("padrao") or None,
            dados["data_programada"],
            conn,
        )


def datas_bloqueadas(data_inicio: str, data_fim: str, conn: sqlite3.Connection) -> set[str]:
    key = (data_inicio, data_fim)
    cached = _cache_datas.get(key)
    if cached and time.monotonic() - cached[1] < _CACHE_TTL:
        return cached[0]

    resultado = _computar_datas_bloqueadas(data_inicio, data_fim, conn)
    _cache_datas[key] = (resultado, time.monotonic())
    return resultado


def _computar_datas_bloqueadas(data_inicio: str, data_fim: str, conn: sqlite3.Connection) -> set[str]:
    resultado: set[str] = set()

    # Ramo PONTUAL — datas específicas (comportamento original)
    rows = conn.execute(
        """
        SELECT data_programada FROM calendario
        WHERE ativo = 1 AND tipo = 'PONTUAL'
          AND data_programada >= ?
          AND data_programada <= ?
        """,
        (data_inicio, data_fim),
    ).fetchall()
    resultado.update(row[0] for row in rows)

    # Anos cobertos pelo intervalo da consulta
    ano_inicio = int(data_inicio[:4])
    ano_fim = int(data_fim[:4])

    # Ramos FIXO e MOVEL — expande para cada ano no intervalo
    rows = conn.execute("SELECT tipo, padrao FROM calendario WHERE ativo = 1 AND tipo IN ('FIXO', 'MOVEL')").fetchall()

    for row in rows:
        tipo, padrao = row[0], row[1]
        if tipo == "FIXO":
            candidatas = _expandir_fixo(padrao, ano_inicio, ano_fim)
        else:
            candidatas = _expandir_movel(padrao, ano_inicio, ano_fim)
        resultado.update(d for d in candidatas if data_inicio <= d <= data_fim)

    return resultado
