from app.services import prontuarios_importacao as svc


def _csv(linhas: list[str]) -> bytes:
    return ("titulo;descricao;conteudo\n" + "\n".join(linhas)).encode("utf-8")


def test_analisar_preview_titulo_novo(db_conn):
    conteudo = _csv(["Consulta Inicial;Descrição do modelo;<p>Texto</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1
    assert resultado["atualizados"] == 0


def test_descricao_ausente_gera_erro():
    conteudo = _csv(["Consulta Inicial;;<p>Texto</p>"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "descricao"


def test_dedup_por_titulo_normalizado_ignora_acento_e_caixa(db_conn):
    db_conn.execute(
        "INSERT INTO prontuario_modelos (titulo, descricao, conteudo) VALUES ('Avaliação', 'Original', '<p>A</p>')"
    )
    db_conn.commit()
    conteudo = _csv(["avaliacao;Nova descrição;<p>B</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 1


def test_titulo_inativo_vira_erro(db_conn):
    db_conn.execute(
        "INSERT INTO prontuario_modelos (titulo, descricao, conteudo, ativo) VALUES ('Inativo', 'D', '<p>C</p>', 0)"
    )
    db_conn.commit()
    conteudo = _csv(["Inativo;Nova;<p>D</p>"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert resultado["atualizados"] == 0
    assert len(resultado["erros"]) == 1


def test_executar_insere_e_upsert(db_conn):
    conteudo = _csv(["Modelo A;Descrição A;<p>Conteúdo A</p>"])
    resultado = svc.executar(conteudo, db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT conteudo FROM prontuario_modelos WHERE normalize(titulo) = normalize('Modelo A')"
    ).fetchone()
    assert row is not None
    assert "Conteúdo A" in row["conteudo"]

    conteudo2 = _csv(["Modelo A;Descrição atualizada;<p>Conteúdo atualizado</p>"])
    resultado2 = svc.executar(conteudo2, db_conn)
    assert resultado2.ok is True
    assert resultado2.atualizados == 1
    row2 = db_conn.execute(
        "SELECT descricao FROM prontuario_modelos WHERE normalize(titulo) = normalize('Modelo A')"
    ).fetchone()
    assert row2["descricao"] == "Descrição atualizada"


def test_conteudo_html_confiavel_remove_script_mas_preserva_marcacao(db_conn):
    conteudo = _csv(['Modelo B;Descrição B;"<p>Texto</p><script>alert(1)</script>"'])
    resultado = svc.executar(conteudo, db_conn)
    assert resultado.ok is True
    row = db_conn.execute(
        "SELECT conteudo FROM prontuario_modelos WHERE normalize(titulo) = normalize('Modelo B')"
    ).fetchone()
    assert "<p>Texto</p>" in row["conteudo"]
    assert "<script>" not in row["conteudo"]


def test_conteudo_entre_aspas_simples_entra_sem_as_aspas(db_conn):
    resultado = svc.executar(_csv(["Modelo C;Descrição C;'<p>Texto</p>'"]), db_conn)
    assert resultado.ok is True
    row = db_conn.execute(
        "SELECT conteudo FROM prontuario_modelos WHERE normalize(titulo) = normalize('Modelo C')"
    ).fetchone()
    assert row["conteudo"] == "<p>Texto</p>"
