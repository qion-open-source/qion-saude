import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.dependencies import get_current_user, get_db
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.services import pagamentos_cadastro as svc
from app.services.pagamentos.exceptions import PagamentoGatewayError
from app.services.recusas import AcessoNegadoError, RegistroNaoEncontradoError
from app.utils import aplicar_toast, paginar, resolver_page_size

router = APIRouter()
_templates = make_templates()

_EMPRESAS = "/identity/pagamentos/empresas/"
_CREDENCIAIS = "/identity/pagamentos/credenciais/"


def _voltar_empresas(empresa_id: int, ret_page: int, ret_q: str, ret_page_size: int = 0) -> str:
    if not ret_page:
        return f"{_EMPRESAS}?_anchor=empresa-pag-row-{empresa_id}"
    qs = f"page={ret_page}&page_size={resolver_page_size(ret_page_size)}"
    if ret_q:
        qs += f"&q={quote(ret_q)}"
    return f"{_EMPRESAS}?{qs}&_anchor=empresa-pag-row-{empresa_id}"


def _ctx_empresas(
    conn: sqlite3.Connection, q: str, page: int, page_size: int | None, primeiro_registro: int | None = None
) -> dict:
    busca = q or None
    por_pagina = resolver_page_size(page_size)
    paginacao = paginar(svc.contar_empresas(conn, busca=busca), page, por_pagina, primeiro_registro=primeiro_registro)
    empresas = svc.listar_empresas(conn, busca=busca, offset=paginacao["offset"], limit=por_pagina)
    return {"empresas": empresas, "paginacao": paginacao, "q": q, "provedores": svc.PROVEDORES}


def _empresa_ou_404(empresa_id: int, conn: sqlite3.Connection) -> dict:
    try:
        return svc.buscar_empresa(empresa_id, conn)
    except RegistroNaoEncontradoError as e:
        raise ErroTela(str(e), 404) from None


def _inteiro(valor: str) -> int:
    return int(valor) if valor.isdigit() else 0


@router.get("/empresas/", response_class=HTMLResponse)
def empresas_lista(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "pagamentos_cadastro/empresas.html", _ctx_empresas(conn, q, page, page_size)
    )


@router.get("/empresas/buscar", response_class=HTMLResponse)
def empresas_buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request,
        "partials/pagamentos_cadastro/empresas_lista.html",
        _ctx_empresas(conn, q, page, page_size, primeiro_registro),
    )


def _form_empresa(request: Request, contexto: dict, status_code: int = 200):
    base = {"provedores": svc.PROVEDORES, "dados": {}}
    return _templates.TemplateResponse(
        request, "pagamentos_cadastro/empresa_form.html", base | contexto, status_code=status_code
    )


@router.get("/empresas/nova", response_class=HTMLResponse)
def empresas_get_nova(request: Request):
    return _form_empresa(request, {"empresa": None, "action_url": f"{_EMPRESAS}nova", "cancel_url": _EMPRESAS})


