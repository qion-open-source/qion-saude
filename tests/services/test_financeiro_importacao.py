from app.services import financeiro_importacao as svc


def _csv(linhas: list[str]) -> bytes:
    return ("nome;tipo\n" + "\n".join(linhas)).encode("utf-8")


def test_analisar_preview_categoria_nova(db_conn):
    conteudo = _csv(["Marketing;despesa"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1
    assert not resultado["erros"]


def test_tipo_invalido_gera_erro(db_conn):
    conteudo = _csv(["Marketing;invalido"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "tipo"


def test_colisao_com_categoria_sistema_gera_erro_de_linha(db_conn):
    # 'Atendimentos' é seed sistema=1 da migration 054 — nunca deve ser tocada pela importação.
    conteudo = _csv(["Atendimentos;despesa"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1

    execucao = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert execucao.ok is True
    assert execucao.inseridos == 0
    assert execucao.atualizados == 0
    assert len(execucao.erros) == 1
    row = db_conn.execute("SELECT tipo, sistema FROM categorias_financeiras WHERE nome = 'Atendimentos'").fetchone()
    assert row["sistema"] == 1
    assert row["tipo"] == "receita"


def test_dedup_por_nome_normalizado(db_conn):
    db_conn.execute("INSERT INTO categorias_financeiras (nome, tipo, sistema) VALUES ('Consultoria', 'receita', 0)")
    db_conn.commit()
    conteudo = _csv(["  consultoria  ;despesa"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 1


def test_categoria_inativa_gera_erro(db_conn):
    db_conn.execute(
        "INSERT INTO categorias_financeiras (nome, tipo, sistema, ativo) VALUES ('Antiga', 'despesa', 0, 0)"
    )
    db_conn.commit()
    conteudo = _csv(["Antiga;receita"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1


def test_executar_insere_categoria_com_sistema_zero(db_conn):
    conteudo = _csv(["Marketing;despesa"])
    resultado = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT tipo, sistema FROM categorias_financeiras WHERE normalize(nome) = normalize('Marketing')"
    ).fetchone()
    assert row["tipo"] == "despesa"
    assert row["sistema"] == 0


def test_reimportar_mesmo_nome_atualiza_em_vez_de_duplicar(db_conn):
    conteudo = _csv(["Marketing;despesa"])
    r1 = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert r1.ok is True and r1.inseridos == 1

    conteudo2 = _csv(["Marketing;ambos"])
    r2 = svc.executar(conteudo2, usuario_id=None, conn=db_conn)
    assert r2.ok is True
    assert r2.atualizados == 1
    assert r2.inseridos == 0
    total = db_conn.execute(
        "SELECT COUNT(*) FROM categorias_financeiras WHERE normalize(nome) = normalize('Marketing')"
    ).fetchone()[0]
    assert total == 1
    tipo = db_conn.execute(
        "SELECT tipo FROM categorias_financeiras WHERE normalize(nome) = normalize('Marketing')"
    ).fetchone()["tipo"]
    assert tipo == "ambos"
