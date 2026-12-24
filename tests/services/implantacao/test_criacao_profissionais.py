import importlib

import pytest

from app.repositories import identity as repo_identity
from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_profissionais, parser
from tests.conftest import criar_usuario_com_papel
from tests.services.concorrencia import outro_pedido_na_leitura
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "usuario_id_legado;nome_completo;email;cpf"
_CPF = "52998224725"
_CPF_2 = "11144477735"


def _svc():
    return importlib.import_module("app.services.implantacao.criacao_profissionais")


def _lista(tmp_path, linhas: list[str]):
    return escrever_csv(tmp_path, "profissionais.csv", _CABECALHO, linhas)


def _contar(db_conn, tabela: str) -> int:
    return db_conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


@pytest.fixture
def admin_id(db_conn):
    return criar_usuario_com_papel(db_conn, "administrador", "admin@t.com")


def _pessoa_com_cpf(db_conn, cpf: str) -> int:
    cur = db_conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('ANA SOUZA', ?)", (cpf,))
    db_conn.commit()
    return cur.lastrowid


def test_lista_valida_planeja_criacao(tmp_path, db_conn):
    svc = _svc()
    linhas, erros = svc.ler_lista(_lista(tmp_path, ["10; Ana Souza ;ANA@T.COM;"]))

    assert erros == []
    assert [(x.chave, x.nome, x.email, x.cpf) for x in linhas] == [("10", "ANA SOUZA", "ana@t.com", None)]
    assert svc.planejar(linhas, db_conn) == []
    assert linhas[0].situacao == "novo"


def test_lista_recusa_linha_sem_email(tmp_path):
    linhas, erros = _svc().ler_lista(_lista(tmp_path, ["10;Ana;;"]))

    assert linhas == []
    assert erros == ["linha 2: email: E-mail é obrigatório"]


def test_lista_recusa_email_invalido(tmp_path):
    linhas, erros = _svc().ler_lista(_lista(tmp_path, ["10;Ana;ana-sem-arroba;"]))

    assert linhas == []
    assert erros == ["linha 2: email: E-mail inválido"]


def test_lista_recusa_chave_email_e_cpf_repetidos(tmp_path):
    linhas, erros = _svc().ler_lista(
        _lista(tmp_path, [f"10;Ana;ana@t.com;{_CPF}", f"10;Bia;ANA@t.com;{_CPF}", "11;Caio;caio@t.com;"])
    )

    assert [x.chave for x in linhas] == ["10", "11"]
    assert erros == [
        "linha 3: usuario_id_legado: repetido (linha 2)",
        "linha 3: email: repetido (linha 2)",
        "linha 3: cpf: repetido (linha 2)",
    ]


def test_lista_recusa_nome_vazio_e_cpf_invalido(tmp_path):
    linhas, erros = _svc().ler_lista(_lista(tmp_path, ["10;;ana@t.com;", "11;Bia;bia@t.com;12345678900"]))

    assert linhas == []
    assert erros == [
        "linha 2: nome_completo: campo obrigatório ausente",
        "linha 3: cpf: CPF inválido",
    ]


def test_lista_sem_chave_e_erro(tmp_path):
    linhas, erros = _svc().ler_lista(_lista(tmp_path, [";Ana;ana@t.com;"]))

    assert linhas == []
    assert erros == ["linha 2: usuario_id_legado: campo obrigatório ausente"]


def test_lista_so_com_cabecalho_e_erro(tmp_path):
    caminho = tmp_path / "profissionais.csv"
    caminho.write_bytes((_CABECALHO + "\n").encode("utf-8"))

    linhas, erros = _svc().ler_lista(caminho)

    assert linhas == []
    assert erros == ["lista sem profissionais"]


def test_lista_com_aspas_no_cabecalho_e_crlf_e_aceita(tmp_path):
    caminho = tmp_path / "profissionais.csv"
    caminho.write_bytes(b'"usuario_id_legado";"nome_completo";"email";"cpf"\r\n"10";"Ana Souza";"ana@t.com";""\r\n')

    linhas, erros = _svc().ler_lista(caminho)

    assert len(linhas) == 1
    assert erros == []


def test_cabecalho_errado_levanta_erro_de_arquivo(tmp_path):
    caminho = escrever_csv(tmp_path, "profissionais.csv", "usuario_id_legado;nome;email", ["10;Ana;ana@t.com"])

    with pytest.raises(parser.ErroArquivoPacote, match="cabeçalho inválido"):
        _svc().ler_lista(caminho)


