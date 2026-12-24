import subprocess

import pytest

import scripts.check_backend_conformance as cbc

_SQL = "-- Migration 001: tabela de teste\nCREATE TABLE t (id INTEGER PRIMARY KEY);\n"


@pytest.fixture(autouse=True)
def _limpar_violacoes():
    cbc.violations.clear()
    cbc.warnings.clear()
    yield
    cbc.violations.clear()
    cbc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    # add() calcula path.relative_to(ROOT) e o git roda em ROOT -- o repositório sintético vive em tmp_path.
    monkeypatch.setattr(cbc, "ROOT", tmp_path)
    monkeypatch.setattr(cbc, "MIGRATIONS_DIR", tmp_path / "app" / "migrations")


def _git(tmp_path, *args):
    comando = ["git", "-c", "user.name=Teste", "-c", "user.email=teste@exemplo.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*comando, *args], cwd=tmp_path, check=True, capture_output=True)


def _migracao(tmp_path, nome, texto):
    pasta = tmp_path / "app" / "migrations"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_text(texto, encoding="utf-8", newline="\n")


def _versao(tmp_path, tag):
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", tag)
    _git(tmp_path, "tag", tag)


def _repositorio(tmp_path):
    _git(tmp_path, "init", "-q")
    _migracao(tmp_path, "001_teste.sql", _SQL)
    _versao(tmp_path, "v1.0.0")


def _violacoes():
    return [(v[0].replace("\\", "/"), v[2]) for v in cbc.violations["BR18"]]


def test_comentario_mudado_em_migration_da_tag_nao_e_violacao(tmp_path):
    _repositorio(tmp_path)
    _migracao(tmp_path, "001_teste.sql", _SQL.replace("teste\n", "teste (ver docs/archive/x.md)\n\n"))
    cbc.check_br18()
    assert _violacoes() == []


def test_sql_mudado_em_migration_da_tag_e_violacao(tmp_path):
    _repositorio(tmp_path)
    _migracao(tmp_path, "001_teste.sql", _SQL.replace("PRIMARY KEY", "PRIMARY KEY, nome TEXT"))
    cbc.check_br18()
    assert _violacoes() == [("app/migrations/001_teste.sql", "migration da v1.0.0 mudou fora de linha de comentário")]


def test_comentario_no_fim_da_linha_de_sql_conta_como_sql(tmp_path):
    _repositorio(tmp_path)
    _migracao(tmp_path, "001_teste.sql", _SQL.replace("KEY);", "KEY); -- chave"))
    cbc.check_br18()
    assert _violacoes() == [("app/migrations/001_teste.sql", "migration da v1.0.0 mudou fora de linha de comentário")]


def test_migration_da_tag_apagada_e_violacao(tmp_path):
    _repositorio(tmp_path)
    (tmp_path / "app" / "migrations" / "001_teste.sql").unlink()
    cbc.check_br18()
    assert _violacoes() == [("app/migrations/001_teste.sql", "migration da v1.0.0 apagada")]


def test_migration_nova_depois_da_tag_nao_e_violacao(tmp_path):
    _repositorio(tmp_path)
    _migracao(tmp_path, "002_nova.sql", "CREATE TABLE u (id INTEGER PRIMARY KEY);\n")
    _git(tmp_path, "add", "-A")
    cbc.check_br18()
    assert _violacoes() == []


def test_ultima_tag_e_a_maior_versao_e_nao_a_maior_em_ordem_alfabetica(tmp_path):
    _git(tmp_path, "init", "-q")
    _migracao(tmp_path, "001_teste.sql", _SQL)
    _versao(tmp_path, "v1.9.0")
    _migracao(tmp_path, "001_teste.sql", _SQL.replace("PRIMARY KEY", "PRIMARY KEY, nome TEXT"))
    _versao(tmp_path, "v1.10.0")
    cbc.check_br18()
    assert _violacoes() == []


def test_tag_fora_do_historico_do_head_nao_e_a_base(tmp_path):
    _repositorio(tmp_path)
    _migracao(tmp_path, "001_teste.sql", _SQL.replace("PRIMARY KEY", "PRIMARY KEY, nome TEXT"))
    _versao(tmp_path, "v2.0.0")
    _git(tmp_path, "checkout", "-q", "v1.0.0")
    cbc.check_br18()
    assert _violacoes() == []


def test_sem_tag_local_so_avisa(tmp_path):
    _git(tmp_path, "init", "-q")
    _migracao(tmp_path, "001_teste.sql", _SQL)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "inicio")
    cbc.check_br18()
    assert _violacoes() == []
    assert len(cbc.warnings["BR18"]) == 1
