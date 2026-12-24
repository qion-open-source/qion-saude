import json

import pytest

import app.whatsapp.finalidades as fin
from app.jinja_filters import make_templates
from app.whatsapp.finalidades import (
    CONTRATO_VARIAVEIS,
    CONTRATO_VARIAVEIS_DESCRICAO,
    FINALIDADE_LABELS,
    FINALIDADES_COM_TEMPLATE,
    contar_variaveis_body,
    finalidade_label,
    montar_componentes_finalidade,
)

FINALIDADES_10 = (
    "confirmacao_agendamento",
    "lembrete_consulta",
    "envio_documento",
    "envio_documento_aceite",
    "mensagem_resposta",
    "mensagem_livre",
    "enviar_nova_senha",
    "enviar_convite",
    "recuperar_senha",
    "envio_cobranca",
)


def test_catalogo_tem_exatamente_10_finalidades():
    assert set(FINALIDADE_LABELS) == set(FINALIDADES_10)


@pytest.mark.parametrize("chave", FINALIDADES_10)
def test_finalidade_label_retorna_label_canonico(chave):
    assert finalidade_label(chave) == FINALIDADE_LABELS[chave]


def test_finalidade_label_chave_desconhecida_retorna_a_propria_chave():
    assert finalidade_label("inexistente") == "inexistente"


def test_finalidade_label_none_retorna_vazio():
    assert finalidade_label(None) == ""


def test_finalidades_com_template_exclui_mensagem_resposta():
    assert "mensagem_resposta" not in FINALIDADES_COM_TEMPLATE
    assert len(FINALIDADES_COM_TEMPLATE) == 9
    assert set(FINALIDADES_COM_TEMPLATE) == set(FINALIDADE_LABELS) - {"mensagem_resposta"}


def test_envio_cobranca_contrato_body_tem_3_variaveis_sem_contar_botao():
    assert CONTRATO_VARIAVEIS["envio_cobranca"] == 3
    assert CONTRATO_VARIAVEIS_DESCRICAO["envio_cobranca"] == [
        "Nome do paciente",
        "Valor da cobrança",
        "Data de vencimento",
    ]


def test_contrato_variaveis_cobre_todas_as_finalidades_com_template():
    assert set(CONTRATO_VARIAVEIS) == set(FINALIDADES_COM_TEMPLATE)


@pytest.mark.parametrize(
    "chave,esperado",
    [
        ("confirmacao_agendamento", 4),
        ("lembrete_consulta", 4),
        ("envio_documento", 4),
        ("envio_documento_aceite", 4),
        ("mensagem_livre", 4),
        ("enviar_nova_senha", 1),
        ("enviar_convite", 1),
        ("recuperar_senha", 1),
    ],
)
def test_contrato_variaveis_contagem_por_finalidade(chave, esperado):
    assert CONTRATO_VARIAVEIS[chave] == esperado


def test_filtro_registrado_no_jinja():
    templates = make_templates()
    assert templates.env.filters["finalidade_label"]("recuperar_senha") == "Recuperação de Senha"


# ── CONTRATO_VARIAVEIS_DESCRICAO — coerência com CONTRATO_VARIAVEIS ───────────


def test_contrato_variaveis_descricao_mesmas_chaves_de_contrato_variaveis():
    assert set(CONTRATO_VARIAVEIS_DESCRICAO) == set(CONTRATO_VARIAVEIS)


@pytest.mark.parametrize("chave", CONTRATO_VARIAVEIS)
def test_contrato_variaveis_descricao_tamanho_bate_com_contagem(chave):
    assert len(CONTRATO_VARIAVEIS_DESCRICAO[chave]) == CONTRATO_VARIAVEIS[chave]


def test_contrato_variaveis_descricao_codigo_verificacao():
    # enviar_nova_senha e recuperar_senha viraram templates AUTHENTICATION da Meta:
    # corpo fixo de 1 variável (o código de verificação), nunca mais nome + senha.
    assert CONTRATO_VARIAVEIS_DESCRICAO["recuperar_senha"] == ["Código de verificação"]
    assert CONTRATO_VARIAVEIS_DESCRICAO["enviar_nova_senha"] == ["Código de verificação"]


# ── contar_variaveis_body ──────────────────────────────────────────────────────