def test_email_de_usuario_ativo_vira_existente(tmp_path, db_conn):
    svc = _svc()
    usuario_id = criar_usuario_com_papel(db_conn, "profissional", "ana@t.com")
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;"]))

    assert svc.planejar(linhas, db_conn) == []
    assert (linhas[0].situacao, linhas[0].usuario_id) == ("existente", usuario_id)


def test_email_de_usuario_inativo_e_erro(tmp_path, db_conn):
    svc = _svc()
    usuario_id = criar_usuario_com_papel(db_conn, "profissional", "ana@t.com")
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (usuario_id,))
    db_conn.commit()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;"]))

    assert svc.planejar(linhas, db_conn) == [
        "linha 2: email: usuário já cadastrado e inativo; reative em /identity/usuarios antes de rodar de novo"
    ]


def test_cpf_de_pessoa_sem_usuario_reaproveita_pessoa(tmp_path, db_conn):
    svc = _svc()
    pessoa_id = _pessoa_com_cpf(db_conn, _CPF)
    linhas, _ = svc.ler_lista(_lista(tmp_path, [f"10;Ana;ana@t.com;{_CPF}"]))

    assert svc.planejar(linhas, db_conn) == []
    assert (linhas[0].situacao, linhas[0].pessoa_id) == ("novo (pessoa já cadastrada)", pessoa_id)


def test_cpf_de_pessoa_com_usuario_de_outro_email_e_erro(tmp_path, db_conn):
    svc = _svc()
    usuario_id = criar_usuario_com_papel(db_conn, "profissional", "outra@t.com")
    db_conn.execute(
        "UPDATE pessoas SET cpf = ? WHERE id = (SELECT pessoa_id FROM usuarios WHERE id = ?)", (_CPF_2, usuario_id)
    )
    db_conn.commit()
    linhas, _ = svc.ler_lista(_lista(tmp_path, [f"10;Ana;ana@t.com;{_CPF_2}"]))

    assert svc.planejar(linhas, db_conn) == ["linha 2: cpf: já pertence a um usuário com outro e-mail"]


def test_executar_cria_usuario_ativo_sem_senha_e_auditado(tmp_path, db_conn, admin_id):
    svc = _svc()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana Souza;ana@t.com;"]))
    svc.planejar(linhas, db_conn)

    svc.executar(linhas, db_conn)

    usuario = db_conn.execute(
        "SELECT u.*, p.nome_completo, p.cpf, p.email AS email_pessoa FROM usuarios u "
        "JOIN pessoas p ON p.id = u.pessoa_id WHERE u.id = ?",
        (linhas[0].usuario_id,),
    ).fetchone()
    assert (usuario["ativo"], usuario["papel"], usuario["requer_troca_senha"]) == (1, "profissional", 1)
    assert usuario["senha_hash"].startswith("$2b$04$")
    assert (usuario["nome_completo"], usuario["cpf"], usuario["email_pessoa"]) == ("ANA SOUZA", None, "ana@t.com")
    assert linhas[0].situacao == "criado"
    auditados = db_conn.execute(
        "SELECT entidade, entidade_id, usuario_id FROM log_auditoria WHERE acao = 'CREATE' ORDER BY id"
    ).fetchall()
    assert [tuple(x) for x in auditados] == [
        ("pessoas", usuario["pessoa_id"], admin_id),
        ("usuarios", linhas[0].usuario_id, admin_id),
    ]


def test_executar_nao_envia_mensagem_nem_registra_optin(tmp_path, db_conn, admin_id):
    svc = _svc()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;", "11;Bia;bia@t.com;"]))
    svc.planejar(linhas, db_conn)

    svc.executar(linhas, db_conn)

    assert _contar(db_conn, "mensagem_fila") == 0
    assert _contar(db_conn, "wapp_optin") == 0
    assert _contar(db_conn, "codigos_verificacao_whatsapp") == 0


def test_executar_sem_administrador_nao_grava(tmp_path, db_conn):
    svc = _svc()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;"]))
    svc.planejar(linhas, db_conn)

    with pytest.raises(ValueError, match="administrador ativo"):
        svc.executar(linhas, db_conn)

    assert _contar(db_conn, "usuarios") == 0
    assert _contar(db_conn, "pessoas") == 0


