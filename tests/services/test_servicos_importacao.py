import sqlite3
from unittest.mock import patch

import pytest

from app.services import servicos_importacao as svc


def _csv(linhas: list[str]) -> bytes:
    return ("codigo;descricao\n" + "\n".join(linhas)).encode("utf-8")


# ── validar_arquivo ───────────────────────────────────────────────────────────


def test_validar_arquivo_tamanho_excedido():
    tamanho = 2 * 1024 * 1024 + 1
    erro = svc.validar_arquivo("arquivo.csv", tamanho)
    assert erro is not None
    assert "grande" in erro.lower() or "mb" in erro.lower() or "kb" in erro.lower()


def test_validar_arquivo_valido_retorna_none():
    erro = svc.validar_arquivo("arquivo.csv", 1000)
    assert erro is None


def test_validar_arquivo_extensao_invalida_retorna_erro():
    erro = svc.validar_arquivo("arquivo.txt", 100)
    assert erro is not None
    assert "extensão" in erro.lower() or "csv" in erro.lower()


# ── analisar_para_preview ─────────────────────────────────────────────────────


def test_analisar_preview_codigo_novo(db_conn):
    conteudo = _csv(["A001;Serviço Novo"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1
    assert resultado["atualizados"] == 0


def test_analisar_preview_codigo_inativo_vai_para_erros(db_conn):
    db_conn.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('I001', 'Inativo', 0)")
    db_conn.commit()
    conteudo = _csv(["I001;Tentativa de Importar Inativo"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) >= 1


# ── executar ──────────────────────────────────────────────────────────────────


def test_executar_insere_novo(db_conn):
    conteudo = _csv(["B001;Novo Serviço"])
    resultado = svc.executar(conteudo, db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    assert resultado.atualizados == 0
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='B001'").fetchone()
    assert row is not None


def test_executar_upsert_atualiza_existente(db_conn):
    db_conn.execute("INSERT INTO servicos (codigo, descricao, ativo) VALUES ('U001', 'Original', 1)")
    db_conn.commit()
    conteudo = _csv(["U001;Atualizado"])
    resultado = svc.executar(conteudo, db_conn)
    assert resultado.ok is True
    assert resultado.atualizados == 1
    assert resultado.inseridos == 0
    row = db_conn.execute("SELECT descricao FROM servicos WHERE codigo='U001'").fetchone()
    assert row["descricao"] == "Atualizado"


def test_executar_rollback_em_falha_de_banco(db_conn):
    # SV-04: exceções genéricas (não sqlite3.IntegrityError) propagam em vez de virar
    # texto de erro interno exposto ao usuário — mas o rollback ainda precisa ocorrer.
    conteudo = _csv(["R001;Serviço de Rollback"])
    with patch("app.repositories.servicos.upsert_servico", side_effect=RuntimeError("banco falhou")):
        with pytest.raises(RuntimeError, match="banco falhou"):
            svc.executar(conteudo, db_conn)
    count = db_conn.execute("SELECT COUNT(*) FROM servicos WHERE codigo='R001'").fetchone()[0]
    assert count == 0


def test_executar_integrity_error_retorna_motivo_amigavel(db_conn):
    conteudo = _csv(["R001;Serviço com conflito"])
    with patch(
        "app.repositories.servicos.upsert_servico",
        side_effect=sqlite3.IntegrityError("UNIQUE constraint failed: servicos.codigo"),
    ):
        resultado = svc.executar(conteudo, db_conn)
    assert resultado.ok is False
    assert "UNIQUE constraint" not in resultado.motivo
    count = db_conn.execute("SELECT COUNT(*) FROM servicos WHERE codigo='R001'").fetchone()[0]
    assert count == 0
