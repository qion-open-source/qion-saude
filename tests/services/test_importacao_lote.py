import pytest

from app.services import importacao_lote as motor


def _descritor_simples(**overrides):
    campos = {
        "titulo": motor.CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=50),
        "conteudo": motor.CampoDescritor(perfil="html_confiavel", obrigatorio=True, max_len=0),
    }
    base = dict(
        tabela="tabela_teste",
        cabecalho=["titulo", "conteudo"],
        campos=campos,
        chave_natural=("titulo",),
        rotulo_chave="Título",
        buscar_existentes=lambda chaves, conn: {},
        upsert=lambda valores, conn: None,
    )
    base.update(overrides)
    return motor.DescritorImportacao(**base)


def _csv(linhas: list[str], cabecalho: str = "titulo;conteudo") -> bytes:
    return (cabecalho + "\n" + "\n".join(linhas)).encode("utf-8")


# ── RFC 4180 (aspas, ';' e quebras de linha dentro de campo) ──────────────────


def test_parser_aceita_ponto_e_virgula_dentro_de_campo_com_aspas():
    descritor = _descritor_simples()
    conteudo = _csv(['A;"<p>Texto com ; ponto e vírgula</p>"'])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 1
    assert not resultado["erros"]


def test_parser_aceita_quebra_de_linha_dentro_de_campo_com_aspas():
    descritor = _descritor_simples()
    conteudo = ("titulo;conteudo\n" + 'A;"linha um\nlinha dois"').encode("utf-8")
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 1
    assert not resultado["erros"]


def test_parser_estrutura_invalida_gera_erro_por_linha():
    descritor = _descritor_simples()
    conteudo = _csv(["A;B;C"])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 0
    assert len(resultado["erros"]) == 1
    assert resultado["erros"][0].campo == "estrutura"


def test_parser_aceita_campo_de_200_mil_caracteres():
    descritor = _descritor_simples()
    conteudo = _csv(["A;" + "x" * 200_000])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 1


def test_parser_campo_acima_de_16_mb_vira_erro_de_arquivo_com_a_linha():
    descritor = _descritor_simples()
    conteudo = _csv(["A;" + "x" * (16 * 1024 * 1024 + 1)])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert "Linha 2" in resultado["erro_arquivo"]
    assert "16 MB" in resultado["erro_arquivo"]


# ── Perfis de sanitização ──────────────────────────────────────────────────────


def test_perfil_texto_simples_remove_todas_as_tags():
    descritor = _descritor_simples()
    conteudo = _csv(['"<b>Bold</b> texto";Conteúdo qualquer'])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 1


def test_perfil_html_confiavel_remove_atributo_on_e_url_javascript():
    from app.services.importacao_lote import sanitizar_html_confiavel

    sujo = '<a href="javascript:alert(1)" onclick="alert(2)">clique</a>'
    limpo = sanitizar_html_confiavel(sujo)
    assert "javascript:" not in limpo
    assert "onclick" not in limpo
    assert "<a" in limpo


@pytest.mark.parametrize(
    "vetor",
    [
        "<scr<script></script>ipt>alert(1)</scr<script></script>ipt>",
        "<script>alert(1)</script >",
        "<a href=javascript:alert(1)>x</a>",
        '<iframe src="https://evil.example/"></iframe>',
        '<a href="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==">x</a>',
        '<img src="x"onerror=alert(1)>',
        "<img/onerror=alert(1) src=x>",
    ],
)
def test_perfil_html_confiavel_neutraliza_vetores_de_xss(vetor):
    from app.services.importacao_lote import sanitizar_html_confiavel

    limpo = sanitizar_html_confiavel(vetor).lower()
    for proibido in ("<script", "onerror", "onclick", "javascript:", "data:", "<iframe"):
        assert proibido not in limpo


def test_perfil_html_confiavel_preserva_tabela():
    from app.services.importacao_lote import sanitizar_html_confiavel

    limpo = sanitizar_html_confiavel('<table><tr><td colspan="2">A</td></tr></table>')
    assert "<table>" in limpo
    assert '<td colspan="2">A</td>' in limpo


# ── Duplicidade intra-arquivo (aviso, última ocorrência vence) ────────────────


def test_duplicidade_intra_arquivo_gera_aviso_e_mantem_ultima():
    descritor = _descritor_simples()
    conteudo = _csv(["Dup;Primeira versão", "Dup;Segunda versão"])
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert resultado["novos"] == 1
    assert len(resultado["avisos"]) == 1


