import json
import sqlite3

import pytest

from app.services import auditoria as svc


def _seed_usuario(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Admin', '11111111111', 'admin@teste.com')")
    cur = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'admin@teste.com', 'x', 'administrador')"
    )
    conn.commit()
    return cur.lastrowid


def _ultimo_registro(conn):
    row = conn.execute("SELECT * FROM log_auditoria ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


# ── CREATE ────────────────────────────────────────────────────────────────────


def test_registrar_create_grava_dados_depois_sem_antes(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "CREATE",
        "pacientes",
        42,
        antes=None,
        depois={"nome_completo": "Fulano"},
    )
    registro = _ultimo_registro(db_conn)
    assert registro["acao"] == "CREATE"
    assert registro["entidade"] == "pacientes"
    assert registro["entidade_id"] == 42
    assert registro["dados_antes"] is None
    assert json.loads(registro["dados_depois"]) == {"nome_completo": "Fulano"}


# ── UPDATE — diff ─────────────────────────────────────────────────────────────


def test_registrar_update_grava_somente_campos_alterados(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "UPDATE",
        "pacientes",
        42,
        antes={"nome_completo": "Fulano", "telefone": "123"},
        depois={"nome_completo": "Fulano de Tal", "telefone": "123"},
    )
    registro = _ultimo_registro(db_conn)
    assert json.loads(registro["dados_antes"]) == {"nome_completo": "Fulano"}
    assert json.loads(registro["dados_depois"]) == {"nome_completo": "Fulano de Tal"}


def test_registrar_update_diff_vazio_nao_grava(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "UPDATE",
        "pacientes",
        42,
        antes={"nome_completo": "Fulano"},
        depois={"nome_completo": "Fulano"},
    )
    assert db_conn.execute("SELECT COUNT(*) FROM log_auditoria").fetchone()[0] == 0


# ── DELETE / SOFT_DELETE — snapshot completo ─────────────────────────────────


def test_registrar_delete_grava_snapshot_completo_sem_depois(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "DELETE",
        "prontuarios",
        7,
        antes={"id": 7, "conteudo": "texto clínico"},
        depois=None,
    )
    registro = _ultimo_registro(db_conn)
    assert json.loads(registro["dados_antes"]) == {"id": 7, "conteudo": "texto clínico"}
    assert registro["dados_depois"] is None


def test_registrar_soft_delete_usa_acao_correta(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "SOFT_DELETE",
        "usuarios",
        usuario_id,
        antes={"ativo": 1},
        depois=None,
    )
    registro = _ultimo_registro(db_conn)
    assert registro["acao"] == "SOFT_DELETE"


# ── Mascaramento ──────────────────────────────────────────────────────────────


def test_registrar_mascara_senha_hash(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(
        db_conn,
        usuario_id,
        "CREATE",
        "usuarios",
        99,
        antes=None,
        depois={"email": "x@y.com", "senha_hash": "hash-secreto"},
    )
    registro = _ultimo_registro(db_conn)
    depois = json.loads(registro["dados_depois"])
    assert depois["senha_hash"] == "***"
    assert depois["email"] == "x@y.com"


def test_registrar_acao_invalida_rejeita(db_conn):
    usuario_id = _seed_usuario(db_conn)
    with pytest.raises(ValueError):
        svc.registrar(db_conn, usuario_id, "PATCH", "pacientes", 1, depois={"a": 1})


# ── Imutabilidade (triggers da migration 053) ────────────────────────────────


def test_log_auditoria_update_bloqueado_por_trigger(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(db_conn, usuario_id, "CREATE", "pacientes", 1, depois={"a": 1})
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute("UPDATE log_auditoria SET acao = 'DELETE' WHERE id = 1")


def test_log_auditoria_delete_bloqueado_por_trigger(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(db_conn, usuario_id, "CREATE", "pacientes", 1, depois={"a": 1})
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute("DELETE FROM log_auditoria WHERE id = 1")


# ── Integridade — FK RESTRICT ─────────────────────────────────────────────────


def test_usuario_com_historico_auditoria_nao_pode_ser_deletado_fisicamente(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(db_conn, usuario_id, "CREATE", "pacientes", 1, depois={"a": 1})
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute("DELETE FROM usuarios WHERE id = ?", (usuario_id,))


# ── listar_auditoria ──────────────────────────────────────────────────────────


def test_listar_auditoria_retorna_registros_com_paginacao(db_conn):
    usuario_id = _seed_usuario(db_conn)
    for i in range(3):
        svc.registrar(db_conn, usuario_id, "CREATE", "pacientes", i, depois={"a": i})
    resultado = svc.listar_auditoria({}, db_conn, pagina=1, por_pagina=10)
    assert resultado["paginacao"]["total"] == 3
    assert len(resultado["registros"]) == 3
    assert resultado["registros"][0]["usuario_nome"] == "Admin"


def test_listar_auditoria_filtra_por_entidade(db_conn):
    usuario_id = _seed_usuario(db_conn)
    svc.registrar(db_conn, usuario_id, "CREATE", "pacientes", 1, depois={"a": 1})
    svc.registrar(db_conn, usuario_id, "CREATE", "prontuarios", 1, depois={"a": 1})
    resultado = svc.listar_auditoria({"entidade": "prontuarios"}, db_conn, pagina=1)
    assert resultado["paginacao"]["total"] == 1
    assert resultado["registros"][0]["entidade"] == "prontuarios"


# ── Item 1.111: lista e dicionário gravados como JSON ─────────────────────────


def test_registrar_grava_lista_de_dicionarios_como_json(db_conn):
    usuario_id = _seed_usuario(db_conn)
    servicos = [{"servico_id": 3, "quantidade": 1, "valor": 150.0}]
    depois = {"status": "agendado", "servicos": servicos}
    svc.registrar(db_conn, usuario_id, "CREATE", "agendamentos", 7, depois=depois)
    registro = _ultimo_registro(db_conn)
    assert json.loads(registro["dados_depois"]) == depois
    sql = "SELECT json_extract(dados_depois, '$.servicos[0].servico_id') FROM log_auditoria WHERE id = ?"
    assert db_conn.execute(sql, (registro["id"],)).fetchone()[0] == 3


def test_registrar_update_grava_as_listas_alteradas_como_json(db_conn):
    usuario_id = _seed_usuario(db_conn)
    antes = {"status": "agendado", "servicos": [{"servico_id": 3, "quantidade": 1}]}
    depois = {"status": "agendado", "servicos": [{"servico_id": 3, "quantidade": 2}]}
    svc.registrar(db_conn, usuario_id, "UPDATE", "agendamentos", 7, antes=antes, depois=depois)
    registro = _ultimo_registro(db_conn)
    assert json.loads(registro["dados_antes"]) == {"servicos": [{"servico_id": 3, "quantidade": 1}]}
    assert json.loads(registro["dados_depois"]) == {"servicos": [{"servico_id": 3, "quantidade": 2}]}


def test_registrar_dicionario_aninhado_vira_json_e_o_que_o_json_nao_grava_vira_texto(db_conn):
    from datetime import date

    usuario_id = _seed_usuario(db_conn)
    depois = {"resumo": {"contagens": {"pacientes": 2}, "quando": date(2026, 11, 27), "ids": (1, 2)}}
    svc.registrar(db_conn, usuario_id, "CREATE", "implantacao_lotes", 1, depois=depois)
    registro = _ultimo_registro(db_conn)
    esperado = {"resumo": {"contagens": {"pacientes": 2}, "quando": "2026-11-27", "ids": [1, 2]}}
    assert json.loads(registro["dados_depois"]) == esperado
