def _oc(entidade, linha, severidade, campo, mensagem, tipo=None):
    return {
        "entidade": entidade,
        "linha": linha,
        "severidade": severidade,
        "campo": campo,
        "mensagem": mensagem,
        "tipo": tipo,
    }


_CONTAGENS = {
    "agendamentos": {"inseridos": 2, "ignorados": 0, "mensagens_enfileiradas": 4},
    "pessoas": {"inseridos": 3, "mesclados": 1, "ignorados": 0, "optins_registrados": 2},
}


def test_linhas_contagens_segue_ordem_das_etapas_e_usa_rotulos():
    from app.services.implantacao import diagnostico

    linhas = diagnostico.linhas_contagens(_CONTAGENS)

    assert [linha["entidade"] for linha in linhas] == ["Pessoas (01)", "Agendamentos (04)"]
    assert [(i["rotulo"], i["valor"]) for i in linhas[0]["itens"]] == [
        ("Novos", 3),
        ("Vinculados a cadastro existente", 1),
        ("Ignorados", 0),
        ("Opt-ins de WhatsApp", 2),
    ]
    assert ("Mensagens de WhatsApp", 4) in [(i["rotulo"], i["valor"]) for i in linhas[1]["itens"]]


def test_linhas_contagens_entidade_e_chave_desconhecidas_mantem_nome_e_vao_para_o_fim():
    from app.services.implantacao import diagnostico

    linhas = diagnostico.linhas_contagens({"xyz": {"inseridos": 1, "outra": 5}, "pessoas": {"inseridos": 1}})

    assert [linha["entidade"] for linha in linhas] == ["Pessoas (01)", "xyz"]
    assert [(i["rotulo"], i["valor"]) for i in linhas[1]["itens"]] == [("Novos", 1), ("outra", 5)]


def test_linhas_contagens_vazio():
    from app.services.implantacao import diagnostico

    assert diagnostico.linhas_contagens({}) == []


def test_totais_comunicacao_soma_mensagens_e_optins():
    from app.services.implantacao import diagnostico

    assert diagnostico.totais_comunicacao(_CONTAGENS) == {"mensagens": 4, "optins": 2}
    com_pacientes = {**_CONTAGENS, "pacientes": {"optins_registrados": 3}}
    assert diagnostico.totais_comunicacao(com_pacientes) == {"mensagens": 4, "optins": 5}
    assert diagnostico.totais_comunicacao({}) == {"mensagens": 0, "optins": 0}


def test_agrupar_ocorrencias_ordena_por_etapa_e_severidade_e_limita_linhas():
    from app.services.implantacao import diagnostico

    ocorrencias = [
        _oc("agendamentos", n, "erro", "paciente_id_legado", f"Paciente {n} não encontrado") for n in range(2, 14)
    ]
    ocorrencias.append(_oc("pacientes", 5, "erro", "pessoa_id_legado", "Pessoa não encontrada"))
    ocorrencias.append(_oc("pessoas", None, "aviso", None, "Telefone ausente"))
    ocorrencias.append(_oc("pessoas", 3, "erro", "cpf", "CPF inválido"))

    grupos = diagnostico.agrupar_ocorrencias(ocorrencias)

    assert [(g["entidade"], g["severidade"]) for g in grupos] == [
        ("Pessoas (01)", "erro"),
        ("Pessoas (01)", "aviso"),
        ("Pacientes (02)", "erro"),
        ("Agendamentos (04)", "erro"),
    ]
    agendamentos = grupos[3]
    assert agendamentos["total"] == 12
    assert agendamentos["linhas"] == list(range(2, 12))
    assert agendamentos["linhas_restantes"] == 2
    assert "exemplo" not in agendamentos
    assert agendamentos["campo"] == "paciente_id_legado"
    aviso = grupos[1]
    assert aviso["campo"] == ""
    assert aviso["linhas"] == []
    assert aviso["total"] == 1


def test_ocorrencias_csv_cabecalho_bom_e_escape():
    from app.services.implantacao import diagnostico

    csv_texto = diagnostico.ocorrencias_csv(
        [
            _oc("pessoas", 2, "erro", "cpf", "CPF 1 inválido", tipo="CPF; inválido"),
            _oc("pessoas", None, "aviso", None, "Telefone ausente", tipo="Telefone ausente"),
        ]
    )

    linhas = csv_texto.split("\r\n")
    assert linhas[0] == "\ufeffentidade;linha;severidade;campo;tipo"
    assert linhas[1] == 'pessoas;2;erro;cpf;"CPF; inválido"'
    assert linhas[2] == "pessoas;;aviso;;Telefone ausente"


def test_ocorrencias_csv_protege_contra_formula():
    from app.services.implantacao import diagnostico

    for prefixo in ("=", "+", "-", "@"):
        csv_texto = diagnostico.ocorrencias_csv([_oc("pessoas", 1, "erro", "cpf", "m", tipo=f"{prefixo}cmd")])
        assert f"'{prefixo}cmd" in csv_texto


def test_agrupar_ocorrencias_separa_tipos_diferentes_do_mesmo_arquivo_severidade_e_campo():
    from app.services.implantacao import diagnostico

    ausente = "Arquivo não encontrado"
    excede = "Arquivo excede o limite"
    ocorrencias = [
        _oc("paciente_anexos", 2, "erro", "arquivo_origem", "Arquivo 'a.jpg' não encontrado", tipo=ausente),
        _oc("paciente_anexos", 3, "erro", "arquivo_origem", "Arquivo 'b.jpg' excede o limite", tipo=excede),
        _oc("paciente_anexos", 4, "erro", "arquivo_origem", "Arquivo 'c.jpg' não encontrado", tipo=ausente),
    ]

    grupos = diagnostico.agrupar_ocorrencias(ocorrencias)

    assert [(g["tipo"], g["total"], g["linhas"]) for g in grupos] == [
        ("Arquivo excede o limite", 1, [3]),
        ("Arquivo não encontrado", 2, [2, 4]),
    ]


def test_agrupar_ocorrencias_sem_tipo_usa_o_texto_de_lote_antigo():
    from app.services.implantacao import diagnostico

    grupos = diagnostico.agrupar_ocorrencias([_oc("pessoas", 2, "erro", "cpf", "CPF 123 inválido")])

    assert grupos[0]["tipo"] == ("Tipo não registrado (validação anterior a esta versão; valide o pacote de novo)")


def test_ocorrencias_csv_nao_leva_a_mensagem_com_valores_do_pacote():
    from app.services.implantacao import diagnostico

    csv_texto = diagnostico.ocorrencias_csv(
        [
            _oc("pessoas", 2, "aviso", "cpf", "CPF '12345678909' inválido", tipo="CPF inválido"),
            _oc("pessoas", 3, "aviso", "cpf", "CPF '98765432100' inválido"),
        ]
    )

    assert "12345678909" not in csv_texto
    assert "98765432100" not in csv_texto
    linhas = csv_texto.split("\r\n")
    assert linhas[1] == "pessoas;2;aviso;cpf;CPF inválido"
    assert linhas[2].endswith(';"Tipo não registrado (validação anterior a esta versão; valide o pacote de novo)"')