# ── validar_arquivo ────────────────────────────────────────────────────────────


def test_validar_arquivo_respeita_max_bytes_do_descritor():
    descritor = _descritor_simples(max_bytes=10)
    assert motor.validar_arquivo(descritor, "arquivo.csv", 11) is not None
    assert motor.validar_arquivo(descritor, "arquivo.csv", 10) is None


def test_validar_arquivo_extensao_invalida():
    descritor = _descritor_simples()
    erro = motor.validar_arquivo(descritor, "arquivo.txt", 10)
    assert erro is not None


# ── Validação estrutural (T-02, T-03) ─────────────────────────────────────────


def test_analisar_rejeita_encoding_latin1_com_mensagem_clara():
    descritor = _descritor_simples()
    conteudo = "titulo;conteudo\nAção;Café com açúcar".encode("latin-1")
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert "erro_arquivo" in resultado
    assert "Latin-1" in resultado["erro_arquivo"]


def test_analisar_rejeita_cabecalho_divergente():
    descritor = _descritor_simples()
    conteudo = b"titulo,conteudo\nA,B"  # delimitador vírgula, não ';'
    resultado = motor.analisar_para_preview(descritor, conteudo, conn=None)
    assert "erro_arquivo" in resultado
    assert "Cabeçalho inválido" in resultado["erro_arquivo"]


# ── Fase de análise não escreve (T-04) ────────────────────────────────────────


def test_analisar_para_preview_nao_chama_upsert(db_conn):
    chamadas_upsert = []
    descritor = _descritor_simples(
        buscar_existentes=lambda chaves, conn: {},
        upsert=lambda valores, conn: chamadas_upsert.append(valores),
    )
    conteudo = _csv(["A;Conteúdo A"])
    resultado = motor.analisar_para_preview(descritor, conteudo, db_conn)
    assert resultado["novos"] == 1
    assert chamadas_upsert == []


# ── Linha com erro não aborta o lote (T-05) ───────────────────────────────────


def test_executar_linha_invalida_nao_aborta_as_demais(db_conn):
    chamadas_upsert = []
    descritor = _descritor_simples(
        buscar_existentes=lambda chaves, conn: {},
        upsert=lambda valores, conn: chamadas_upsert.append(valores["titulo"]),
    )
    conteudo = _csv(["A;Primeira", ";Sem título", "B;Terceira"])
    resultado = motor.executar(descritor, conteudo, db_conn)
    assert resultado.ok is True
    assert resultado.inseridos == 2
    assert len(resultado.erros) == 1
    assert chamadas_upsert == ["A", "B"]


# ── HTML entre aspas simples (item 24.129) ────────────────────────────────────


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("'<p>A</p>'", ("<p>A</p>", True)),
        ("  '<div>\n<p>A</p>\n</div>'  ", ("<div>\n<p>A</p>\n</div>", True)),
        ("<p>'A'</p>", ("<p>'A'</p>", False)),
        ("'texto'", ("'texto'", False)),
    ],
)
def test_tirar_aspas_do_html(bruto, esperado):
    assert motor.tirar_aspas_do_html(bruto) == esperado


def test_preview_tira_aspas_simples_do_html_com_aviso():
    descritor = _descritor_simples()
    resultado = motor.analisar_para_preview(descritor, _csv(["A;'<p>A</p>'"]), conn=None)
    assert resultado["novos"] == 1
    assert resultado["avisos"] == [{"numero": 2, "motivo": "Conteúdo HTML entre aspas simples — aspas removidas"}]


def test_executar_grava_html_sem_as_aspas_simples(db_conn):
    gravados = []
    descritor = _descritor_simples(upsert=lambda valores, conn: gravados.append(valores["conteudo"]))
    resultado = motor.executar(descritor, _csv(["A;'<p>A</p>'"]), db_conn)
    assert resultado.ok is True
    assert gravados == ["<p>A</p>"]


def test_aspas_no_texto_simples_ou_dentro_do_html_nao_geram_aviso():
    descritor = _descritor_simples()
    resultado = motor.analisar_para_preview(descritor, _csv(["'A';<p>'B'</p>"]), conn=None)
    assert resultado["novos"] == 1
    assert resultado["avisos"] == []
