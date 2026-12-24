import importlib

import pytest

from tests.conftest import criar_usuario_com_papel

_CABECALHO = "usuario_id_legado;nome_completo;email;cpf"
_CPF = "52998224725"


def _svc():
    return importlib.import_module("app.services.profissionais_importacao")


def _csv(*linhas: str) -> bytes:
    return "\n".join([_CABECALHO, *linhas]).encode("utf-8")


def _contar(db_conn, tabela: str) -> int:
    return db_conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


@pytest.fixture
def admin_id(db_conn):
    return criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")


def test_validar_arquivo_recusa_extensao_e_tamanho():
    svc = _svc()

    assert svc.validar_arquivo("lista.csv", 10) is None
    assert "Extensão inválida" in svc.validar_arquivo("lista.xlsx", 10)
    assert "Limite: 2 MB" in svc.validar_arquivo("lista.csv", 2 * 1024 * 1024 + 1)


def test_preview_conta_novos_ja_cadastrados_erros_e_avisos(db_conn, admin_id):
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('BIA LIMA', ?)", (_CPF,))
    db_conn.commit()

    ctx = _svc().analisar_para_preview(
        _csv("1;Admin;admin@t.com;", f"2;Bia Lima;bia@t.com;{_CPF}", "3;Caio;caio@t.com;", "4;Davi;;"), db_conn
    )

    assert (ctx["novos"], ctx["atualizados"], ctx["total_validas"]) == (2, 1, 3)
    assert [(e.numero, e.campo) for e in ctx["erros"]] == [(5, "email")]
    assert [a["numero"] for a in ctx["avisos"]] == [3]


def test_preview_cabecalho_errado_e_erro_do_arquivo(db_conn):
    ctx = _svc().analisar_para_preview(b"nome;email\nAna;ana@t.com\n", db_conn)

    assert ctx == {
        "erro_arquivo": "Arquivo: cabeçalho inválido. Esperado: 'usuario_id_legado;nome_completo;email;cpf'."
    }


def test_preview_so_com_cabecalho_e_erro_do_arquivo(db_conn):
    assert _svc().analisar_para_preview(_csv(), db_conn) == {"erro_arquivo": "O arquivo não tem nenhum profissional."}


def test_executar_grava_so_as_linhas_validas_em_nome_de_quem_importa(db_conn, admin_id):
    inativo_id = criar_usuario_com_papel(db_conn, "profissional", "velho@t.com")
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (inativo_id,))
    db_conn.commit()
    usuarios_antes = _contar(db_conn, "usuarios")

    resultado = _svc().executar(
        _csv("1;Ana;ana@t.com;", "2;Velho;velho@t.com;", "3;Admin;admin@t.com;", "1;Repetida;outra@t.com;"),
        db_conn,
        admin_id,
    )

    assert (resultado.ok, resultado.inseridos, resultado.atualizados) == (True, 1, 1)
    assert [(e.numero, e.campo) for e in resultado.erros] == [(3, "email"), (5, "usuario_id_legado")]
    assert _contar(db_conn, "usuarios") == usuarios_antes + 1
    criado = db_conn.execute(
        "SELECT papel, ativo, requer_troca_senha FROM usuarios WHERE email = 'ana@t.com'"
    ).fetchone()
    assert tuple(criado) == ("profissional", 1, 1)
    auditados = db_conn.execute(
        "SELECT DISTINCT usuario_id, origem FROM log_auditoria WHERE acao = 'CREATE' AND entidade = 'usuarios'"
    ).fetchall()
    assert [tuple(x) for x in auditados] == [(admin_id, "importacao")]


def test_executar_nao_muda_usuario_ja_cadastrado(db_conn, admin_id):
    antes = tuple(db_conn.execute("SELECT * FROM usuarios WHERE id = ?", (admin_id,)).fetchone())

    resultado = _svc().executar(_csv("1;Outro Nome;ADMIN@t.com;"), db_conn, admin_id)

    assert (resultado.ok, resultado.inseridos, resultado.atualizados) == (True, 0, 1)
    assert tuple(db_conn.execute("SELECT * FROM usuarios WHERE id = ?", (admin_id,)).fetchone()) == antes


def test_executar_cabecalho_errado_nao_grava(db_conn, admin_id):
    usuarios_antes = _contar(db_conn, "usuarios")

    resultado = _svc().executar(b"nome;email\nAna;ana@t.com\n", db_conn, admin_id)

    assert resultado.ok is False
    assert "cabeçalho inválido" in resultado.motivo
    assert _contar(db_conn, "usuarios") == usuarios_antes
