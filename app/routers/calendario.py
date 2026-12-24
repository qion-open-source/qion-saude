import sqlite3
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from app.dependencies import get_current_user, get_db
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.repositories import calendario as repo
from app.routers._importacao import analisar_upload
from app.services import calendario as svc
from app.services import calendario_importacao as svc_imp
from app.utils import paginar, resolver_page_size

# Leituras diretas via repo (sem passar pelo service) são aceitas neste router para
# verificações de ownership e preenchimento de contexto de template — operações sem
# regra de negócio que não justificam uma camada extra de indireção.
router = APIRouter()
_templates = make_templates()


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_eventos(apenas_ativos=False, conn=conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido)
    eventos = repo.listar_eventos(
        apenas_ativos=False, conn=conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido
    )
    return _templates.TemplateResponse(
        request,
        "calendario/index.html",
        {"eventos": [dict(e) for e in eventos], "paginacao": paginacao, "q": q},
    )


@router.get("/buscar", response_class=HTMLResponse)
def buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_eventos(apenas_ativos=False, conn=conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    eventos = repo.listar_eventos(
        apenas_ativos=False, conn=conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido
    )
    return _templates.TemplateResponse(
        request,
        "partials/calendario/lista.html",
        {"eventos": [dict(e) for e in eventos], "paginacao": paginacao, "q": q},
    )


@router.get("/importar", response_class=HTMLResponse)
def get_importar(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Calendário",
            "voltar_url": "/calendario/",
            "url_analisar": "/calendario/importar/analisar",
            "url_confirmar": "/calendario/importar/confirmar",
            "max_mb": 2,
            "colunas": ["titulo", "data_programada", "tipo", "padrao"],
        },
    )


@router.post("/importar/analisar", response_class=HTMLResponse)
async def post_importar_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(arquivo, conn, svc_imp.validar_arquivo, svc_imp.analisar_para_preview)
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post("/importar/confirmar", response_class=HTMLResponse)
async def post_importar_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/calendario/", "label_ver": "Ver calendário"}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar(conteudo, usuario_id, conn)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/novo", response_class=HTMLResponse)
def get_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(request, "calendario/form.html", {})


@router.post("/novo")
def post_novo(
    request: Request,
    titulo: str = Form(...),
    tipo: Literal["PONTUAL", "FIXO", "MOVEL"] = Form(default="PONTUAL"),
    padrao: str | None = Form(default=None),
    data_programada: str | None = Form(default=None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.criar_evento(
            usuario_id,
            titulo,
            tipo,
            padrao or None,
            data_programada or None,
            conn,
        )
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "calendario/form.html",
            {
                "erro": str(e),
                "titulo": titulo,
                "tipo": tipo,
                "padrao": padrao,
                "data_programada": data_programada,
            },
            status_code=422,
        )
    return RedirectResponse(url="/calendario/?ok=1", status_code=303)


@router.get("/{evento_id}/editar", response_class=HTMLResponse)
def get_editar(
    evento_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    evento = repo.buscar_por_id(evento_id, conn)
    if not evento:
        raise ErroTela("Evento não encontrado", 404)
    return _templates.TemplateResponse(
        request,
        "calendario/form.html",
        {"evento": dict(evento), "ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size},
    )


@router.post("/{evento_id}/editar")
def post_editar(
    evento_id: int,
    request: Request,
    titulo: str = Form(...),
    tipo: Literal["PONTUAL", "FIXO", "MOVEL"] = Form(default="PONTUAL"),
    padrao: str | None = Form(default=None),
    data_programada: str | None = Form(default=None),
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.atualizar(
            evento_id,
            titulo,
            tipo,
            padrao or None,
            data_programada or None,
            conn,
            usuario_id=usuario_id,
        )
    except ValueError as e:
        evento = repo.buscar_por_id(evento_id, conn)
        if not evento:
            raise ErroTela("Evento não encontrado", 404) from None
        return _templates.TemplateResponse(
            request,
            "calendario/form.html",
            {
                "evento": {
                    **dict(evento),
                    "titulo": titulo,
                    "tipo": tipo,
                    "padrao": padrao,
                    "data_programada": data_programada,
                },
                "erro": str(e),
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
            },
            status_code=422,
        )
    qs = f"page={ret_page}&page_size={resolver_page_size(ret_page_size)}"
    if ret_q:
        qs += f"&q={quote(ret_q)}"
    return RedirectResponse(url=f"/calendario/?ok=1&{qs}&_anchor=cal-row-{evento_id}", status_code=303)


@router.post("/{evento_id}/ativar")
def ativar(
    evento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_ativo(evento_id, True, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Evento não encontrado", 404) from None
    atualizado = repo.buscar_por_id(evento_id, conn)
    return _templates.TemplateResponse(
        request,
        "partials/calendario/linha.html",
        {"e": dict(atualizado)},
    )


@router.post("/{evento_id}/desativar")
def desativar(
    evento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_ativo(evento_id, False, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Evento não encontrado", 404) from None
    atualizado = repo.buscar_por_id(evento_id, conn)
    return _templates.TemplateResponse(
        request,
        "partials/calendario/linha.html",
        {"e": dict(atualizado)},
    )
