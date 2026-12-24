from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_profissionais
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "usuario_id_legado;usuario_id_qion"


def _criar_usuario(db_conn, email="prof@t.com", ativo: int = 1) -> int:
    senha_hash = senha_hash_teste()
    cur = db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Profissional', ?)", (email,))
    pessoa_id = cur.lastrowid
    cur2 = db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (?, ?, ?, ?)",
        (pessoa_id, email, senha_hash, ativo),
    )
    db_conn.commit()
    return cur2.lastrowid


def test_mapeia_profissional_legado_para_usuario_qion(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn)
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, [f"1;{usuario_id}"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    assert repo_impl.resolver_id_qion("profissionais", "1", lote_id, db_conn) == usuario_id


def test_usuario_qion_inexistente_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, ["1;9999"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_qion" and "não existe" in o.mensagem for o in ocorrencias)


def test_usuario_qion_inativo_gera_erro(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario(db_conn, ativo=0)
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, [f"1;{usuario_id}"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_qion" and "inativo" in o.mensagem for o in ocorrencias)


def test_usuario_id_qion_nao_numerico_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, ["1;abc"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_qion" for o in ocorrencias)


def test_usuario_id_legado_duplicado_gera_erro(tmp_path, db_conn, lote_id):
    u1 = _criar_usuario(db_conn, email="a@t.com")
    u2 = _criar_usuario(db_conn, email="b@t.com")
    caminho = escrever_csv(
        tmp_path,
        "00_profissionais.csv",
        _CABECALHO,
        [
            f"1;{u1}",
            f"1;{u2}",
        ],
    )

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 1, "ignorados": 1}
    assert any(o.campo == "usuario_id_legado" and "duplicado" in o.mensagem for o in ocorrencias)
    assert repo_impl.resolver_id_qion("profissionais", "1", lote_id, db_conn) == u1


def test_usuario_id_legado_ausente_gera_erro(tmp_path, db_conn, lote_id):
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, [";1"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_legado" for o in ocorrencias)


def test_qualquer_papel_ativo_serve_como_dono_de_registro_clinico(tmp_path, db_conn, lote_id):
    """D5/critério de aceite: administrador, colaborador ou profissional — qualquer
    papel ativo é aceito, o mapeamento não restringe por papel."""
    u1 = _criar_usuario(db_conn, email="admin@t.com")
    db_conn.execute("UPDATE usuarios SET papel = 'administrador' WHERE id = ?", (u1,))
    db_conn.commit()
    caminho = escrever_csv(tmp_path, "00_profissionais.csv", _CABECALHO, [f"1;{u1}"])

    contagens, ocorrencias = loader_profissionais.carregar(caminho, lote_id, db_conn)

    assert contagens == {"mapeados": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
