import re
import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.database import _normalize_str
from app.dependencies import get_current_user, get_db, get_papel_usuario, papel_permitido
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import pessoas_juridicas as repo_pj
from app.routers._importacao import analisar_upload
from app.routers._lista_retorno import qs_reabrir_formulario
from app.routers._lista_retorno import qs_retorno_categorias as _qs_retorno_categorias
from app.services import pops as svc
from app.services import pops_importacao as svc_imp
from app.services import pops_pdf as svc_pdf
from app.utils import aplicar_toast, paginar, query_int_opcional, resolver_page_size

router = APIRouter()
_templates = make_templates()

_SO_ADMIN = [Depends(papel_permitido("administrador"))]
_SO_MODULO = [Depends(papel_permitido("administrador", "colaborador"))]


def _nome_arquivo_seguro(base: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return base or "pop"


def _qs_retorno(
    ret_page: int,
    ret_q: str,
    ret_categoria_id: str,
    ret_orgao_regulador: str,
    ret_page_size: int | None,
) -> str:
    partes = [f"page={ret_page or 1}", f"page_size={resolver_page_size(ret_page_size)}"]
    if ret_q:
        partes.append(f"q={quote(ret_q)}")
    if ret_categoria_id:
        partes.append(f"categoria_id={quote(str(ret_categoria_id))}")
    if ret_orgao_regulador:
        partes.append(f"orgao_regulador={quote(ret_orgao_regulador)}")
    return "&".join(partes)


def _extrair_dados_form_modelo(form) -> dict:
    categoria_raw = form.get("categoria_id") or ""
    try:
        categoria_id = int(categoria_raw)
    except ValueError:
        categoria_id = 0
    return {
        "categoria_id": categoria_id,
        "codigo_pop": (form.get("codigo_pop") or "").strip(),
        "titulo": (form.get("titulo") or "").strip(),
        "orgao_regulador": (form.get("orgao_regulador") or "").strip() or None,
        "conteudo": form.get("conteudo") or "",
        "versao": (form.get("versao") or "").strip(),
        "fonte_cabecalho": form.get("fonte_cabecalho") or "auto",
    }


# ----------------------------------------------------------------------------
# Modelos de POP — lista gerenciável
# ----------------------------------------------------------------------------


def _ctx_lista(
    conn: sqlite3.Connection,
    q: str,
    categoria_id: int | None,
    orgao_regulador: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    filtro_orgao = orgao_regulador or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_modelos(conn, busca=busca, categoria_id=categoria_id, orgao_regulador=filtro_orgao)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    modelos = svc.listar_modelos(
        conn,
        busca=busca,
        categoria_id=categoria_id,
        orgao_regulador=filtro_orgao,
        offset=paginacao["offset"],
        limit=page_size_resolvido,
    )
    categoria_nome_atual = ""
    if categoria_id:
        cat = svc.buscar_categoria(categoria_id, conn)
        if cat:
            categoria_nome_atual = cat["nome"]
    return {
        "modelos": [dict(m) for m in modelos],
        "paginacao": paginacao,
        "q": q,
        "categoria_id": categoria_id,
        "orgao_regulador": orgao_regulador,
        "categoria_nome_atual": categoria_nome_atual,
    }


@router.get("/", response_class=HTMLResponse, dependencies=_SO_MODULO)
def index(
    request: Request,
    q: str = "",
    categoria_id: str = "",
    orgao_regulador: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    cat_id = query_int_opcional(categoria_id)
    return _templates.TemplateResponse(
        request, "pops/index.html", _ctx_lista(conn, q, cat_id, orgao_regulador, page, page_size)
    )


@router.get("/buscar", response_class=HTMLResponse, dependencies=_SO_MODULO)
def buscar(
    request: Request,
    q: str = "",
    categoria_id: str = "",
    orgao_regulador: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    cat_id = query_int_opcional(categoria_id)
    return _templates.TemplateResponse(
        request,
        "partials/pops/lista.html",
        _ctx_lista(conn, q, cat_id, orgao_regulador, page, page_size, primeiro_registro),
    )


@router.get("/categorias/buscar-filtro", response_class=HTMLResponse, dependencies=_SO_MODULO)
def buscar_categorias_filtro(
    request: Request,
    q: str = Query(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    categorias = svc.listar_categorias_ativas(conn, busca=q) if len(q.strip()) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/pops/categorias/buscar_filtro_resultados.html",
        {"categorias": [dict(c) for c in categorias]},
    )


@router.get("/orgaos/buscar-filtro", response_class=HTMLResponse, dependencies=_SO_MODULO)
def buscar_orgaos_filtro(
    request: Request,
    q: str = Query(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    termo = _normalize_str(q.strip())
    todos = svc.listar_orgaos_para_form(conn)
    orgaos = [o for o in todos if termo in _normalize_str(o)] if termo else todos
    return _templates.TemplateResponse(
        request,
        "partials/pops/orgaos/buscar_filtro_resultados.html",
        {"orgaos": orgaos},
    )


@router.get("/novo", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def get_novo(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_categoria_id: str = "",
    ret_orgao_regulador: str = "",
    ret_page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    categorias = svc.listar_categorias_ativas(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    cancel_url = (
        f"/pops/?{_qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)}"
        if ret_page
        else "/pops/"
    )
    return _templates.TemplateResponse(
        request,
        "pops/form.html",
        {
            "modelo": None,
            "categorias": [dict(c) for c in categorias],
            "orgaos": svc.listar_orgaos_para_form(conn),
            "tem_pj": tem_pj,
            "action_url": "/pops/",
            "cancel_url": cancel_url,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_categoria_id": ret_categoria_id,
            "ret_orgao_regulador": ret_orgao_regulador,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/", dependencies=_SO_ADMIN)
async def post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = _extrair_dados_form_modelo(form)
    ret_page = query_int_opcional(form.get("ret_page") or "") or 0
    ret_q = form.get("ret_q") or ""
    ret_categoria_id = form.get("ret_categoria_id") or ""
    ret_orgao_regulador = form.get("ret_orgao_regulador") or ""
    ret_page_size = query_int_opcional(form.get("ret_page_size") or "")
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    if not tem_pj:
        dados["fonte_cabecalho"] = "auto"
    try:
        modelo_id = svc.criar_modelo(dados, conn, usuario_id=usuario_id)
    except ValueError as e:
        categorias = svc.listar_categorias_ativas(conn)
        cancel_url = (
            f"/pops/?{_qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)}"
            if ret_page
            else "/pops/"
        )
        return _templates.TemplateResponse(
            request,
            "pops/form.html",
            {
                "modelo": dados,
                "categorias": [dict(c) for c in categorias],
                "orgaos": svc.listar_orgaos_para_form(conn),
                "tem_pj": tem_pj,
                "action_url": "/pops/",
                "cancel_url": cancel_url,
                "erro": str(e),
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_categoria_id": ret_categoria_id,
                "ret_orgao_regulador": ret_orgao_regulador,
                "ret_page_size": ret_page_size,
            },
            status_code=status_da_recusa(e),
        )
    if (form.get("acao") or "salvar_sair") == "salvar":
        qs = qs_reabrir_formulario(
            ret_page, ret_page_size, q=ret_q, categoria_id=ret_categoria_id, orgao_regulador=ret_orgao_regulador
        )
        return RedirectResponse(url=f"/pops/{modelo_id}/editar?ok=1{qs}", status_code=303)
    if ret_page:
        qs = _qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)
        return RedirectResponse(url=f"/pops/?ok=1&{qs}&_anchor=pop-row-{modelo_id}", status_code=303)
    return RedirectResponse(url=f"/pops/?ok=1&_anchor=pop-row-{modelo_id}", status_code=303)


@router.post("/caderno", dependencies=_SO_MODULO)
async def post_caderno(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    ids: list[int] = []
    for valor in form.getlist("ids"):
        try:
            ids.append(int(valor))
        except (TypeError, ValueError):
            continue
    modelos = [dict(m) for m in svc.buscar_modelos_para_caderno(ids, conn)]
    if not modelos:
        raise ErroTela("Nenhum POP válido selecionado para o caderno.", 404)
    pdf_bytes = await run_in_threadpool(svc_pdf.gerar_pdf_caderno, modelos, usuario_id, conn, papel)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="caderno-de-pops.pdf"', "Cache-Control": "private, no-store"},
    )


@router.get("/importar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def get_importar_modelos(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Modelos de POP",
            "voltar_url": "/pops/",
            "url_analisar": "/pops/importar/analisar",
            "url_confirmar": "/pops/importar/confirmar",
            "max_mb": 2,
            "colunas": [
                "categoria",
                "codigo_pop",
                "titulo",
                "orgao_regulador",
                "versao",
                "fonte_cabecalho",
                "conteudo",
            ],
        },
    )


@router.post("/importar/analisar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
async def post_importar_modelos_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(arquivo, conn, svc_imp.validar_arquivo_modelos, svc_imp.analisar_para_preview_modelos)
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post("/importar/confirmar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
async def post_importar_modelos_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/pops/", "label_ver": "Ver POPs"}
    erro = svc_imp.validar_arquivo_modelos(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar_modelos(conteudo, usuario_id, conn)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/{modelo_id}/editar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def get_editar(
    modelo_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_categoria_id: str = "",
    ret_orgao_regulador: str = "",
    ret_page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo = svc.buscar_modelo(modelo_id, conn)
    if not modelo:
        raise ErroTela("POP não encontrado", 404)
    categorias = svc.listar_categorias_ativas(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    if ret_page:
        qs = _qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)
        cancel_url = f"/pops/?{qs}&_anchor=pop-row-{modelo_id}"
    else:
        cancel_url = f"/pops/?_anchor=pop-row-{modelo_id}"
    return _templates.TemplateResponse(
        request,
        "pops/form.html",
        {
            "modelo": dict(modelo),
            "categorias": [dict(c) for c in categorias],
            "orgaos": svc.listar_orgaos_para_form(conn, manter=modelo["orgao_regulador"]),
            "tem_pj": tem_pj,
            "action_url": f"/pops/{modelo_id}",
            "cancel_url": cancel_url,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_categoria_id": ret_categoria_id,
            "ret_orgao_regulador": ret_orgao_regulador,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/{modelo_id}", dependencies=_SO_ADMIN)
async def post_editar(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo_atual = svc.buscar_modelo(modelo_id, conn)
    if not modelo_atual:
        raise ErroTela("POP não encontrado", 404)
    form = await request.form()
    dados = _extrair_dados_form_modelo(form)
    ret_page = query_int_opcional(form.get("ret_page") or "") or 0
    ret_q = form.get("ret_q") or ""
    ret_categoria_id = form.get("ret_categoria_id") or ""
    ret_orgao_regulador = form.get("ret_orgao_regulador") or ""
    ret_page_size = query_int_opcional(form.get("ret_page_size") or "")
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    if not tem_pj:
        dados["fonte_cabecalho"] = "auto"
    try:
        svc.atualizar_modelo(modelo_id, dados, conn, usuario_id=usuario_id)
    except ValueError as e:
        categorias = svc.listar_categorias_ativas(conn)
        if ret_page:
            qs = _qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)
            cancel_url = f"/pops/?{qs}&_anchor=pop-row-{modelo_id}"
        else:
            cancel_url = f"/pops/?_anchor=pop-row-{modelo_id}"
        return _templates.TemplateResponse(
            request,
            "pops/form.html",
            {
                "modelo": {**dict(modelo_atual), **dados},
                "categorias": [dict(c) for c in categorias],
                "orgaos": svc.listar_orgaos_para_form(conn),
                "tem_pj": tem_pj,
                "action_url": f"/pops/{modelo_id}",
                "cancel_url": cancel_url,
                "erro": str(e),
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_categoria_id": ret_categoria_id,
                "ret_orgao_regulador": ret_orgao_regulador,
                "ret_page_size": ret_page_size,
            },
            status_code=status_da_recusa(e),
        )
    if (form.get("acao") or "salvar_sair") == "salvar":
        qs = qs_reabrir_formulario(
            ret_page, ret_page_size, q=ret_q, categoria_id=ret_categoria_id, orgao_regulador=ret_orgao_regulador
        )
        return RedirectResponse(url=f"/pops/{modelo_id}/editar?ok=1{qs}", status_code=303)
    if ret_page:
        qs = _qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)
        return RedirectResponse(url=f"/pops/?ok=1&{qs}&_anchor=pop-row-{modelo_id}", status_code=303)
    return RedirectResponse(url=f"/pops/?ok=1&_anchor=pop-row-{modelo_id}", status_code=303)


@router.post("/{modelo_id}/inativar", dependencies=_SO_ADMIN)
def post_inativar(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.inativar_modelo(modelo_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    modelo = svc.buscar_modelo(modelo_id, conn)
    if not modelo:
        raise ErroTela("Modelo de POP não encontrado.", 404)
    resposta = _templates.TemplateResponse(request, "partials/pops/linha.html", {"obj": dict(modelo)})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/{modelo_id}/reativar", dependencies=_SO_ADMIN)
def post_reativar(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.reativar_modelo(modelo_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    modelo = svc.buscar_modelo(modelo_id, conn)
    if not modelo:
        raise ErroTela("Modelo de POP não encontrado.", 404)
    resposta = _templates.TemplateResponse(request, "partials/pops/linha.html", {"obj": dict(modelo)})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


# ----------------------------------------------------------------------------
# Pré-impressão e geração de PDF (administrador e colaborador — bloqueado para
# profissional; a decisão D4 do RBAC dos POPs foi revogada)
# ----------------------------------------------------------------------------


@router.get("/{modelo_id}/imprimir", response_class=HTMLResponse, dependencies=_SO_MODULO)
def get_imprimir(
    modelo_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_categoria_id: str = "",
    ret_orgao_regulador: str = "",
    ret_page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo = svc.buscar_modelo(modelo_id, conn)
    if not modelo or not modelo["ativo"]:
        raise ErroTela("POP não encontrado", 404)
    modelo = dict(modelo)
    conteudo_interpolado = svc_pdf.interpolar_conteudo(modelo, usuario_id, conn, papel)
    if ret_page:
        qs = _qs_retorno(ret_page, ret_q, ret_categoria_id, ret_orgao_regulador, ret_page_size)
        cancel_url = f"/pops/?{qs}&_anchor=pop-row-{modelo_id}"
    else:
        cancel_url = f"/pops/?_anchor=pop-row-{modelo_id}"
    return _templates.TemplateResponse(
        request,
        "pops/imprimir.html",
        {"modelo": modelo, "conteudo_interpolado": conteudo_interpolado, "cancel_url": cancel_url},
    )


@router.post("/{modelo_id}/pdf", dependencies=_SO_MODULO)
async def post_pdf(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo = svc.buscar_modelo(modelo_id, conn)
    if not modelo or not modelo["ativo"]:
        raise ErroTela("POP não encontrado", 404)
    modelo = dict(modelo)
    form = await request.form()
    conteudo_ajustado = form.get("conteudo")
    pdf_bytes = await run_in_threadpool(
        svc_pdf.gerar_pdf_individual, modelo, usuario_id, conn, conteudo_ajustado, papel
    )
    nome_arquivo = _nome_arquivo_seguro(f"{modelo['codigo_pop']}-v{modelo['versao']}") + ".pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nome_arquivo}"', "Cache-Control": "private, no-store"},
    )


# ----------------------------------------------------------------------------
# Categorias de POP — lista gerenciável (gestão)
# ----------------------------------------------------------------------------


def _ctx_lista_categorias(
    conn: sqlite3.Connection,
    q: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_categorias(conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    categorias = svc.listar_categorias(conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido)
    return {"categorias": [dict(c) for c in categorias], "paginacao": paginacao, "q": q}


@router.get("/categorias/", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def categorias_index(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "pops/categorias/index.html", _ctx_lista_categorias(conn, q, page, page_size)
    )


@router.get("/categorias/buscar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def categorias_buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request,
        "partials/pops/categorias/lista.html",
        _ctx_lista_categorias(conn, q, page, page_size, primeiro_registro),
    )


def _cancel_url_categorias(categoria_id: int | None, ret_page: int, ret_q: str, ret_page_size: int | None) -> str:
    anchor = f"_anchor=pop-categoria-row-{categoria_id}" if categoria_id else ""
    if not ret_page:
        return f"/pops/categorias/?{anchor}" if anchor else "/pops/categorias/"
    qs = _qs_retorno_categorias(ret_page, ret_q, ret_page_size)
    return f"/pops/categorias/?{qs}&{anchor}" if anchor else f"/pops/categorias/?{qs}"


@router.get("/categorias/novo", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def categorias_get_novo(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
):
    return _templates.TemplateResponse(
        request,
        "pops/categorias/form.html",
        {
            "categoria": None,
            "action_url": "/pops/categorias/",
            "cancel_url": _cancel_url_categorias(None, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/categorias/", dependencies=_SO_ADMIN)
async def categorias_post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    nome = form.get("nome", "")
    descricao = form.get("descricao") or None
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    try:
        categoria_id = svc.criar_categoria(nome, descricao, conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "pops/categorias/form.html",
            {
                "categoria": None,
                "dados": {"nome": nome, "descricao": descricao or ""},
                "action_url": "/pops/categorias/",
                "cancel_url": _cancel_url_categorias(None, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "erro": str(e),
            },
            status_code=status_da_recusa(e),
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(url=f"/pops/categorias/?ok=1{qs}&_anchor=pop-categoria-row-{categoria_id}", status_code=303)


@router.get("/categorias/importar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def get_importar_categorias(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Categorias de POP",
            "voltar_url": "/pops/categorias/",
            "url_analisar": "/pops/categorias/importar/analisar",
            "url_confirmar": "/pops/categorias/importar/confirmar",
            "max_mb": 2,
            "colunas": ["nome", "descricao"],
        },
    )


@router.post("/categorias/importar/analisar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
async def post_importar_categorias_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(
        arquivo, conn, svc_imp.validar_arquivo_categorias, svc_imp.analisar_para_preview_categorias
    )
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post("/categorias/importar/confirmar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
async def post_importar_categorias_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/pops/categorias/", "label_ver": "Ver categorias"}
    erro = svc_imp.validar_arquivo_categorias(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar_categorias(conteudo, usuario_id, conn)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/categorias/{categoria_id}/editar", response_class=HTMLResponse, dependencies=_SO_ADMIN)
def categorias_get_editar(
    categoria_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
):
    categoria = svc.buscar_categoria(categoria_id, conn)
    if not categoria:
        raise ErroTela("Categoria não encontrada", 404)
    return _templates.TemplateResponse(
        request,
        "pops/categorias/form.html",
        {
            "categoria": dict(categoria),
            "action_url": f"/pops/categorias/{categoria_id}",
            "cancel_url": _cancel_url_categorias(categoria_id, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/categorias/{categoria_id}", dependencies=_SO_ADMIN)
async def categorias_post_editar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    categoria_atual = svc.buscar_categoria(categoria_id, conn)
    if not categoria_atual:
        raise ErroTela("Categoria não encontrada", 404)
    form = await request.form()
    nome = form.get("nome", "")
    descricao = form.get("descricao") or None
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    try:
        svc.atualizar_categoria(categoria_id, nome, descricao, conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "pops/categorias/form.html",
            {
                "categoria": {**dict(categoria_atual), "nome": nome, "descricao": descricao},
                "action_url": f"/pops/categorias/{categoria_id}",
                "cancel_url": _cancel_url_categorias(categoria_id, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "erro": str(e),
            },
            status_code=status_da_recusa(e),
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(url=f"/pops/categorias/?ok=1{qs}&_anchor=pop-categoria-row-{categoria_id}", status_code=303)


@router.post("/categorias/{categoria_id}/inativar", dependencies=_SO_ADMIN)
def categorias_post_inativar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.inativar_categoria(categoria_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    categoria = svc.buscar_categoria(categoria_id, conn)
    if not categoria:
        raise ErroTela("Categoria não encontrada.", 404)
    resposta = _templates.TemplateResponse(request, "partials/pops/categorias/linha.html", {"obj": dict(categoria)})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/categorias/{categoria_id}/reativar", dependencies=_SO_ADMIN)
def categorias_post_reativar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.reativar_categoria(categoria_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    categoria = svc.buscar_categoria(categoria_id, conn)
    if not categoria:
        raise ErroTela("Categoria não encontrada.", 404)
    resposta = _templates.TemplateResponse(request, "partials/pops/categorias/linha.html", {"obj": dict(categoria)})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta
