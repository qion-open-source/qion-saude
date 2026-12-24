import pytest

from app.repositories import implantacao as repo_impl
from app.services.implantacao import loader_documentos
from tests.conftest import senha_hash_teste
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO = "id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao"


def _criar_usuario_mapeado(db_conn, lote_id, id_legado="PROF1") -> int:
    senha_hash = senha_hash_teste()
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '80808080808', 'prof@t.com')")
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf='80808080808'").fetchone()["id"]
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'prof@t.com', ?)",
        (pessoa_id, senha_hash),
    )
    db_conn.commit()
    usuario_id = db_conn.execute("SELECT id FROM usuarios WHERE pessoa_id=?", (pessoa_id,)).fetchone()["id"]
    repo_impl.registrar_mapa(lote_id, "profissionais", id_legado, usuario_id, db_conn)
    db_conn.commit()
    return usuario_id


def _criar_pessoa_mapeada(db_conn, lote_id, id_legado="P1", cpf="70707070707") -> int:
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pessoa', ?, 'x@t.com')", (cpf,))
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT id FROM pessoas WHERE cpf=?", (cpf,)).fetchone()["id"]
    repo_impl.registrar_mapa(lote_id, "pessoas", id_legado, pessoa_id, db_conn)
    db_conn.commit()
    return pessoa_id


def test_insere_documento_rascunho_sem_numero(tmp_path, db_conn, lote_id):
    usuario_id = _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path, "08_documentos.csv", _CABECALHO, ['1;PROF1;P1;Atestado;atestado;"<p>Texto</p>";2020-01-01 10:00:00']
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 1, "ignorados": 0}
    assert not [o for o in ocorrencias if o.severidade == "erro"]
    row = db_conn.execute(
        "SELECT status, numero_documento, conteudo_texto_simples, usuario_id FROM documentos"
    ).fetchone()
    assert row["status"] == "rascunho"
    assert row["numero_documento"] is None
    assert row["conteudo_texto_simples"] == "Texto"
    assert row["usuario_id"] == usuario_id


def test_profissional_nao_mapeado_gera_erro(tmp_path, db_conn, lote_id):
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "08_documentos.csv",
        _CABECALHO,
        ["1;PROF-INEXISTENTE;P1;Atestado;atestado;<p>Texto</p>;2020-01-01 10:00:00"],
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "usuario_id_legado" for o in ocorrencias)


def test_pessoa_nao_encontrada_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "08_documentos.csv",
        _CABECALHO,
        ["1;PROF1;INEXISTENTE;Atestado;atestado;<p>Texto</p>;2020-01-01 10:00:00"],
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "pessoa_id_legado" for o in ocorrencias)


def test_data_hora_emissao_ausente_gera_erro(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(tmp_path, "08_documentos.csv", _CABECALHO, ["1;PROF1;P1;Atestado;atestado;<p>Texto</p>;"])
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens["ignorados"] == 1
    assert any(o.campo == "data_hora_emissao" for o in ocorrencias)


def test_heuristica_de_limpeza_aplica_e_gera_aviso(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "08_documentos.csv",
        _CABECALHO,
        ['1;PROF1;P1;Atestado;atestado;"<p>Texto útil</p><!-- assinatura --><p>Rodapé antigo</p>";2020-01-01 10:00:00'],
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens["inseridos"] == 1
    assert any(o.severidade == "aviso" for o in ocorrencias)
    row = db_conn.execute("SELECT conteudo FROM documentos").fetchone()
    assert "Texto útil" in row["conteudo"]
    assert "Rodapé antigo" not in row["conteudo"]


def test_sem_marcador_legado_mantem_conteudo_integral(tmp_path, db_conn, lote_id):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path,
        "08_documentos.csv",
        _CABECALHO,
        ['1;PROF1;P1;Atestado;atestado;"<p>Texto sem marcador</p>";2020-01-01 10:00:00'],
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert not [o for o in ocorrencias if o.severidade == "aviso"]
    row = db_conn.execute("SELECT conteudo FROM documentos").fetchone()
    assert "Texto sem marcador" in row["conteudo"]


@pytest.mark.parametrize("data_hora", ["ontem", "2020-01-01", "2020-02-30 10:00:00"])
def test_data_hora_emissao_invalida_gera_erro(tmp_path, db_conn, lote_id, data_hora):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path, "08_documentos.csv", _CABECALHO, [f"1;PROF1;P1;Atestado;atestado;<p>Texto</p>;{data_hora}"]
    )
    contagens, ocorrencias = loader_documentos.carregar(caminho, lote_id, db_conn)
    assert contagens == {"inseridos": 0, "ignorados": 1}
    assert any(o.campo == "data_hora_emissao" and o.severidade == "erro" for o in ocorrencias)


def _carregar_um(tmp_path, db_conn, lote_id, titulo, conteudo):
    _criar_usuario_mapeado(db_conn, lote_id)
    _criar_pessoa_mapeada(db_conn, lote_id)
    caminho = escrever_csv(
        tmp_path, "08_documentos.csv", _CABECALHO, [f'1;PROF1;P1;"{titulo}";atestado;"{conteudo}";2020-01-01 10:00:00']
    )
    return loader_documentos.carregar(caminho, lote_id, db_conn)


def test_documento_importado_fica_marcado(tmp_path, db_conn, lote_id):
    _carregar_um(tmp_path, db_conn, lote_id, "Atestado", "<p>Texto</p>")
    row = db_conn.execute("SELECT status, importado FROM documentos").fetchone()
    assert row["status"] == "rascunho"
    assert row["importado"] == 1


def test_titulo_com_html_e_entidades_vira_texto(tmp_path, db_conn, lote_id):
    _carregar_um(tmp_path, db_conn, lote_id, "<b>Atestado m&eacute;dico</b>", "<p>Texto</p>")
    assert db_conn.execute("SELECT titulo FROM documentos").fetchone()["titulo"] == "Atestado médico"


def test_texto_simples_do_documento_sem_entidades(tmp_path, db_conn, lote_id):
    _carregar_um(tmp_path, db_conn, lote_id, "Atestado", "<p>Caf&eacute; &amp; ch&aacute;</p>")
    row = db_conn.execute("SELECT conteudo_texto_simples FROM documentos").fetchone()
    assert row["conteudo_texto_simples"] == "Café & chá"


def test_hr_do_rodape_legado_gera_aviso_e_mantem_o_conteudo(tmp_path, db_conn, lote_id):
    _, ocorrencias = _carregar_um(
        tmp_path, db_conn, lote_id, "Atestado", "<p>Corpo</p><hr /><p>Dr. Fulano - CRO 0000</p>"
    )
    avisos = [o for o in ocorrencias if o.severidade == "aviso"]
    assert [(o.campo, "linha horizontal" in o.mensagem) for o in avisos] == [("conteudo", True)]
    assert "Dr. Fulano" in db_conn.execute("SELECT conteudo FROM documentos").fetchone()["conteudo"]


def test_imagem_externa_e_embutida_sao_removidas_com_aviso(tmp_path, db_conn, lote_id):
    _, ocorrencias = _carregar_um(
        tmp_path,
        db_conn,
        lote_id,
        "Atestado",
        "<p>A</p><img src='https://legado.example/logo.png'><img src='data:image/png;base64,AA'>",
    )
    assert "<img" not in db_conn.execute("SELECT conteudo FROM documentos").fetchone()["conteudo"]
    avisos = [o for o in ocorrencias if o.severidade == "aviso"]
    assert [o.mensagem for o in avisos] == ["Imagem com endereço externo ou embutida removida"]
