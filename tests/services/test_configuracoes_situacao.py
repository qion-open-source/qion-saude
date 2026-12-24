_ENDERECO = {
    "cep": "14000000",
    "logradouro": "Rua A",
    "numero": "10",
    "bairro": "Centro",
    "cidade": "X",
    "estado": "SP",
}
_PERFIL = {"data_nascimento": "1980-01-01", "sexo": "F", "telefone": "+5516990000000", **_ENDERECO}


def test_perfil_completo_sem_complemento():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_perfil(dict(_PERFIL), "colaborador") == {
        "rotulo": "Completo",
        "classe": "badge-success",
        "detalhe": "",
    }


def test_perfil_do_administrador_exige_logomarca():
    import app.services.configuracoes_situacao as svc

    selo = svc.situacao_perfil(dict(_PERFIL), "administrador")
    assert (selo["rotulo"], selo["classe"], selo["detalhe"]) == ("Incompleto", "badge-warning", "Falta: Logomarca.")
    assert svc.situacao_perfil({**_PERFIL, "logomarca_foto": "l.png"}, "administrador")["rotulo"] == "Completo"


def test_perfil_lista_o_que_falta_e_agrupa_o_endereco():
    import app.services.configuracoes_situacao as svc

    selo = svc.situacao_perfil({**_PERFIL, "sexo": None, "bairro": ""}, "profissional")
    assert selo["detalhe"] == "Falta: Sexo, Endereço."


def test_empresa():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_empresa(None)["rotulo"] == "Não cadastrada"
    completa = {"email": "a@b.com", "telefone": "+5516990000000", "codigo": "01", **_ENDERECO}
    assert svc.situacao_empresa(completa)["rotulo"] == "Completo"
    assert svc.situacao_empresa({**completa, "codigo": None})["detalhe"] == "Falta: Código."


def test_dados_profissionais():
    import app.services.configuracoes_situacao as svc

    tudo = "Falta: Ocupação, Especialidade, Registro profissional, Assinatura."
    assert svc.situacao_profissional(None)["detalhe"] == tudo
    completo = {"ocupacao": "Dentista", "especialidade": "Orto", "identidade": "CRO 1", "assinatura_imagem": "a.png"}
    assert svc.situacao_profissional(completo)["rotulo"] == "Completo"


def test_certificado():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_certificado(None)["rotulo"] == "Não instalado"
    base = {"vencido": False, "alerta_vencimento": False, "dias_restantes": 200}
    assert svc.situacao_certificado(base)["rotulo"] == "Válido"
    assert (
        svc.situacao_certificado({**base, "alerta_vencimento": True, "dias_restantes": 1})["rotulo"] == "Vence em 1 dia"
    )
    selo = svc.situacao_certificado({**base, "alerta_vencimento": True, "dias_restantes": 12})
    assert (selo["rotulo"], selo["classe"]) == ("Vence em 12 dias", "badge-warning")
    selo = svc.situacao_certificado({**base, "vencido": True, "dias_restantes": 0})
    assert (selo["rotulo"], selo["classe"]) == ("Vencido", "badge-danger")


def test_whatsapp():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_whatsapp(None)["rotulo"] == "Não configurado"
    ok = {"wapp_token_cifrado": "gAAA", "wapp_token": "tok", "wapp_phone_id": "123"}
    assert svc.situacao_whatsapp(ok)["rotulo"] == "Configurado"
    selo = svc.situacao_whatsapp({**ok, "wapp_token": ""})
    assert (selo["rotulo"], selo["classe"], selo["detalhe"]) == ("Inválido", "badge-danger", "Chave não pôde ser lida.")
    assert svc.situacao_whatsapp({**ok, "wapp_phone_id": ""})["detalhe"] == "Falta o Phone ID."


def test_email():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_email(None)["rotulo"] == "Não configurado"
    ok = {"api_key_cifrada": "gAAA", "api_key_ilegivel": False, "remetente_email": "a@b.com"}
    assert svc.situacao_email(ok)["rotulo"] == "Configurado"
    assert svc.situacao_email({**ok, "api_key_ilegivel": True})["detalhe"] == "Chave não pôde ser lida."
    assert svc.situacao_email({**ok, "remetente_email": ""})["detalhe"] == "Falta o e-mail do remetente."


def test_identidade_sem_nada_da_tela_nao_configurada():
    import app.services.configuracoes_situacao as svc

    assert svc.situacao_identidade(None, None, None) == {
        "rotulo": "Não configurado",
        "classe": "badge-muted",
        "detalhe": "",
    }


def test_identidade_incompleta_lista_o_que_falta():
    import app.services.configuracoes_situacao as svc

    selo = svc.situacao_identidade("Clínica Sol", None, "logo.png")
    assert (selo["rotulo"], selo["classe"], selo["detalhe"]) == ("Incompleto", "badge-warning", "Falta: Ícone.")
    assert svc.situacao_identidade(None, "icone.png", None)["detalhe"] == "Falta: Nome, Logotipo."


def test_identidade_configurada_com_nome_icone_e_logotipo():
    import app.services.configuracoes_situacao as svc

    selo = svc.situacao_identidade("Clínica Sol", "icone.png", "logo.png")
    assert (selo["rotulo"], selo["classe"]) == ("Configurado", "badge-success")
