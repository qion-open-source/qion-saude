from app.services import calendario_importacao as svc


def _csv(linhas: list[str]) -> bytes:
    return ("titulo;data_programada;tipo;padrao\n" + "\n".join(linhas)).encode("utf-8")


def test_pontual_valido(db_conn):
    conteudo = _csv(["Ponto facultativo;2026-11-20;PONTUAL;"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert "erro_arquivo" not in resultado
    assert resultado["novos"] == 1
    assert not resultado["erros"]


def test_pontual_sem_data_gera_erro():
    conteudo = _csv(["Ponto facultativo;;PONTUAL;"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "data_programada"


def test_fixo_valido_grava_sentinela_data_programada(db_conn):
    conteudo = _csv(["Natal;;FIXO;12-25"])
    resultado = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 1
    row = db_conn.execute(
        "SELECT tipo, padrao, data_programada FROM calendario WHERE normalize(titulo) = normalize('Natal')"
    ).fetchone()
    assert row["tipo"] == "FIXO"
    assert row["padrao"] == "12-25"
    assert row["data_programada"] == "0000-00-00"


def test_fixo_com_padrao_invalido_gera_erro():
    conteudo = _csv(["Natal;;FIXO;25-12"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "padrao"


def test_movel_valido_normaliza_padrao_maiusculo(db_conn):
    conteudo = _csv(["Sexta-feira Santa;;MOVEL;pascoa-2"])
    resultado = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert resultado.ok is True
    row = db_conn.execute(
        "SELECT padrao, data_programada FROM calendario WHERE normalize(titulo) = normalize('Sexta-feira Santa')"
    ).fetchone()
    assert row["padrao"] == "PASCOA-2"
    assert row["data_programada"] == "0000-00-00"


def test_reimportar_fixo_atualiza_em_vez_de_duplicar(db_conn):
    conteudo = _csv(["Natal;;FIXO;12-25"])
    r1 = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert r1.ok is True and r1.inseridos == 1

    r2 = svc.executar(conteudo, usuario_id=None, conn=db_conn)
    assert r2.ok is True
    assert r2.atualizados == 1
    assert r2.inseridos == 0
    total = db_conn.execute("SELECT COUNT(*) FROM calendario").fetchone()[0]
    assert total == 1


def test_tipo_invalido_gera_erro():
    conteudo = _csv(["Evento;2026-01-01;OUTRO;"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "tipo"


def test_titulo_muito_longo_respeita_limite_de_100():
    conteudo = _csv(["X" * 101 + ";2026-01-01;PONTUAL;"])
    resultado = svc.analisar_para_preview(conteudo, None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "titulo"


# Item 1.122 do painel Achados de Uso: data que tem o desenho AAAA-MM-DD mas não existe vira erro da linha.


def test_pontual_com_data_inexistente_gera_erro(db_conn):
    conteudo = _csv(["Ponto facultativo;2026-02-30;PONTUAL;"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "data_programada"


# Item 24.15: o padrão do FIXO tem de ser um dia que existe no mês; 29 de fevereiro vale.


def test_fixo_com_dia_que_nao_existe_gera_erro(db_conn):
    conteudo = _csv(["Feriado;;FIXO;02-30", "Outro;;FIXO;04-31"])
    resultado = svc.analisar_para_preview(conteudo, db_conn)
    assert resultado["novos"] == 0
    assert [erro.campo for erro in resultado["erros"]] == ["padrao", "padrao"]


def test_fixo_em_29_de_fevereiro_e_aceito(db_conn):
    resultado = svc.analisar_para_preview(_csv(["Bissexto;;FIXO;02-29"]), db_conn)
    assert resultado["novos"] == 1
    assert not resultado["erros"]
