import re

import nh3

# Fonte única da limpeza de HTML rico: exibição, PDF, importação, gravação e entrada dos editores.
_TAGS: set[str] = {
    "a",
    "b",
    "blockquote",
    "br",
    "caption",
    "code",
    "col",
    "colgroup",
    "del",
    "div",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "hr",
    "i",
    "img",
    "ins",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "span",
    "strong",
    "sub",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "u",
    "ul",
}
_ATRIBUTOS: dict[str, set[str]] = {
    "a": {"href", "target"},
    "blockquote": {"class"},
    "code": {"class"},
    "col": {"width"},
    "div": {"class", "style"},
    "h1": {"class"},
    "h2": {"class"},
    "h3": {"class"},
    "h4": {"class"},
    "img": {"src", "alt", "width", "height", "style"},
    "li": {"class"},
    "ol": {"class", "style"},
    "p": {"class", "style"},
    "pre": {"class"},
    "span": {"class", "style"},
    "table": {"style"},
    "td": {"colspan", "rowspan", "style"},
    "th": {"colspan", "rowspan", "style"},
    "ul": {"class", "style"},
}
# Item 24.35: style só com propriedades que não buscam arquivo (sem url(), image-set() nem os atalhos background e
# list-style); fora da lista também position, que tira o texto do lugar. O nh3 reescreve o que fica sem espaços.
_PROPRIEDADES_STYLE: set[str] = {
    "background-color",
    "border",
    "border-bottom",
    "border-collapse",
    "border-color",
    "border-left",
    "border-right",
    "border-spacing",
    "border-style",
    "border-top",
    "border-width",
    "box-sizing",
    "color",
    "direction",
    "display",
    "float",
    "font",
    "font-family",
    "font-size",
    "font-stretch",
    "font-style",
    "font-variant",
    "font-weight",
    "height",
    "letter-spacing",
    "line-height",
    "list-style-type",
    "margin",
    "margin-bottom",
    "margin-left",
    "margin-right",
    "margin-top",
    "max-height",
    "max-width",
    "min-height",
    "min-width",
    "padding",
    "padding-bottom",
    "padding-left",
    "padding-right",
    "padding-top",
    "text-align",
    "text-decoration",
    "text-indent",
    "text-transform",
    "unicode-bidi",
    "vertical-align",
    "white-space",
    "width",
    "word-break",
    "word-spacing",
}

# Só imagens do editor, de /static/ e de perfil (assinatura e logomarcas dos modelos): bloqueia URL externa,
# data: e javascript: em <img src>.
_SRC_PREFIXOS_PERMITIDOS = ("/api/editor/imagens/", "/static/")
IMG_SRC_ASSINATURA_RE = re.compile(r"^/profissional/assinatura/([^/]+)$")
IMG_SRC_LOGOMARCA_PF_RE = re.compile(r"^/identity/configuracoes/perfil/logomarca/([^/]+)$")
IMG_SRC_LOGOMARCA_PJ_RE = re.compile(r"^/pessoas-juridicas/\d+/logomarca/([^/]+)$")
_SRC_PERFIL = (IMG_SRC_ASSINATURA_RE, IMG_SRC_LOGOMARCA_PF_RE, IMG_SRC_LOGOMARCA_PJ_RE)
# Item 25.4: o navegador desfaz "..", "%2e" e "\" antes do pedido, e o PDF junta o src com a pasta static/; fora
# destes caracteres e com "..", o endereço sai da pasta (ou chama outra rota com o cookie de quem abriu).
_SRC_CARACTERES_RE = re.compile(r"^/[A-Za-z0-9_./-]+$")
# Item 25.4: só as classes que o editor grava; classe do sistema (notification, d-none) cobre ou esconde a tela.
_CLASSE_DO_EDITOR_RE = re.compile(
    r"ql-(align-[a-z]+|indent-[1-8]|font-[a-z]+|size-[a-z]+|direction-rtl|code-block|code-block-container|syntax)"
)
_RE_IMG_SEM_SRC = re.compile(r"<img(?![^>]*\ssrc=)[^>]*>")


def _src_permitido(valor: str) -> bool:
    if not _SRC_CARACTERES_RE.match(valor) or ".." in valor:
        return False
    return valor.startswith(_SRC_PREFIXOS_PERMITIDOS) or any(padrao.match(valor) for padrao in _SRC_PERFIL)


def _classes_do_editor(valor: str) -> str | None:
    classes = [classe for classe in valor.split() if _CLASSE_DO_EDITOR_RE.fullmatch(classe)]
    return " ".join(classes) or None


def _filtrar_atributo(tag: str, attr: str, value: str) -> str | None:
    if tag == "img" and attr == "src":
        return value if _src_permitido(value) else None
    if attr == "class":
        return _classes_do_editor(value)
    return value


def limpar_html_rico(valor: str | None) -> str:
    if not valor:
        return ""
    return nh3.clean(
        valor,
        tags=_TAGS,
        attributes=_ATRIBUTOS,
        attribute_filter=_filtrar_atributo,
        filter_style_properties=_PROPRIEDADES_STYLE,
    )


def remover_imagens_sem_origem(html_limpo: str) -> tuple[str, int]:
    resultado, removidas = _RE_IMG_SEM_SRC.subn("", html_limpo)
    return resultado.strip(), removidas
