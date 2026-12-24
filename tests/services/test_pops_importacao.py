from app.repositories import pops as repo_pops
from app.services import pops_importacao as svc
from tests.services.concorrencia import outro_pedido_na_leitura


def _csv_categorias(linhas: list[str]) -> bytes:
    return ("nome;descricao\n" + "\n".join(linhas)).encode("utf-8")


def _csv_modelos(linhas: list[str]) -> bytes:
    return ("categoria;codigo_pop;titulo;orgao_regulador;versao;fonte_cabecalho;conteudo\n" + "\n".join(linhas)).encode(
        "utf-8"
    )


# ----------------------------------------------------------------------------
# pop_categorias
# ----------------------------------------------------------------------------


def test_analisar_preview_categoria_nova(db_conn):
    conteudo = _csv_categorias(["Esterilização;Rotinas de esterilização"])
    resultado = svc.analisar_para_preview_categorias(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1


def test_dedup_categoria_por_nome_normalizado(db_conn):
    # 'Biossegurança' é seed da migration 056.
    conteudo = _csv_categorias(["  biosseguranca  ;Nova descrição"])
    resultado = svc.analisar_para_preview_categorias(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 1


def test_executar_categoria_grava_descricao(db_conn):
    conteudo = _csv_categorias(["Esterilização;Rotinas de esterilização"])
    resultado = svc.executar_categorias(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT descricao FROM pop_categorias WHERE normalize(nome) = normalize('Esterilização')"
    ).fetchone()
    assert row["descricao"] == "Rotinas de esterilização"


def test_categoria_inativa_gera_erro(db_conn):
    db_conn.execute("INSERT INTO pop_categorias (nome, ativo) VALUES ('Antiga', 0)")
    db_conn.commit()
    conteudo = _csv_categorias(["Antiga;Nova"])
    resultado = svc.analisar_para_preview_categorias(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1


# ----------------------------------------------------------------------------
# pop_modelos
# ----------------------------------------------------------------------------


def _categoria_id_biosseguranca(db_conn) -> int:
    return db_conn.execute("SELECT id FROM pop_categorias WHERE nome = 'Biossegurança'").fetchone()["id"]


def test_analisar_preview_modelo_novo(db_conn):
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-010;Uso de EPI;;;;<p>Conteúdo</p>"])
    resultado = svc.analisar_para_preview_modelos(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1
    assert not resultado["erros"]


def test_categoria_inexistente_gera_erro_de_linha(db_conn):
    conteudo = _csv_modelos(["Categoria Inexistente;POP-XXX-001;Título;;;;<p>Conteúdo</p>"])
    resultado = svc.analisar_para_preview_modelos(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "categoria"


def test_categoria_inativa_para_modelo_gera_erro_de_linha(db_conn):
    db_conn.execute("INSERT INTO pop_categorias (nome, ativo) VALUES ('Inativa', 0)")
    db_conn.commit()
    conteudo = _csv_modelos(["Inativa;POP-XXX-002;Título;;;;<p>Conteúdo</p>"])
    resultado = svc.analisar_para_preview_modelos(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "categoria"


def test_fonte_cabecalho_invalida_gera_erro(db_conn):
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-011;Título;;;invalida;<p>Conteúdo</p>"])
    resultado = svc.analisar_para_preview_modelos(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "fonte_cabecalho"


def test_defaults_versao_e_fonte_cabecalho(db_conn):
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-012;Título;;;;<p>Conteúdo</p>"])
    resultado = svc.executar_modelos(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    row = db_conn.execute("SELECT versao, fonte_cabecalho FROM pop_modelos WHERE codigo_pop = 'POP-BIO-012'").fetchone()
    assert row["versao"] == "1.0"
    assert row["fonte_cabecalho"] == "auto"


def test_executar_insere_modelo_com_categoria_resolvida(db_conn):
    categoria_id = _categoria_id_biosseguranca(db_conn)
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-013;Uso de EPI;ANVISA;2.0;pf;<p>Conteúdo</p>"])
    resultado = svc.executar_modelos(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT categoria_id, orgao_regulador, versao, fonte_cabecalho FROM pop_modelos "
        "WHERE codigo_pop = 'POP-BIO-013'"
    ).fetchone()
    assert row["categoria_id"] == categoria_id
    assert row["orgao_regulador"] == "ANVISA"
    assert row["versao"] == "2.0"
    assert row["fonte_cabecalho"] == "pf"


def test_reimportar_mesmo_codigo_atualiza_em_vez_de_duplicar(db_conn):
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-014;Título Original;;;;<p>Original</p>"])
    r1 = svc.executar_modelos(conteudo, usuario_id=None, conn=db_conn)
    assert r1.ok is True and r1.inseridos == 1

    conteudo2 = _csv_modelos(["Biossegurança;POP-BIO-014;Título Atualizado;;;;<p>Atualizado</p>"])
    r2 = svc.executar_modelos(conteudo2, usuario_id=None, conn=db_conn)
    assert r2.ok is True
    assert r2.atualizados == 1
    assert r2.inseridos == 0
    total = db_conn.execute("SELECT COUNT(*) FROM pop_modelos WHERE codigo_pop = 'POP-BIO-014'").fetchone()[0]
    assert total == 1
    titulo = db_conn.execute("SELECT titulo FROM pop_modelos WHERE codigo_pop = 'POP-BIO-014'").fetchone()["titulo"]
    assert titulo == "Título Atualizado"


def test_modelo_inativo_gera_erro(db_conn):
    categoria_id = _categoria_id_biosseguranca(db_conn)
    db_conn.execute(
        """INSERT INTO pop_modelos (categoria_id, codigo_pop, titulo, conteudo, ativo)
           VALUES (?, 'POP-BIO-015', 'Antigo', '<p>A</p>', 0)""",
        (categoria_id,),
    )
    db_conn.commit()
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-015;Novo;;;;<p>Novo</p>"])
    resultado = svc.analisar_para_preview_modelos(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1


def test_executar_modelo_confere_a_categoria_dentro_da_transacao(db_conn, monkeypatch):
    categoria_id = _categoria_id_biosseguranca(db_conn)
    sql = "UPDATE pop_categorias SET ativo = 0 WHERE id = ?"
    nome = "buscar_categoria_por_nome_normalizado"
    outro_pedido_na_leitura(monkeypatch, repo_pops, nome, db_conn, sql, (categoria_id,))
    conteudo = _csv_modelos(["Biossegurança;POP-BIO-099;Título;;;;<p>Conteúdo</p>"])
    resultado = svc.executar_modelos(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.inseridos == 0
    assert [erro.campo for erro in resultado.erros] == ["categoria"]
    assert db_conn.execute("SELECT COUNT(*) FROM pop_modelos WHERE codigo_pop = 'POP-BIO-099'").fetchone()[0] == 0


# ── item 1.108 (S1): célula vazia na reimportação mantém o valor gravado ─────


def test_reimportar_categoria_com_descricao_vazia_mantem_a_gravada(db_conn):
    assert svc.executar_categorias(_csv_categorias(["Esterilização;Rotinas"]), usuario_id=None, conn=db_conn).ok
    assert svc.executar_categorias(_csv_categorias(["Esterilização;"]), usuario_id=None, conn=db_conn).ok
    row = db_conn.execute(
        "SELECT descricao FROM pop_categorias WHERE normalize(nome) = normalize('Esterilização')"
    ).fetchone()
    assert row["descricao"] == "Rotinas"


def test_reimportar_modelo_com_celulas_vazias_mantem_o_gravado(db_conn):
    linha = "Biossegurança;POP-BIO-020;Título;ANVISA;2.0;pf;<p>A</p>"
    assert svc.executar_modelos(_csv_modelos([linha]), usuario_id=None, conn=db_conn).ok
    linha_nova = "Biossegurança;POP-BIO-020;Título novo;;;;<p>B</p>"
    assert svc.executar_modelos(_csv_modelos([linha_nova]), usuario_id=None, conn=db_conn).ok
    row = db_conn.execute(
        "SELECT titulo, orgao_regulador, versao, fonte_cabecalho FROM pop_modelos WHERE codigo_pop = 'POP-BIO-020'"
    ).fetchone()
    assert row["titulo"] == "Título novo"
    assert (row["orgao_regulador"], row["versao"], row["fonte_cabecalho"]) == ("ANVISA", "2.0", "pf")


def test_reimportar_modelo_com_celulas_preenchidas_substitui_o_gravado(db_conn):
    linha = "Biossegurança;POP-BIO-021;Título;ANVISA;2.0;pf;<p>A</p>"
    assert svc.executar_modelos(_csv_modelos([linha]), usuario_id=None, conn=db_conn).ok
    linha_nova = "Biossegurança;POP-BIO-021;Título;CRO;3.0;pj;<p>A</p>"
    assert svc.executar_modelos(_csv_modelos([linha_nova]), usuario_id=None, conn=db_conn).ok
    row = db_conn.execute(
        "SELECT orgao_regulador, versao, fonte_cabecalho FROM pop_modelos WHERE codigo_pop = 'POP-BIO-021'"
    ).fetchone()
    assert (row["orgao_regulador"], row["versao"], row["fonte_cabecalho"]) == ("CRO", "3.0", "pj")
