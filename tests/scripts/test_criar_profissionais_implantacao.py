import importlib
import sqlite3

import pytest

from app import database
from tests.conftest import criar_usuario_com_papel

_CABECALHO = "usuario_id_legado;nome_completo;email;cpf"


def _script():
    return importlib.import_module("scripts.criar_profissionais_implantacao")


@pytest.fixture
def banco(db_path_arquivo, monkeypatch):
    def _conectar():
        conn = sqlite3.connect(str(db_path_arquivo), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.create_function("normalize", 1, database._normalize_str)
        return conn

    monkeypatch.setattr(database, "get_connection", _conectar)
    conn = _conectar()
    criar_usuario_com_papel(conn, "administrador", "admin@t.com")
    yield conn
    conn.close()


def _lista(tmp_path, linhas: list[str]):
    caminho = tmp_path / "profissionais.csv"
    caminho.write_bytes((_CABECALHO + "\n" + "\n".join(linhas) + "\n").encode("utf-8"))
    return caminho


def _usuarios(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]


def test_simulacao_nao_grava(tmp_path, banco, capsys):
    codigo = _script().main(["--lista", str(_lista(tmp_path, ["10;Ana;ana@t.com;"]))])

    saida = capsys.readouterr().out
    assert codigo == 0
    assert _usuarios(banco) == 1
    assert "Modo: simulação (nada foi gravado)" in saida
    assert "10;-;ana@t.com;novo" in saida


def test_executar_grava_e_mostra_o_id(tmp_path, banco, capsys):
    codigo = _script().main(["--lista", str(_lista(tmp_path, ["10;Ana;ana@t.com;"])), "--executar"])

    saida = capsys.readouterr().out
    usuario_id = banco.execute("SELECT id FROM usuarios WHERE email = 'ana@t.com'").fetchone()[0]
    assert codigo == 0
    assert f"10;{usuario_id};ana@t.com;criado" in saida
    assert "Total: 1 (novos: 1, já existentes: 0)" in saida


def test_erro_na_lista_nao_grava_nada(tmp_path, banco, capsys):
    lista = _lista(tmp_path, ["10;Ana;ana@t.com;", "11;Bia;;"])

    codigo = _script().main(["--lista", str(lista), "--executar"])

    saida = capsys.readouterr().out
    assert codigo == 1
    assert _usuarios(banco) == 1
    assert "ERRO: linha 3: email: E-mail é obrigatório" in saida
    assert "Nada foi gravado: 1 erro(s) na lista." in saida


def test_segunda_execucao_nao_duplica(tmp_path, banco, capsys):
    lista = _lista(tmp_path, ["10;Ana;ana@t.com;"])
    _script().main(["--lista", str(lista), "--executar"])
    capsys.readouterr()

    codigo = _script().main(["--lista", str(lista), "--executar"])

    saida = capsys.readouterr().out
    assert codigo == 0
    assert _usuarios(banco) == 2
    assert "Total: 1 (novos: 0, já existentes: 1)" in saida


def test_lista_inexistente(tmp_path, banco, capsys):
    codigo = _script().main(["--lista", str(tmp_path / "nao_existe.csv")])

    assert codigo == 1
    assert "ERRO: lista não encontrada" in capsys.readouterr().out


def test_cabecalho_errado(tmp_path, banco, capsys):
    lista = tmp_path / "profissionais.csv"
    lista.write_bytes(b"usuario_id_legado;nome;email\n10;Ana;ana@t.com\n")

    codigo = _script().main(["--lista", str(lista)])

    assert codigo == 1
    assert "cabeçalho inválido" in capsys.readouterr().out
