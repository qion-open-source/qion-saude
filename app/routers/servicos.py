import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from app.dependencies import get_current_user, get_db
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.repositories import servicos as repo
from app.routers._importacao import analisar_upload
from app.services import servicos as svc
from app.services import servicos_importacao as svc_imp
from app.utils import aplicar_toast, paginar, resolver_page_size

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
    total = repo.contar_servicos(apenas_ativos=False, conn=conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido)
    servicos = repo.listar_servicos(
        apenas_ativos=False, conn=conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido
    )
    return _templates.TemplateResponse(
        request,
        "servicos/index.html",
        {"servicos": [dict(s) for s in servicos], "paginacao": paginacao, "q": q},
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
    total = repo.contar_servicos(apenas_ativos=False, conn=conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    servicos = repo.listar_servicos(
        apenas_ativos=False, conn=conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido
    )
    return _templates.TemplateResponse(
        request,
        "partials/servicos/lista.html",
        {"servicos": [dict(s) for s in servicos], "paginacao": paginacao, "q": q},
    )


@router.get("/novo", response_class=HTMLResponse)
def get_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(request, "servicos/form.html", {})


@router.post("/novo")
async def post_novo(
    request: Request,
    codigo: str = Form(...),
    descricao: str = Form(...),
    valor_unitario: float = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.criar(codigo, descricao, conn, usuario_id=usuario_id, valor_unitario=valor_unitario)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "servicos/form.html",
            {
                "erro": str(e),
                "codigo": codigo,
                "descricao": descricao,
                "valor_unitario": valor_unitario,
                "valor_limpo": (await request.form()).get("valor_unitario") == "",
            },
            status_code=422,
        )
    return RedirectResponse(url="/servicos/?ok=1", status_code=303)


@router.get("/importar", response_class=HTMLResponse)
def get_importar(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Serviços",
            "voltar_url": "/servicos/",
            "url_analisar": "/servicos/importar/analisar",
            "url_confirmar": "/servicos/importar/confirmar",
            "max_mb": 2,
            "colunas": ["codigo", "descricao"],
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
    ctx = {"url_ver": "/servicos/", "label_ver": "Ver serviços"}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar(conteudo, conn, usuario_id=usuario_id)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/{servico_id}/editar", response_class=HTMLResponse)
def get_editar(
    servico_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    servico = repo.buscar_servico_por_id(servico_id, conn)
    if not servico:
        raise ErroTela("Serviço não encontrado", 404)
    return _templates.TemplateResponse(
        request,
        "servicos/form.html",
        {"servico": dict(servico), "ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size},
    )


@router.post("/{servico_id}/editar")
async def post_editar(
    servico_id: int,
    request: Request,
    codigo: str = Form(...),
    descricao: str = Form(...),
    valor_unitario: float = Form(0),
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.atualizar(servico_id, codigo, descricao, conn, usuario_id=usuario_id, valor_unitario=valor_unitario)
    except ValueError as e:
        servico = repo.buscar_servico_por_id(servico_id, conn)
        if not servico:
            raise ErroTela("Serviço não encontrado", 404) from None
        servico_erro = {**dict(servico), "codigo": codigo, "descricao": descricao, "valor_unitario": valor_unitario}
        return _templates.TemplateResponse(
            request,
            "servicos/form.html",
            {
                "servico": servico_erro,
                "erro": str(e),
                "valor_limpo": (await request.form()).get("valor_unitario") == "",
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
            },
            status_code=422,
        )
    qs = f"page={ret_page}&page_size={resolver_page_size(ret_page_size)}"
    if ret_q:
        qs += f"&q={quote(ret_q)}"
    return RedirectResponse(url=f"/servicos/?ok=1&{qs}&_anchor=svc-row-{servico_id}", status_code=303)


@router.post("/{servico_id}/ativar")
def ativar(
    servico_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_ativo(servico_id, True, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Serviço não encontrado", 404) from None
    atualizado = repo.buscar_servico_por_id(servico_id, conn)
    return _templates.TemplateResponse(
        request,
        "partials/servicos/linha.html",
        {"s": dict(atualizado)},
    )


@router.post("/{servico_id}/desativar")
def desativar(
    servico_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_ativo(servico_id, False, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Serviço não encontrado", 404) from None
    atualizado = repo.buscar_servico_por_id(servico_id, conn)
    return _templates.TemplateResponse(
        request,
        "partials/servicos/linha.html",
        {"s": dict(atualizado)},
    )


@router.post("/{servico_id}/agenda/adicionar")
def agenda_adicionar(
    servico_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_exibir_agendamento(servico_id, True, conn, usuario_id=usuario_id)
    except ValueError as e:
        atualizado = repo.buscar_servico_por_id(servico_id, conn)
        if not atualizado:
            raise ErroTela("Serviço não encontrado", 404) from None
        response = _templates.TemplateResponse(request, "partials/servicos/linha.html", {"s": dict(atualizado)})
        aplicar_toast(response, erro=str(e))
        return response
    atualizado = repo.buscar_servico_por_id(servico_id, conn)
    return _templates.TemplateResponse(request, "partials/servicos/linha.html", {"s": dict(atualizado)})


@router.post("/{servico_id}/agenda/remover")
def agenda_remover(
    servico_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.definir_exibir_agendamento(servico_id, False, conn, usuario_id=usuario_id)
    except ValueError as e:
        atualizado = repo.buscar_servico_por_id(servico_id, conn)
        if not atualizado:
            raise ErroTela("Serviço não encontrado", 404) from None
        response = _templates.TemplateResponse(request, "partials/servicos/linha.html", {"s": dict(atualizado)})
        aplicar_toast(response, erro=str(e))
        return response
    atualizado = repo.buscar_servico_por_id(servico_id, conn)
    return _templates.TemplateResponse(request, "partials/servicos/linha.html", {"s": dict(atualizado)})
