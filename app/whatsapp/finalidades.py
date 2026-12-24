"""Catálogo canônico de finalidades de mensagens WhatsApp (QiON).

Fonte única dos labels e do contrato de variáveis por finalidade — ver
docs/especificacao_mensageria_tipos_mensagem.md §2 e §4.7. Consumido por
services/mensageria.py (montagem de componentes e validação de contrato de
vinculação), pelos routers de mensageria/documentos/identity, e exposto ao
Jinja2 como filtro `finalidade_label` (app/jinja_filters.py).
"""

import json
import re

FINALIDADE_LABELS: dict[str, str] = {
    "confirmacao_agendamento": "Envio de Confirmação do Agendamento",
    "lembrete_consulta": "Envio de Lembrete de Atendimento",
    "envio_documento": "Envio de Documento sem Aceite",
    "envio_documento_aceite": "Envio de Documento com Aceite",
    "mensagem_resposta": "Envio de Resposta na Janela de 24 horas da Meta",
    "mensagem_livre": "Envio de Mensagem com Texto Livre",
    "enviar_nova_senha": "Envio de Nova Senha",
    "enviar_convite": "Envio de Convite para Usuário",
    "recuperar_senha": "Recuperação de Senha",
    "envio_cobranca": "Envio de Cobrança via WhatsApp",
}

# Todas as finalidades menos `mensagem_resposta`, que é sempre texto livre
# dentro da janela de 24h e não se vincula a um template Meta (§4.3).
FINALIDADES_COM_TEMPLATE: tuple[str, ...] = tuple(chave for chave in FINALIDADE_LABELS if chave != "mensagem_resposta")

# Descrição ordenada das variáveis do BODY exigidas por cada finalidade (§4.7)
# — fonte única: CONTRATO_VARIAVEIS (contagem) é derivado do tamanho de cada
# lista abaixo, nunca mantido separadamente (evita divergência entre os dois).
# `mensagem_resposta` não consta: não se vincula a template.
CONTRATO_VARIAVEIS_DESCRICAO: dict[str, list[str]] = {
    "confirmacao_agendamento": [
        "Nome do paciente",
        "Data/hora do atendimento",
        "Nome do profissional",
        "Endereço da clínica",
    ],
    "lembrete_consulta": [
        "Nome do paciente",
        "Data/hora do atendimento",
        "Nome do profissional",
        "Endereço da clínica",
    ],
    "envio_documento": [
        "Nome da pessoa",
        "Título do documento",
        "Nome do profissional",
        "Nome da clínica",
    ],
    "envio_documento_aceite": [
        "Nome da pessoa",
        "Título do documento",
        "Nome do profissional",
        "Nome da clínica",
    ],
    "mensagem_livre": [
        "Nome da pessoa",
        "Conteúdo digitado pelo operador",
        "Nome do profissional",
        "Nome da clínica",
    ],
    # `enviar_nova_senha`/`recuperar_senha`: a Meta reclassificou estes templates
    # de UTILITY para AUTHENTICATION — corpo fixo de 1 variável (o código de
    # verificação de 6 dígitos, nunca a senha real) + botão "Copiar código" que
    # carrega o próprio código (ver montar_componentes_finalidade(botao_codigo=...)).
    "enviar_nova_senha": ["Código de verificação"],
    "enviar_convite": ["E-mail do convidado"],
    "recuperar_senha": ["Código de verificação"],
    # `envio_cobranca`: 3 variáveis de texto do BODY. A URL do checkout é resolvida
    # à parte, como sufixo do botão CTA URL dinâmico (não entra na contagem {{n}}
    # do BODY) — ver montar_componentes_finalidade(botao_url=...).
    "envio_cobranca": ["Nome do paciente", "Valor da cobrança", "Data de vencimento"],
}

# Contagem de placeholders {{n}} exigida no BODY do template Meta vinculado a
# cada finalidade — derivada de CONTRATO_VARIAVEIS_DESCRICAO (fonte única).
CONTRATO_VARIAVEIS: dict[str, int] = {
    chave: len(descricoes) for chave, descricoes in CONTRATO_VARIAVEIS_DESCRICAO.items()
}

_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")


def finalidade_label(chave: str | None) -> str:
    return FINALIDADE_LABELS.get(chave or "", chave or "")


# Cada parâmetro do body vai em uma linha: sem quebra, tabulação ou espaços repetidos.
def _sanear_parametro_texto(valor: str | None) -> str:
    return " ".join((valor or "").split())


def contar_variaveis_body(componentes_json: str) -> int:
    """Conta os placeholders distintos {{n}} do componente BODY de um template
    (JSON bruto de wapp_templates.componentes) — usado tanto para validar o
    contrato na vinculação quanto para exibir a contagem na tela de templates."""
    componentes = json.loads(componentes_json or "[]")
    indices: set[int] = set()
    for comp in componentes:
        if (comp.get("type") or "").upper() == "BODY":
            indices.update(int(n) for n in _PLACEHOLDER_RE.findall(comp.get("text", "")))
    return len(indices)


# Finalidades cujo envio preenche o 1º botão do modelo (URL dinâmica) — ver montar_componentes_finalidade.
FINALIDADES_COM_BOTAO_URL: frozenset[str] = frozenset({"enviar_convite", "envio_cobranca"})


# Item 4.13: o 1º botão é de URL e termina em /{{1}}, sem outro {{ (nem %7B%7B) antes — senão o link sai quebrado.
def botao_url_valido(componentes_json: str) -> bool:
    componentes = json.loads(componentes_json or "[]")
    for comp in componentes:
        if (comp.get("type") or "").upper() not in ("BUTTONS", "BUTTON"):
            continue
        botoes = comp.get("buttons") or []
        if not botoes or (botoes[0].get("type") or "").upper() != "URL":
            return False
        url = botoes[0].get("url") or ""
        if not url.endswith("/{{1}}"):
            return False
        prefixo = url[: -len("{{1}}")]
        return "{{" not in prefixo and "%7b%7b" not in prefixo.lower()
    return False


# Finalidades cujo envio preenche o 1º botão do modelo com o código de verificação — ver montar_componentes_finalidade.
FINALIDADES_COM_BOTAO_CODIGO: frozenset[str] = frozenset({"enviar_nova_senha", "recuperar_senha"})


# Item 4.15: o botão de código é criado como OTP, e a Meta o devolve na listagem como URL com {{1}}.
def botao_codigo_valido(componentes_json: str) -> bool:
    componentes = json.loads(componentes_json or "[]")
    for comp in componentes:
        if (comp.get("type") or "").upper() not in ("BUTTONS", "BUTTON"):
            continue
        botoes = comp.get("buttons") or []
        if not botoes:
            return False
        tipo = (botoes[0].get("type") or "").upper()
        return tipo == "OTP" or (tipo == "URL" and "{{1}}" in (botoes[0].get("url") or ""))
    return False


# Finalidades cujo envio põe o PDF no cabeçalho do modelo — ver criar_envio_documento em services/mensageria.py.
FINALIDADES_COM_CABECALHO_DOCUMENTO: frozenset[str] = frozenset({"envio_documento", "envio_documento_aceite"})

# Cabeçalhos de mídia: o envio do modelo tem de mandar o arquivo, senão a Meta recusa.
_FORMATOS_CABECALHO_MIDIA: frozenset[str] = frozenset({"DOCUMENT", "IMAGE", "VIDEO", "GIF"})


def _formato_cabecalho(componentes_json: str) -> str | None:
    for comp in json.loads(componentes_json or "[]"):
        if (comp.get("type") or "").upper() == "HEADER":
            return (comp.get("format") or "TEXT").upper()
    return None


# Item 4.16: na listagem da Meta, o cabeçalho de arquivo vem como HEADER com format DOCUMENT.
def cabecalho_documento_valido(componentes_json: str) -> bool:
    return _formato_cabecalho(componentes_json) == "DOCUMENT"


def cabecalho_de_midia(componentes_json: str) -> bool:
    return _formato_cabecalho(componentes_json) in _FORMATOS_CABECALHO_MIDIA


# Item 4.18: o envio não preenche a variável do cabeçalho de texto nem a localização; a Meta recusa (erro 132000).
def cabecalho_sem_preenchimento(componentes_json: str) -> str | None:
    for comp in json.loads(componentes_json or "[]"):
        if (comp.get("type") or "").upper() != "HEADER":
            continue
        formato = (comp.get("format") or "TEXT").upper()
        if formato == "LOCATION":
            return "de localização"
        if formato == "TEXT" and "{{" in (comp.get("text") or ""):
            return "de texto com variável"
        return None
    return None


# Item 4.18: botão que leva um valor no envio — link com variável, código (OTP) ou cupom (COPY_CODE).
def _botao_com_variavel(botao: dict) -> bool:
    tipo = (botao.get("type") or "").upper()
    url = (botao.get("url") or "").lower()
    return tipo in ("OTP", "COPY_CODE") or (tipo == "URL" and ("{{" in url or "%7b%7b" in url))


# Item 4.18: o envio só preenche o 1º botão, e só nas finalidades de link ou de código; devolve a posição (1, 2, ...)
# do primeiro botão com variável que fica sem valor.
def botao_sem_preenchimento(componentes_json: str, finalidade: str) -> int | None:
    preenche_o_primeiro = finalidade in FINALIDADES_COM_BOTAO_URL or finalidade in FINALIDADES_COM_BOTAO_CODIGO
    for comp in json.loads(componentes_json or "[]"):
        if (comp.get("type") or "").upper() not in ("BUTTONS", "BUTTON"):
            continue
        for posicao, botao in enumerate(comp.get("buttons") or [], start=1):
            if (posicao > 1 or not preenche_o_primeiro) and _botao_com_variavel(botao):
                return posicao
        return None
    return None