def test_executar_administrador_desativado_por_outro_pedido_nao_grava(tmp_path, db_conn, admin_id, monkeypatch):
    svc = _svc()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;"]))
    svc.planejar(linhas, db_conn)
    pessoas_antes = _contar(db_conn, "pessoas")
    outro_pedido_na_leitura(
        monkeypatch,
        repo_identity,
        "buscar_id_administrador_ativo",
        db_conn,
        "UPDATE usuarios SET ativo = 0 WHERE id = ?",
        (admin_id,),
    )

    with pytest.raises(ValueError, match="administrador ativo"):
        svc.executar(linhas, db_conn)

    assert _contar(db_conn, "usuarios") == 1
    assert _contar(db_conn, "pessoas") == pessoas_antes


def test_executar_nao_duplica_existente(tmp_path, db_conn, admin_id):
    svc = _svc()
    existente_id = criar_usuario_com_papel(db_conn, "profissional", "ana@t.com")
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;", "11;Bia;bia@t.com;"]))
    svc.planejar(linhas, db_conn)

    svc.executar(linhas, db_conn)

    assert _contar(db_conn, "usuarios") == 3
    assert [(x.situacao, x.usuario_id == existente_id) for x in linhas] == [("existente", True), ("criado", False)]


def test_executar_reaproveita_pessoa_do_cpf(tmp_path, db_conn, admin_id):
    svc = _svc()
    pessoa_id = _pessoa_com_cpf(db_conn, _CPF)
    pessoas_antes = _contar(db_conn, "pessoas")
    linhas, _ = svc.ler_lista(_lista(tmp_path, [f"10;Ana;ana@t.com;{_CPF}"]))
    svc.planejar(linhas, db_conn)

    svc.executar(linhas, db_conn)

    assert _contar(db_conn, "pessoas") == pessoas_antes
    pessoa_do_usuario = db_conn.execute(
        "SELECT pessoa_id FROM usuarios WHERE id = ?", (linhas[0].usuario_id,)
    ).fetchone()[0]
    assert pessoa_do_usuario == pessoa_id
    assert linhas[0].situacao == "criado (pessoa já cadastrada)"


def test_usuario_criado_serve_ao_de_para(tmp_path, db_conn, admin_id, lote_id):
    svc = _svc()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana Souza;ana@t.com;"]))
    svc.planejar(linhas, db_conn)
    svc.executar(linhas, db_conn)
    usuario_id = linhas[0].usuario_id
    de_para = escrever_csv(tmp_path, "00_profissionais.csv", "usuario_id_legado;usuario_id_qion", [f"10;{usuario_id}"])

    contagens, _ = loader_profissionais.carregar(de_para, lote_id, db_conn)

    assert contagens == {"mapeados": 1, "ignorados": 0}
    assert usuario_id in [x["id"] for x in repo_impl.buscar_usuarios_ativos("ana souza", db_conn)]


def test_ler_conteudo_devolve_erro_por_linha():
    conteudo = f"{_CABECALHO}\n10;Ana;ana@t.com;\n11;;bia@t.com;\n".encode()

    linhas, erros = _svc().ler_conteudo("Arquivo", conteudo)

    assert [x.chave for x in linhas] == ["10"]
    assert [(e.numero, e.campo, e.motivo) for e in erros] == [(3, "nome_completo", "campo obrigatório ausente")]


def test_conferir_no_banco_devolve_erro_por_linha(tmp_path, db_conn):
    svc = _svc()
    usuario_id = criar_usuario_com_papel(db_conn, "profissional", "ana@t.com")
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (usuario_id,))
    db_conn.commit()
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;", "11;Bia;bia@t.com;"]))

    erros = svc.conferir_no_banco(linhas, db_conn)

    assert [(e.numero, e.campo) for e in erros] == [(2, "email")]
    assert linhas[1].situacao == "novo"


def test_executar_com_ator_audita_em_nome_dele_sem_exigir_administrador(tmp_path, db_conn):
    svc = _svc()
    ator_id = criar_usuario_com_papel(db_conn, "colaborador", "colab@t.com")
    linhas, _ = svc.ler_lista(_lista(tmp_path, ["10;Ana;ana@t.com;"]))
    svc.planejar(linhas, db_conn)

    svc.executar(linhas, db_conn, ator_id=ator_id, origem="importacao")

    auditados = db_conn.execute(
        "SELECT entidade, usuario_id, origem FROM log_auditoria WHERE acao = 'CREATE' ORDER BY id"
    ).fetchall()
    assert [tuple(x) for x in auditados] == [("pessoas", ator_id, "importacao"), ("usuarios", ator_id, "importacao")]