def test_contar_variaveis_body_conta_placeholders_distintos_no_body():
    componentes = json.dumps([{"type": "BODY", "text": "Olá {{1}}, {{2}} — {{3}} — {{4}}"}])
    assert contar_variaveis_body(componentes) == 4


def test_contar_variaveis_body_ignora_outros_componentes():
    componentes = json.dumps(
        [
            {"type": "HEADER", "text": "{{1}}"},
            {"type": "BODY", "text": "Olá {{1}}"},
            {"type": "FOOTER", "text": "rodapé"},
        ]
    )
    assert contar_variaveis_body(componentes) == 1


def test_contar_variaveis_body_zero_variaveis():
    componentes = json.dumps([{"type": "BODY", "text": "Sem variáveis aqui."}])
    assert contar_variaveis_body(componentes) == 0


def test_contar_variaveis_body_json_vazio_retorna_zero():
    assert contar_variaveis_body("") == 0
    assert contar_variaveis_body("[]") == 0


# ── montar_componentes_finalidade — botão CTA URL (botao_url) ──────────────────

_TPL_HEADER_BODY = json.dumps([{"type": "HEADER"}, {"type": "BODY", "text": "Olá {{1}}"}])
_TPL_BODY_BUTTONS = json.dumps(
    [
        {"type": "BODY", "text": "Olá {{1}}, valor {{2}} vence {{3}}"},
        {
            "type": "BUTTONS",
            "buttons": [{"type": "URL", "text": "Pagar", "url": "https://q.example/pagamentos/r/{{1}}"}],
        },
    ]
)


def test_montar_sem_botao_url_nao_emite_componente_button():
    # Regressão: os 6 chamadores existentes chamam sem botao_url — saída idêntica à de hoje.
    comps = montar_componentes_finalidade(_TPL_BODY_BUTTONS, ["Ana", "R$ 100", "10/10"])
    assert [c["type"] for c in comps] == ["body"]
    assert comps[0]["parameters"] == [
        {"type": "text", "text": "Ana"},
        {"type": "text", "text": "R$ 100"},
        {"type": "text", "text": "10/10"},
    ]


def test_montar_com_botao_url_emite_componente_button_com_sufixo():
    comps = montar_componentes_finalidade(
        _TPL_BODY_BUTTONS,
        ["Ana", "R$ 100", "10/10"],
        botao_url="https://q.example/pagamentos/r/tok_ABC123",
    )
    assert [c["type"] for c in comps] == ["body", "button"]
    botao = comps[1]
    assert botao == {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [{"type": "text", "text": "tok_ABC123"}],
    }


def test_montar_com_botao_url_mas_template_sem_botao_nao_emite_button():
    comps = montar_componentes_finalidade(_TPL_HEADER_BODY, ["Ana"], botao_url="https://q.example/pagamentos/r/tok_1")
    assert [c["type"] for c in comps] == ["body"]


def test_montar_extrai_apenas_ultimo_segmento_do_path():
    comps = montar_componentes_finalidade(
        _TPL_BODY_BUTTONS, ["a", "b", "c"], botao_url="https://q.example/pagamentos/r/tok_1/"
    )
    assert comps[1]["parameters"][0]["text"] == "tok_1"


# ── montar_componentes_finalidade — botão "Copiar código" (botao_codigo) ───────

_TPL_BODY_BUTTONS_CODIGO = json.dumps(
    [
        {"type": "BODY", "text": "Seu código de verificação é {{1}}"},
        {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Copiar código", "url": "https://q.example/{{1}}"}]},
    ]
)


def test_montar_com_botao_codigo_emite_button_com_valor_literal():
    comps = montar_componentes_finalidade(_TPL_BODY_BUTTONS_CODIGO, ["482913"], botao_codigo="482913")
    assert [c["type"] for c in comps] == ["body", "button"]
    assert comps[0]["parameters"] == [{"type": "text", "text": "482913"}]
    assert comps[1] == {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [{"type": "text", "text": "482913"}],
    }


def test_montar_com_botao_codigo_mas_template_sem_botao_nao_emite_button():
    comps = montar_componentes_finalidade(_TPL_HEADER_BODY, ["482913"], botao_codigo="482913")
    assert [c["type"] for c in comps] == ["body"]


def test_montar_com_botao_url_e_botao_codigo_juntos_levanta_valueerror():
    with pytest.raises(ValueError, match="mutuamente exclusiv"):
        montar_componentes_finalidade(
            _TPL_BODY_BUTTONS_CODIGO, ["482913"], botao_url="https://q.example/x/tok_1", botao_codigo="482913"
        )


def test_body_saneia_quebra_de_linha_tabulacao_e_espacos_repetidos():
    tpl = json.dumps([{"type": "BODY", "text": "{{1}} {{2}}"}])
    comps = montar_componentes_finalidade(tpl, ["Rua A, 10\nCentro", "  um\tdois     tres\r\n"])
    body = next(c for c in comps if c["type"] == "body")
    assert [p["text"] for p in body["parameters"]] == ["Rua A, 10 Centro", "um dois tres"]


# ── botao_url_valido (item 4.13) ──────────────────────────────────────────────

_URL_CONVITE = "https://q.example/identity/aceitar-convite/"


def _comps_botao(url, tipo_comp="BUTTONS", tipo_botao="URL"):
    return json.dumps(
        [
            {"type": "BODY", "text": "Olá {{1}}"},
            {"type": tipo_comp, "buttons": [{"type": tipo_botao, "text": "Aceitar", "url": url}]},
        ]
    )


def test_botao_url_valido_aceita_url_dinamica_terminada_em_1():
    assert fin.botao_url_valido(_comps_botao(_URL_CONVITE + "{{1}}")) is True


def test_botao_url_valido_aceita_tipo_em_minusculas_e_componente_button():
    assert fin.botao_url_valido(_comps_botao(_URL_CONVITE + "{{1}}", "BUTTON", "url")) is True


def test_botao_url_valido_recusa_1_duplicado():
    assert fin.botao_url_valido(_comps_botao(_URL_CONVITE + "{{1}}{{1}}")) is False


def test_botao_url_valido_recusa_forma_codificada_antes():
    assert fin.botao_url_valido(_comps_botao(_URL_CONVITE + "%7B%7B1%7D%7D/{{1}}")) is False


def test_botao_url_valido_recusa_url_sem_1():
    assert fin.botao_url_valido(_comps_botao(_URL_CONVITE)) is False


def test_botao_url_valido_recusa_1_sem_a_barra_antes():
    assert fin.botao_url_valido(_comps_botao("https://q.example/identity/aceitar-convite{{1}}")) is False


def test_botao_url_valido_recusa_primeiro_botao_que_nao_e_url():
    comps = json.dumps(
        [
            {
                "type": "BUTTONS",
                "buttons": [
                    {"type": "QUICK_REPLY", "text": "Ok"},
                    {"type": "URL", "text": "Aceitar", "url": _URL_CONVITE + "{{1}}"},
                ],
            }
        ]
    )
    assert fin.botao_url_valido(comps) is False


def test_botao_url_valido_recusa_sem_componente_de_botoes():
    assert fin.botao_url_valido(json.dumps([{"type": "BODY", "text": "Olá {{1}}"}])) is False
    assert fin.botao_url_valido("[]") is False
    assert fin.botao_url_valido("") is False


def test_finalidades_com_botao_url_sao_convite_e_cobranca():
    assert frozenset({"enviar_convite", "envio_cobranca"}) == fin.FINALIDADES_COM_BOTAO_URL


# ── botao_codigo_valido (item 4.15) ───────────────────────────────────────────


def _comps_codigo(botoes, tipo_comp="BUTTONS"):
    corpo = {"type": "BODY", "text": "{{1}} é o seu código de verificação."}
    return json.dumps([corpo, {"type": tipo_comp, "buttons": botoes}])


def test_botao_codigo_valido_aceita_botao_otp_de_copiar_codigo():
    assert fin.botao_codigo_valido(_comps_codigo([{"type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código"}]))


def test_botao_codigo_valido_aceita_tipo_em_minusculas_e_componente_button():
    botoes = [{"type": "otp", "otp_type": "copy_code", "text": "Copiar código"}]
    assert fin.botao_codigo_valido(_comps_codigo(botoes, "BUTTON")) is True


def test_botao_codigo_valido_aceita_url_com_1_como_a_meta_devolve_o_botao_de_codigo():
    botoes = [{"type": "URL", "text": "Copiar código", "url": "https://q.example/otp/{{1}}"}]
    assert fin.botao_codigo_valido(_comps_codigo(botoes)) is True


def test_botao_codigo_valido_recusa_url_sem_1():
    botoes = [{"type": "URL", "text": "Abrir", "url": "https://q.example/otp/"}]
    assert fin.botao_codigo_valido(_comps_codigo(botoes)) is False


def test_botao_codigo_valido_recusa_primeiro_botao_que_nao_e_de_codigo():
    botoes = [{"type": "QUICK_REPLY", "text": "Ok"}, {"type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código"}]
    assert fin.botao_codigo_valido(_comps_codigo(botoes)) is False


def test_botao_codigo_valido_recusa_sem_componente_de_botoes():
    assert fin.botao_codigo_valido(json.dumps([{"type": "BODY", "text": "{{1}}"}])) is False
    assert fin.botao_codigo_valido(_comps_codigo([])) is False
    assert fin.botao_codigo_valido("[]") is False
    assert fin.botao_codigo_valido("") is False


def test_finalidades_com_botao_codigo_sao_nova_senha_e_recuperar_senha():
    assert frozenset({"enviar_nova_senha", "recuperar_senha"}) == fin.FINALIDADES_COM_BOTAO_CODIGO


# ── cabeçalho de documento e motivo_modelo_incompativel (item 4.16) ──────────


def _comps_cabecalho(formato, corpo="{{1}} {{2}} {{3}} {{4}}"):
    comps = [{"type": "BODY", "text": corpo}]
    if formato:
        comps.insert(0, {"type": "HEADER", "format": formato})
    return json.dumps(comps)


def test_cabecalho_documento_valido_aceita_formato_document():
    assert fin.cabecalho_documento_valido(_comps_cabecalho("DOCUMENT")) is True
    assert fin.cabecalho_documento_valido(_comps_cabecalho("document")) is True


def test_cabecalho_documento_valido_recusa_sem_cabecalho_ou_outro_formato():
    assert fin.cabecalho_documento_valido(_comps_cabecalho(None)) is False
    assert fin.cabecalho_documento_valido(_comps_cabecalho("TEXT")) is False
    assert fin.cabecalho_documento_valido(_comps_cabecalho("IMAGE")) is False
    assert fin.cabecalho_documento_valido("") is False


def test_cabecalho_de_midia_so_para_documento_imagem_video_e_gif():
    for formato in ("DOCUMENT", "IMAGE", "VIDEO", "GIF"):
        assert fin.cabecalho_de_midia(_comps_cabecalho(formato)) is True
    assert fin.cabecalho_de_midia(_comps_cabecalho("TEXT")) is False
    assert fin.cabecalho_de_midia(_comps_cabecalho(None)) is False


def test_cabecalho_sem_format_conta_como_texto():
    comps = json.dumps([{"type": "HEADER", "text": "Clínica"}, {"type": "BODY", "text": "{{1}}"}])
    assert fin.cabecalho_de_midia(comps) is False
    assert fin.cabecalho_documento_valido(comps) is False


def test_finalidades_com_cabecalho_documento_sao_as_de_envio_de_documento():
    assert frozenset({"envio_documento", "envio_documento_aceite"}) == fin.FINALIDADES_COM_CABECALHO_DOCUMENTO


def test_motivo_modelo_incompativel_aceita_modelo_certo():
    assert fin.motivo_modelo_incompativel("doc_ok", _comps_cabecalho("DOCUMENT"), "envio_documento") is None
    assert fin.motivo_modelo_incompativel("lembrete_ok", _comps_cabecalho("TEXT"), "lembrete_consulta") is None


def test_motivo_modelo_incompativel_documento_sem_cabecalho():
    motivo = fin.motivo_modelo_incompativel("doc_sem_pdf", _comps_cabecalho(None), "envio_documento_aceite")
    assert "doc_sem_pdf" in motivo
    assert "cabeçalho de documento" in motivo
    assert "Meta Business Manager" in motivo


def test_motivo_modelo_incompativel_cabecalho_de_midia_em_finalidade_sem_arquivo():
    motivo = fin.motivo_modelo_incompativel("lembrete_img", _comps_cabecalho("IMAGE"), "lembrete_consulta")
    assert "lembrete_img" in motivo
    assert "cabeçalho de mídia" in motivo


# Item 4.19: o motivo cita todos os formatos de mídia que a conferência recusa, também o GIF.
def test_motivo_do_cabecalho_de_midia_cita_o_gif():
    motivo = fin.motivo_modelo_incompativel("lembrete_gif", _comps_cabecalho("GIF"), "lembrete_consulta")
    assert "(documento, imagem, vídeo ou GIF)" in motivo


def test_motivo_modelo_incompativel_confere_a_contagem_antes_do_cabecalho():
    motivo = fin.motivo_modelo_incompativel("doc_2", _comps_cabecalho(None, "{{1}} {{2}}"), "envio_documento")
    assert "possui 2 variáveis no corpo" in motivo


# ── o que o envio da finalidade não preenche (item 4.18) ──────────────────────

_URL_DINAMICA = {"type": "URL", "text": "Abrir", "url": "https://q.example/a/{{1}}"}
_URL_CODIFICADA = {"type": "URL", "text": "Abrir", "url": "https://q.example/a/%7B%7B1%7D%7D"}
_URL_FIXA = {"type": "URL", "text": "Site", "url": "https://q.example/"}
_RESPOSTA = {"type": "QUICK_REPLY", "text": "Ok"}
_CODIGO = {"type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código"}
_CUPOM = {"type": "COPY_CODE", "example": "QION10"}


def _comps_envio(cabecalho=None, botoes=None, corpo="{{1}} {{2}} {{3}} {{4}}"):
    comps = [{"type": "BODY", "text": corpo}]
    if cabecalho:
        comps.insert(0, cabecalho)
    if botoes is not None:
        comps.append({"type": "BUTTONS", "buttons": botoes})
    return json.dumps(comps)


def test_motivo_recusa_cabecalho_de_texto_com_variavel():
    cabecalho = {"type": "HEADER", "format": "TEXT", "text": "Olá, {{1}}"}
    motivo = fin.motivo_modelo_incompativel("lembrete_titulo", _comps_envio(cabecalho), "lembrete_consulta")
    assert motivo is not None
    assert "cabeçalho de texto com variável" in motivo
    assert "lembrete_titulo" in motivo


def test_motivo_recusa_cabecalho_de_localizacao():
    cabecalho = {"type": "HEADER", "format": "LOCATION"}
    motivo = fin.motivo_modelo_incompativel("lembrete_mapa", _comps_envio(cabecalho), "lembrete_consulta")
    assert motivo is not None
    assert "cabeçalho de localização" in motivo


@pytest.mark.parametrize(
    "botao", [_URL_DINAMICA, _URL_CODIFICADA, _CODIGO, _CUPOM], ids=["link", "link-codificado", "codigo", "cupom"]
)
def test_motivo_recusa_botao_com_variavel_em_finalidade_que_nao_preenche_botao(botao):
    motivo = fin.motivo_modelo_incompativel("lembrete_botao", _comps_envio(botoes=[botao]), "lembrete_consulta")
    assert motivo is not None
    assert "1º botão" in motivo


@pytest.mark.parametrize(
    ("finalidade", "botoes"),
    [("enviar_convite", [_URL_DINAMICA, _URL_DINAMICA]), ("enviar_nova_senha", [_CODIGO, _CUPOM])],
    ids=["link", "codigo"],
)
def test_motivo_recusa_segundo_botao_com_variavel_que_o_envio_nao_preenche(finalidade, botoes):
    motivo = fin.motivo_modelo_incompativel("modelo_2", _comps_envio(botoes=botoes, corpo="{{1}}"), finalidade)
    assert motivo is not None
    assert "2º botão" in motivo


def test_motivo_aceita_cabecalho_de_texto_fixo_e_botoes_sem_variavel():
    cabecalho = {"type": "HEADER", "format": "TEXT", "text": "Clínica"}
    comps = _comps_envio(cabecalho, [_RESPOSTA, _URL_FIXA])
    assert fin.motivo_modelo_incompativel("lembrete_ok", comps, "lembrete_consulta") is None


def test_motivo_aceita_o_primeiro_botao_preenchido_e_os_outros_sem_variavel():
    comps = _comps_envio(botoes=[_URL_DINAMICA, _RESPOSTA, _URL_FIXA], corpo="{{1}}")
    assert fin.motivo_modelo_incompativel("convite_ok", comps, "enviar_convite") is None
