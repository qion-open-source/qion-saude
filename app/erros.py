from html import escape
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.jinja_filters import make_templates
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.utils import aplicar_toast

_templates = make_templates()

_TITULOS = {
    400: "Pedido inválido",
    403: "Acesso negado",
    404: "Não encontrado",
    405: "Ação não disponível por este endereço",
    409: "Ação não permitida agora",
    413: "Arquivo grande demais",
    422: "Dados inválidos",
    503: "Sistema em manutenção",
}


class ErroTela(Exception):
    def __init__(self, mensagem: str, status_code: int = 400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_code = status_code


# Item 1.125: 404 para o que não existe, 403 para o que não é do usuário, 409 para o estado; o resto é 422.
def status_da_recusa(e: ValueError) -> int:
    if isinstance(e, RegistroNaoEncontradoError):
        return 404
    if isinstance(e, AcessoNegadoError):
        return 403
    if isinstance(e, AcaoNaoPermitidaError):
        return 409
    return 422


def pedido_de_navegacao(request: Request) -> bool:
    if request.headers.get("hx-request"):
        return False
    modo = request.headers.get("sec-fetch-mode")
    if modo:
        return modo == "navigate"
    return "text/html" in request.headers.get("accept", "")


def _voltar_url(request: Request) -> str:
    origem = request.headers.get("referer", "")
    partes = urlsplit(origem)
    if origem and partes.netloc == request.url.netloc and partes.path != request.url.path:
        return origem
    return "/"


def pagina_erro(request: Request, mensagem: str, status_code: int) -> HTMLResponse:
    titulo = _TITULOS.get(status_code, "Não foi possível concluir" if status_code < 500 else "Erro no servidor")
    contexto = {"titulo": titulo, "mensagem": mensagem, "status_code": status_code, "voltar_url": _voltar_url(request)}
    return _templates.TemplateResponse(request, "erro.html", contexto, status_code=status_code)


def resposta_erro(request: Request, mensagem: str, status_code: int):
    if pedido_de_navegacao(request):
        return pagina_erro(request, mensagem, status_code)
    if request.headers.get("hx-request"):
        resposta = HTMLResponse(escape(mensagem), status_code=status_code)
        aplicar_toast(resposta, erro=mensagem)
        return resposta
    return JSONResponse({"erro": mensagem}, status_code=status_code)
