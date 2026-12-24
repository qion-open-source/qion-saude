from app.services import documentos_importacao as svc


def _csv(linhas: list[str]) -> bytes:
    return ("titulo;descricao;tipos_compativeis;conteudo\n" + "\n".join(linhas)).encode("utf-8")


def test_analisar_preview_titulo_novo(db_conn):
    conteudo = _csv(["Atestado;Descrição;atestado,receita;<p>Texto</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1


def test_tipos_compativeis_ausente_gera_erro():
    conteudo = _csv(["Atestado;Descrição;;<p>Texto</p>"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "tipos_compativeis"


def test_dedup_por_titulo_normalizado(db_conn):
    db_conn.execute(
        """INSERT INTO documento_modelos (titulo, descricao, tipos_compativeis, conteudo)
           VALUES ('Declaração', 'Original', 'atestado', '<p>A</p>')"""
    )
    db_conn.commit()
    conteudo = _csv(["declaracao;Nova;receita;<p>B</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 1


def test_executar_insere_com_criado_por(db_conn):
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Profissional Teste', '00000000000', 'p@t.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'hash')")
    db_conn.commit()
    conteudo = _csv(["Receita;Descrição;receita;<p>Conteúdo</p>"])
    resultado = svc.executar(conteudo, usuario_id=1, conn=db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT criado_por, tipos_compativeis FROM documento_modelos WHERE normalize(titulo) = normalize('Receita')"
    ).fetchone()
    assert row["criado_por"] == 1
    assert row["tipos_compativeis"] == "receita"


def test_titulo_inativo_vira_erro(db_conn):
    db_conn.execute(
        """INSERT INTO documento_modelos (titulo, descricao, tipos_compativeis, conteudo, ativo)
           VALUES ('Inativo', 'D', 'atestado', '<p>C</p>', 0)"""
    )
    db_conn.commit()
    conteudo = _csv(["Inativo;Nova;atestado;<p>D</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1


def test_reimportar_mesmo_titulo_atualiza_em_vez_de_duplicar(db_conn):
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Profissional Teste', '00000000000', 'p@t.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'hash')")
    db_conn.commit()
    conteudo = _csv(["Receita;Descrição;receita;<p>Conteúdo</p>"])
    r1 = svc.executar(conteudo, usuario_id=1, conn=db_conn)
    assert r1.ok is True and r1.inseridos == 1

    r2 = svc.executar(conteudo, usuario_id=1, conn=db_conn)
    assert r2.ok is True
    assert r2.atualizados == 1
    assert r2.inseridos == 0
    total = db_conn.execute(
        "SELECT COUNT(*) FROM documento_modelos WHERE normalize(titulo) = normalize('Receita')"
    ).fetchone()[0]
    assert total == 1


def test_sanitizacao_html_confiavel_remove_script_preserva_paragrafo(db_conn):
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Profissional Teste', '00000000000', 'p@t.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@t.com', 'hash')")
    db_conn.commit()
    conteudo = _csv(['Atestado;Descrição;atestado;"<p>Texto</p><script>alert(1)</script>"'])
    resultado = svc.executar(conteudo, usuario_id=1, conn=db_conn)
    assert resultado.ok is True
    row = db_conn.execute(
        "SELECT conteudo FROM documento_modelos WHERE normalize(titulo) = normalize('Atestado')"
    ).fetchone()
    assert "<p>Texto</p>" in row["conteudo"]
    assert "<script>" not in row["conteudo"]
