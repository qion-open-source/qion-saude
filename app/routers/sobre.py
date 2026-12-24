from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, PlainTextResponse

from app import marca
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.settings import settings
from app.sync.paths_frozen import raiz_projeto

CODIGO_FONTE_URL_PADRAO = "https://github.com/qion-open-source/qion-saude"
_TEXTOS_LEGAIS = {
    "licenca": "LICENSE",
    "terceiros": "THIRD_PARTY_NOTICES.md",
    "marca": "LICENSES/LicenseRef-*-Marca.txt",
}

router = APIRouter()
_templates = make_templates()


def codigo_fonte_url() -> str:
    valor = settings.codigo_fonte_url.strip()
    if valor.startswith(("https://", "http://")) and not any(c.isspace() for c in valor):
        return valor
    return CODIGO_FONTE_URL_PADRAO


def _ler_texto(relativo: str) -> str | None:
    for caminho in sorted(raiz_projeto().glob(relativo)):
        try:
            return caminho.read_text(encoding="utf-8")
        except OSError:
            return None
    return None


@router.get("", response_class=HTMLResponse)
def sobre(request: Request):
    return _templates.TemplateResponse(
        request,
        "sobre/index.html",
        {
            "versao": settings.versao,
            "nome_suporte": marca.nome_suporte(),
            "aviso": _ler_texto("NOTICE"),
            "codigo_fonte_url": codigo_fonte_url(),
        },
    )


@router.get("/{nome}", response_class=PlainTextResponse)
def texto_legal(nome: str):
    relativo = _TEXTOS_LEGAIS.get(nome)
    texto = _ler_texto(relativo) if relativo else None
    if texto is None:
        raise ErroTela("Texto não encontrado", 404)
    return PlainTextResponse(texto)
