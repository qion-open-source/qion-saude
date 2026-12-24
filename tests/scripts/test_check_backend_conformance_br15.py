import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    yield
    cbc.violations.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) -- os fixtures sintéticos vivem em tmp_path.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


def _preparar(monkeypatch, tmp_path, migration, mascarados='{"senha_hash", "api_key_cifrada"}'):
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    (pasta / "090_teste.sql").write_text(migration, encoding="utf-8")
    auditoria = tmp_path / "auditoria.py"
    auditoria.write_text(f"CAMPOS_MASCARADOS = {mascarados}\n", encoding="utf-8")
    monkeypatch.setattr(cbc, "MIGRATIONS_DIR", pasta)
    monkeypatch.setattr(cbc, "AUDITORIA_PY", auditoria)


def _violacoes():
    return [(v[0].replace("\\", "/"), v[1]) for v in cbc.violations["BR15"]]


def test_coluna_cifrada_fora_da_lista_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "CREATE TABLE t (\n    id INTEGER,\n    token_webhook_cifrado TEXT\n);\n")
    cbc.check_br15()
    assert _violacoes() == [("migrations/090_teste.sql", 3)]


def test_coluna_cifrada_na_lista_nao_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "CREATE TABLE t (\n    api_key_cifrada TEXT NOT NULL\n);\n")
    cbc.check_br15()
    assert _violacoes() == []


def test_nome_em_comentario_sql_nao_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "-- segredo_cifrado usa o Fernet\nCREATE TABLE t (id INTEGER);\n")
    cbc.check_br15()
    assert _violacoes() == []


def test_alter_table_em_maiusculas_e_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "ALTER TABLE t ADD COLUMN CHAVE_CIFRADA TEXT;\n")
    cbc.check_br15()
    assert _violacoes() == [("migrations/090_teste.sql", 1)]


def test_noqa_br15_suprime_violacao(tmp_path, monkeypatch):
    _preparar(monkeypatch, tmp_path, "ALTER TABLE t ADD COLUMN chave_cifrada TEXT;  -- noqa: BR15 — teste\n")
    cbc.check_br15()
    assert _violacoes() == []