@router.post("/empresas/nova")
def empresas_post_nova(
    request: Request,
    nome: str = Form(default=""),
    provedor: str = Form(default=""),
    cnpj: str = Form(default=""),
    site: str = Form(default=""),
    observacoes: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {"nome": nome, "provedor": provedor, "cnpj": cnpj, "site": site, "observacoes": observacoes}
    try:
        empresa_id = svc.criar_empresa(usuario_id, dados, conn)
    except ValueError as e:
        contexto = {"empresa": None, "action_url": f"{_EMPRESAS}nova", "cancel_url": _EMPRESAS}
        return _form_empresa(request, contexto | {"dados": dados, "erro": str(e)}, status_da_recusa(e))
    return RedirectResponse(url=f"{_EMPRESAS}?ok=1&_anchor=empresa-pag-row-{empresa_id}", status_code=303)


@router.get("/empresas/{empresa_id}/editar", response_class=HTMLResponse)
def empresas_get_editar(
    empresa_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
):
    contexto = {
        "empresa": _empresa_ou_404(empresa_id, conn),
        "action_url": f"{_EMPRESAS}{empresa_id}/editar",
        "cancel_url": _voltar_empresas(empresa_id, ret_page, ret_q, ret_page_size),
        "ret_page": ret_page,
        "ret_q": ret_q,
        "ret_page_size": ret_page_size,
    }
    return _form_empresa(request, contexto)


@router.post("/empresas/{empresa_id}/editar")
def empresas_post_editar(
    empresa_id: int,
    request: Request,
    nome: str = Form(default=""),
    cnpj: str = Form(default=""),
    site: str = Form(default=""),
    observacoes: str = Form(default=""),
    ret_page: str = Form(default="0"),
    ret_q: str = Form(default=""),
    ret_page_size: str = Form(default="0"),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {"nome": nome, "cnpj": cnpj, "site": site, "observacoes": observacoes}
    pagina, tamanho = _inteiro(ret_page), _inteiro(ret_page_size)
    voltar = _voltar_empresas(empresa_id, pagina, ret_q, tamanho)
    try:
        svc.atualizar_empresa(empresa_id, usuario_id, dados, conn)
    except ValueError as e:
        contexto = {
            "empresa": _empresa_ou_404(empresa_id, conn),
            "action_url": f"{_EMPRESAS}{empresa_id}/editar",
            "cancel_url": voltar,
            "ret_page": pagina,
            "ret_q": ret_q,
            "ret_page_size": tamanho,
            "dados": dados,
            "erro": str(e),
        }
        return _form_empresa(request, contexto, status_da_recusa(e))
    return RedirectResponse(url=voltar.replace("?", "?ok=1&", 1), status_code=303)


def _linha_empresa(request: Request, empresa_id: int, conn: sqlite3.Connection, erro: str | None):
    contexto = {"empresa": _empresa_ou_404(empresa_id, conn), "provedores": svc.PROVEDORES}
    resposta = _templates.TemplateResponse(request, "partials/pagamentos_cadastro/empresa_linha.html", contexto)
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/empresas/{empresa_id}/ativar")
def empresas_post_ativar(
    request: Request,
    empresa_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.reativar_empresa(empresa_id, usuario_id, conn)
    except ValueError as e:  # noqa: BR6 — a linha volta como está, com o motivo no aviso
        erro = str(e)
    return _linha_empresa(request, empresa_id, conn, erro)


@router.post("/empresas/{empresa_id}/desativar")
def empresas_post_desativar(
    request: Request,
    empresa_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.desativar_empresa(empresa_id, usuario_id, conn)
    except ValueError as e:  # noqa: BR6 — a linha volta como está, com o motivo no aviso
        erro = str(e)
    return _linha_empresa(request, empresa_id, conn, erro)


def _lista_credenciais(request: Request, usuario_id: int, conn: sqlite3.Connection, erro: str = "", status: int = 200):
    contexto = {
        "credenciais": svc.listar_credenciais(usuario_id, conn),
        "titulares": svc.TITULARES,
        "ambientes": svc.AMBIENTES,
        "erro": erro,
    }
    return _templates.TemplateResponse(request, "pagamentos_cadastro/credenciais.html", contexto, status_code=status)


@router.get("/credenciais/", response_class=HTMLResponse)
def credenciais_lista(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _lista_credenciais(request, usuario_id, conn)


def _form_credencial(request: Request, usuario_id: int, conn: sqlite3.Connection, contexto: dict, status: int = 200):
    base = {
        "credencial": None,
        "empresas": svc.listar_empresas_ativas(conn),
        "pjs": svc.listar_pjs_ativas(usuario_id, conn),
        "titulares": svc.TITULARES,
        "ambientes": svc.AMBIENTES,
        "dados": {},
        "cancel_url": _CREDENCIAIS,
    }
    return _templates.TemplateResponse(
        request, "pagamentos_cadastro/credencial_form.html", base | contexto, status_code=status
    )


@router.get("/credenciais/nova", response_class=HTMLResponse)
def credenciais_get_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _form_credencial(request, usuario_id, conn, {"action_url": f"{_CREDENCIAIS}nova"})


@router.post("/credenciais/nova")
def credenciais_post_nova(
    request: Request,
    empresa_id: str = Form(default=""),
    titular_tipo: str = Form(default=""),
    pessoa_juridica_id: str = Form(default=""),
    ambiente: str = Form(default=""),
    api_key: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {
        "empresa_id": _inteiro(empresa_id),
        "titular_tipo": titular_tipo,
        "pessoa_juridica_id": _inteiro(pessoa_juridica_id),
        "ambiente": ambiente,
    }
    try:
        svc.criar_credencial(usuario_id, dados | {"api_key": api_key}, conn)
    except ValueError as e:
        # A chave digitada não volta para a tela: o campo de senha recomeça vazio.
        contexto = {"action_url": f"{_CREDENCIAIS}nova", "dados": dados, "erro": str(e)}
        return _form_credencial(request, usuario_id, conn, contexto, status_da_recusa(e))
    return RedirectResponse(url=f"{_CREDENCIAIS}?ok=1", status_code=303)


def _credencial_da_tela(credencial_id: int, usuario_id: int, conn: sqlite3.Connection) -> dict:
    try:
        return svc.buscar_credencial(credencial_id, usuario_id, conn)
    except (RegistroNaoEncontradoError, AcessoNegadoError) as e:
        raise ErroTela(str(e), status_da_recusa(e)) from None


@router.get("/credenciais/{credencial_id}/chave", response_class=HTMLResponse)
def credenciais_get_chave(
    credencial_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    contexto = {
        "credencial": _credencial_da_tela(credencial_id, usuario_id, conn),
        "action_url": f"{_CREDENCIAIS}{credencial_id}/chave",
    }
    return _form_credencial(request, usuario_id, conn, contexto)


@router.post("/credenciais/{credencial_id}/chave")
async def credenciais_post_chave(
    credencial_id: int,
    request: Request,
    api_key: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    credencial = _credencial_da_tela(credencial_id, usuario_id, conn)
    try:
        desligada = await svc.trocar_chave(credencial_id, usuario_id, {"api_key": api_key}, conn)
    except (ValueError, PagamentoGatewayError) as e:
        contexto = {"credencial": credencial, "action_url": f"{_CREDENCIAIS}{credencial_id}/chave", "erro": str(e)}
        status = status_da_recusa(e) if isinstance(e, ValueError) else 502
        return _form_credencial(request, usuario_id, conn, contexto, status)
    return RedirectResponse(url=f"{_CREDENCIAIS}?ok={'reativar' if desligada else '1'}", status_code=303)


@router.post("/credenciais/{credencial_id}/ativar")
async def credenciais_post_ativar(
    credencial_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    _credencial_da_tela(credencial_id, usuario_id, conn)
    try:
        await svc.ativar_credencial(credencial_id, usuario_id, conn)
    except ValueError as e:
        return _lista_credenciais(request, usuario_id, conn, str(e), status_da_recusa(e))
    except PagamentoGatewayError as e:
        return _lista_credenciais(request, usuario_id, conn, str(e), 502)
    return RedirectResponse(url=f"{_CREDENCIAIS}?ok=1", status_code=303)


@router.post("/credenciais/{credencial_id}/desativar")
def credenciais_post_desativar(
    credencial_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    _credencial_da_tela(credencial_id, usuario_id, conn)
    try:
        svc.desativar_credencial(credencial_id, usuario_id, conn)
    except ValueError as e:
        return _lista_credenciais(request, usuario_id, conn, str(e), status_da_recusa(e))
    return RedirectResponse(url=f"{_CREDENCIAIS}?ok=1", status_code=303)
