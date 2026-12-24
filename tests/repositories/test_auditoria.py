import sqlite3

import pytest

from app.repositories import auditoria as repo


def _criar_usuario(conn, n: int, nome: str) -> int:
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)",
        (nome, f"{n:011d}", f"user{n}@t.com"),
    )
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    cur = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, ?, 'x')",
        (pessoa_id, f"user{n}@t.com"),
    )
    conn.commit()
    return cur.lastrowid


def _registro(**overrides) -> dict:
    base = {
        "usuario_id": None,
        "acao": "CREATE",
        "entidade": "pessoas",
        "entidade_id": 1,
        "dados_antes": None,
        "dados_depois": '{"nome": "x"}',
        "origem": "ui",
    }
    base.update(overrides)
    return base


def _inserir_com_criado_em(conn, criado_em: str, **overrides) -> int:
    registro = _registro(**overrides)
    cur = conn.execute(
        """
        INSERT INTO log_auditoria
            (usuario_id, acao, entidade, entidade_id, dados_antes, dados_depois, origem, criado_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            registro["usuario_id"],
            registro["acao"],
            registro["entidade"],
            registro["entidade_id"],
            registro["dados_antes"],
            registro["dados_depois"],
            registro["origem"],
            criado_em,
        ),
    )
    conn.commit()
    return cur.lastrowid


def test_inserir_insere_e_retorna_lastrowid(db_conn):
    reg_id = repo.inserir(_registro(), db_conn)
    db_conn.commit()
    assert reg_id == 1
    row = db_conn.execute("SELECT * FROM log_auditoria WHERE id = ?", (reg_id,)).fetchone()
    assert row["entidade"] == "pessoas"
    assert row["dados_depois"] == '{"nome": "x"}'


def test_inserir_acao_invalida_levanta_integrity_error(db_conn):
    with pytest.raises(sqlite3.IntegrityError):
        repo.inserir(_registro(acao="PATCH"), db_conn)


def test_inserir_origem_invalida_levanta_integrity_error(db_conn):
    with pytest.raises(sqlite3.IntegrityError):
        repo.inserir(_registro(origem="cli"), db_conn)


def test_contar_e_listar_sem_filtro_retorna_tudo(db_conn):
    repo.inserir(_registro(entidade="pessoas"), db_conn)
    repo.inserir(_registro(entidade="servicos"), db_conn)
    db_conn.commit()
    assert repo.contar({}, db_conn) == 2
    assert len(repo.listar({}, db_conn, offset=0, limit=10)) == 2


def test_filtro_usuario_id(db_conn):
    u1 = _criar_usuario(db_conn, 1, "Um")
    u2 = _criar_usuario(db_conn, 2, "Dois")
    repo.inserir(_registro(usuario_id=u1), db_conn)
    repo.inserir(_registro(usuario_id=u2), db_conn)
    db_conn.commit()
    assert repo.contar({"usuario_id": u1}, db_conn) == 1
    assert repo.listar({"usuario_id": u1}, db_conn)[0]["usuario_id"] == u1


def test_filtro_entidade(db_conn):
    repo.inserir(_registro(entidade="pessoas"), db_conn)
    repo.inserir(_registro(entidade="servicos"), db_conn)
    db_conn.commit()
    assert repo.contar({"entidade": "servicos"}, db_conn) == 1
    assert repo.listar({"entidade": "servicos"}, db_conn)[0]["entidade"] == "servicos"


def test_filtro_acao(db_conn):
    repo.inserir(_registro(acao="CREATE"), db_conn)
    repo.inserir(_registro(acao="DELETE"), db_conn)
    db_conn.commit()
    assert repo.contar({"acao": "DELETE"}, db_conn) == 1
    assert repo.listar({"acao": "DELETE"}, db_conn)[0]["acao"] == "DELETE"


def test_filtro_origem(db_conn):
    repo.inserir(_registro(origem="ui"), db_conn)
    repo.inserir(_registro(origem="webhook"), db_conn)
    db_conn.commit()
    assert repo.contar({"origem": "webhook"}, db_conn) == 1
    assert repo.listar({"origem": "webhook"}, db_conn)[0]["origem"] == "webhook"


def test_filtro_data_inicio(db_conn):
    _inserir_com_criado_em(db_conn, "2026-01-01T10:00:00")
    _inserir_com_criado_em(db_conn, "2026-02-01T10:00:00")
    assert repo.contar({"data_inicio": "2026-01-15"}, db_conn) == 1
    assert repo.listar({"data_inicio": "2026-01-15"}, db_conn)[0]["criado_em"] == "2026-02-01T10:00:00"


def test_filtro_data_fim(db_conn):
    _inserir_com_criado_em(db_conn, "2026-01-01T10:00:00")
    _inserir_com_criado_em(db_conn, "2026-02-01T10:00:00")
    assert repo.contar({"data_fim": "2026-01-15"}, db_conn) == 1
    assert repo.listar({"data_fim": "2026-01-15"}, db_conn)[0]["criado_em"] == "2026-01-01T10:00:00"


def test_filtro_data_fim_sem_t_inclui_ate_23_59_59(db_conn):
    _inserir_com_criado_em(db_conn, "2026-01-15T23:50:00")
    assert repo.contar({"data_fim": "2026-01-15"}, db_conn) == 1
    assert len(repo.listar({"data_fim": "2026-01-15"}, db_conn)) == 1


def test_listar_traz_usuario_nome_via_left_join(db_conn):
    usuario_id = _criar_usuario(db_conn, 1, "Fulano de Tal")
    repo.inserir(_registro(usuario_id=usuario_id), db_conn)
    db_conn.commit()
    linha = repo.listar({}, db_conn)[0]
    assert linha["usuario_nome"] == "Fulano de Tal"


def test_listar_usuario_id_none_nao_e_excluido_pelo_left_join(db_conn):
    repo.inserir(_registro(usuario_id=None), db_conn)
    db_conn.commit()
    linhas = repo.listar({}, db_conn)
    assert len(linhas) == 1
    assert linhas[0]["usuario_nome"] is None


def test_listar_paginacao_offset_limit(db_conn):
    for i in range(5):
        _inserir_com_criado_em(db_conn, f"2026-01-0{i + 1}T10:00:00")
    pagina1 = repo.listar({}, db_conn, offset=0, limit=2)
    pagina2 = repo.listar({}, db_conn, offset=2, limit=2)
    assert len(pagina1) == 2
    assert len(pagina2) == 2
    assert {r["id"] for r in pagina1}.isdisjoint({r["id"] for r in pagina2})


def test_listar_ordenacao_criado_em_desc_id_desc(db_conn):
    _inserir_com_criado_em(db_conn, "2026-01-01T10:00:00")
    _inserir_com_criado_em(db_conn, "2026-01-01T10:00:00")
    _inserir_com_criado_em(db_conn, "2026-02-01T10:00:00")
    linhas = repo.listar({}, db_conn, offset=0, limit=10)
    criados = [r["criado_em"] for r in linhas]
    assert criados == sorted(criados, reverse=True)
    empatados = [r["id"] for r in linhas if r["criado_em"] == "2026-01-01T10:00:00"]
    assert empatados == sorted(empatados, reverse=True)


# Dia 29/10/2026 de Brasília = de 2026-10-29 03:00:00 a 2026-10-30 02:59:59 em UTC.
_BORDA_29_10_UTC = [
    ("2026-10-29 02:59:59", False),
    ("2026-10-29 03:00:00", True),
    ("2026-10-30 01:10:00", True),
    ("2026-10-30 02:59:59", True),
    ("2026-10-30 03:00:00", False),
]


def test_filtro_periodo_le_o_dia_de_brasilia_sobre_criado_em_utc(db_conn):
    for criado_em, _ in _BORDA_29_10_UTC:
        _inserir_com_criado_em(db_conn, criado_em)
    filtros = {"data_inicio": "2026-10-29", "data_fim": "2026-10-29"}
    esperados = {c for c, dentro in _BORDA_29_10_UTC if dentro}
    assert repo.contar(filtros, db_conn) == 3
    assert {r["criado_em"] for r in repo.listar(filtros, db_conn)} == esperados