# Itens 4.13, 4.15, 4.16 e 4.18: o que o envio da finalidade preenche tem de existir no modelo, na forma esperada,
# e o modelo não pode pedir valor que o envio não manda.
def motivo_modelo_incompativel(nome: str, componentes_json: str, finalidade: str) -> str | None:
    rotulo = finalidade_label(finalidade)
    ajuste = "Ajuste o modelo no Meta Business Manager e sincronize novamente."
    esperado = CONTRATO_VARIAVEIS[finalidade]
    encontrado = contar_variaveis_body(componentes_json)
    if encontrado != esperado:
        variavel_enc = "variável" if encontrado == 1 else "variáveis"
        ordem = ", ".join(f"{i}. {desc}" for i, desc in enumerate(CONTRATO_VARIAVEIS_DESCRICAO[finalidade], start=1))
        return (
            f"O modelo '{nome}' possui {encontrado} {variavel_enc} no corpo; "
            f"a finalidade '{rotulo}' exige {esperado}, nesta ordem: {ordem}. {ajuste}"
        )
    if finalidade in FINALIDADES_COM_CABECALHO_DOCUMENTO:
        if not cabecalho_documento_valido(componentes_json):
            return (
                f"O modelo '{nome}' não tem o cabeçalho de documento que a finalidade '{rotulo}' exige: o "
                f"cabeçalho deve ser de mídia do tipo Documento, que leva o PDF. {ajuste}"
            )
    elif cabecalho_de_midia(componentes_json):
        return (
            f"O modelo '{nome}' tem um cabeçalho de mídia (documento, imagem, vídeo ou GIF) que a finalidade "
            f"'{rotulo}' não preenche: use um modelo sem cabeçalho ou com cabeçalho de texto sem variável. {ajuste}"
        )
    elif (cabecalho := cabecalho_sem_preenchimento(componentes_json)) is not None:
        return (
            f"O modelo '{nome}' tem um cabeçalho {cabecalho} que a finalidade '{rotulo}' não preenche: use um "
            f"modelo sem cabeçalho ou com cabeçalho de texto sem variável. {ajuste}"
        )
    if finalidade in FINALIDADES_COM_BOTAO_URL and not botao_url_valido(componentes_json):
        return (
            f"O modelo '{nome}' não tem o botão de link que a finalidade "
            f"'{rotulo}' exige: o 1º botão deve ser de URL dinâmica terminada em "
            "/{{1}}, com um único {{1}} (na tela da Meta, digite o endereço só até a barra). " + ajuste
        )
    if finalidade in FINALIDADES_COM_BOTAO_CODIGO and not botao_codigo_valido(componentes_json):
        return (
            f"O modelo '{nome}' não tem o botão \"Copiar código\" que a finalidade "
            f"'{rotulo}' exige: o 1º botão deve ser o de código, que a Meta oferece no "
            "modelo da categoria Autenticação. " + ajuste
        )
    posicao = botao_sem_preenchimento(componentes_json, finalidade)
    if posicao is not None:
        return (
            f"O modelo '{nome}' tem no {posicao}º botão uma variável (link com variável, código ou cupom) que a "
            f"finalidade '{rotulo}' não preenche: use um botão sem variável nessa posição. {ajuste}"
        )
    return None


def montar_componentes_finalidade(
    template_componentes_json: str,
    variaveis: list[str],
    header_documento: dict | None = None,
    botao_url: str | None = None,
    botao_codigo: str | None = None,
) -> list[dict]:
    """Monta os componentes Meta (header opcional + body + botão opcional) para o
    envio de um template, a partir da estrutura do template vinculado
    (HEADER/BODY/BUTTONS) e da lista ordenada de variáveis do contrato da
    finalidade (§4.7). `variaveis` deve ter exatamente a contagem exigida pelo
    contrato — a vinculação já valida essa contagem contra o BODY do template
    (services/mensageria.py: atualizar_finalidade_template).

    O componente de botão tem dois modos, mutuamente exclusivos:

    - `botao_url` (CTA URL dinâmico): o parâmetro do botão é só o último segmento
      do path (o sufixo que a Meta substitui após o prefixo fixo registrado no
      template), nunca a URL inteira. Usado por `envio_cobranca`/`enviar_convite`.
    - `botao_codigo` (botão "Copiar código" de template AUTHENTICATION): o
      parâmetro do botão é o **valor literal** passado — o próprio código de
      verificação —, sem a lógica de sufixo de URL. Usado por
      `enviar_nova_senha`/`recuperar_senha`.
    """
    if botao_url and botao_codigo:
        raise ValueError("botao_url e botao_codigo são mutuamente exclusivos.")
    tpl_comps = json.loads(template_componentes_json or "[]")
    componentes: list[dict] = []
    for tc in tpl_comps:
        tipo = (tc.get("type") or "").upper()
        if tipo == "HEADER" and header_documento:
            componentes.append(
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "document",
                            "document": {
                                "id": "__upload_pendente__",
                                "filename": header_documento["filename"],
                            },
                        }
                    ],
                }
            )
        elif tipo == "BODY":
            componentes.append(
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": _sanear_parametro_texto(v)} for v in variaveis],
                }
            )
        elif tipo in ("BUTTONS", "BUTTON") and (botao_url or botao_codigo):
            valor = botao_codigo if botao_codigo else botao_url.rstrip("/").rsplit("/", 1)[-1]
            componentes.append(
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": valor}],
                }
            )
    return componentes
