import re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from app.services.editor_imagens import CONTEXTOS_VALIDOS, NOME_ARQUIVO_RE, pasta_contexto
from app.services.html_seguro import IMG_SRC_ASSINATURA_RE as _IMG_SRC_ASSINATURA_RE
from app.services.html_seguro import IMG_SRC_LOGOMARCA_PF_RE as _IMG_SRC_LOGOMARCA_PF_RE
from app.services.html_seguro import IMG_SRC_LOGOMARCA_PJ_RE as _IMG_SRC_LOGOMARCA_PJ_RE
from app.sync.paths_frozen import pasta_quion

_APP_DIR = Path(__file__).parent.parent
_STATIC_DIR = _APP_DIR / "static"

_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_SRC_RE = re.compile(r'\bsrc="([^"]*)"')
_IMG_SRC_EDITOR_RE = re.compile(r"^/api/editor/imagens/([a-z_]+)/([0-9a-f]{32}\.webp)$")


def _resolver_tag_imagem_editor(tag: str) -> str:
    m = _IMG_SRC_RE.search(tag)
    if not m:
        return tag
    match = _IMG_SRC_EDITOR_RE.match(m.group(1))
    if not match:
        return tag
    contexto, arquivo = match.group(1), match.group(2)
    if contexto not in CONTEXTOS_VALIDOS or not NOME_ARQUIVO_RE.match(arquivo):
        return ""
    caminho = pasta_contexto(contexto) / arquivo
    if not caminho.exists():
        return ""
    return tag[: m.start(1)] + caminho.as_uri() + tag[m.end(1) :]


def resolver_imagens_editor_pdf(html: str) -> str:
    """Reescreve <img src="/api/editor/imagens/{contexto}/{arquivo}"> para URI de
    arquivo local (WeasyPrint não resolve rotas autenticadas). Imagem ausente ou
    nome fora do padrão ⇒ remove a tag; nunca quebra a geração do PDF."""
    return _IMG_TAG_RE.sub(lambda m: _resolver_tag_imagem_editor(m.group(0)), html)


def _resolver_tag_imagem_perfil(tag: str) -> str:
    m = _IMG_SRC_RE.search(tag)
    if not m:
        return tag
    src = m.group(1)
    if match := _IMG_SRC_ASSINATURA_RE.match(src):
        caminho = pasta_quion() / "uploads_perfil" / "assinaturas" / match.group(1)
    elif match := (_IMG_SRC_LOGOMARCA_PF_RE.match(src) or _IMG_SRC_LOGOMARCA_PJ_RE.match(src)):
        caminho = pasta_quion() / "uploads_perfil" / "logomarcas" / match.group(1)
    else:
        return tag
    if not caminho.exists():
        return ""
    return tag[: m.start(1)] + caminho.as_uri() + tag[m.end(1) :]


def resolver_imagens_perfil_pdf(html: str) -> str:
    """Reescreve <img src="..."> de assinatura/logomarca (rotas autenticadas de
    /profissional, /identity e /pessoas-juridicas) para URI de arquivo local
    (WeasyPrint não resolve rotas autenticadas). Imagem ausente ⇒ remove a tag;
    nunca quebra a geração do PDF."""
    return _IMG_TAG_RE.sub(lambda m: _resolver_tag_imagem_perfil(m.group(0)), html)


# Item 25.4: segunda barreira do HTML rico. O PDF só lê data: e arquivo de static/ e das pastas de imagens do sistema;
# endereço com ".." que escapou da limpeza ou outro protocolo não é aberto.
def _endereco_permitido(url: str) -> bool:
    if url.startswith("data:"):
        return True
    partes = urlsplit(url)
    if partes.scheme != "file" or partes.netloc not in ("", "localhost"):
        return False
    caminho = Path(url2pathname(partes.path)).resolve()
    pastas = (_STATIC_DIR, pasta_quion() / "uploads_editor", pasta_quion() / "uploads_perfil")
    return any(caminho.is_relative_to(pasta.resolve()) for pasta in pastas)


def _buscador_restrito(weasyprint):
    class BuscadorRestrito(weasyprint.URLFetcher):
        def fetch(self, url, headers=None):
            if not _endereco_permitido(url):
                raise ValueError("Endereço fora das pastas que o PDF pode ler.")
            return super().fetch(url, headers)

    return BuscadorRestrito(allowed_protocols=("data", "file"))


def gerar_bytes_pdf(html: str) -> bytes:
    import weasyprint  # lazy: requer GTK/Pango/Cairo no runtime

    return weasyprint.HTML(
        string=html,
        base_url=_STATIC_DIR.as_uri() + "/",
        url_fetcher=_buscador_restrito(weasyprint),
    ).write_pdf()
