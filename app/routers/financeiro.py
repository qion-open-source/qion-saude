import math
import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app import recursos
from app.dependencies import exigir_cobranca_whatsapp, get_current_user, get_db, get_papel_usuario, papel_permitido
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import financeiro as repo
from app.routers._importacao import analisar_upload
from app.routers._lista_retorno import qs_retorno_categorias as _qs_retorno_categorias
from app.services import financeiro as svc
from app.services import financeiro_importacao as svc_imp
from app.services import pagamentos_cobranca as svc_cobranca
from app.services.pagamentos.exceptions import PagamentoGatewayError
from app.utils import aplicar_toast, paginar, resolver_page_size, sanitizar_periodo

router = APIRouter()
_templates = make_templates()

_SO_GESTAO = [Depends(papel_permitido("administrador", "colaborador"))]
_SO_COBRANCA = [Depends(exigir_cobranca_whatsapp), *_SO_GESTAO]
_SO_ADMIN = [Depends(papel_permitido("administrador"))]


def _to_int(v) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None


def _to_float(v) -> float | None:
    try:
        valor = float(v) if v not in (None, "") else None
    except ValueError:
        return None
    # Item 25.12: "inf" e "nan" são float para o Python; no formulário, contam como valor não informado.
    return valor if valor is not None and math.isfinite(valor) else None


def _categoria_nome_inicial(categoria_id, conn: sqlite3.Connection) -> str:
    if not categoria_id:
        return ""
    try:
        cid = int(categoria_id)
    except (TypeError, ValueError):
        return ""
    cat = repo.buscar_categoria_por_id(cid, conn)
    return cat["nome"] if cat else ""


# ----------------------------------------------------------------------------
# Painel
# ----------------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def painel(
    request: Request,
    periodo: str = "mes",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = svc.obter_painel(periodo, conn)
    return _templates.TemplateResponse(request, "financeiro/painel.html", {**dados, "periodo": periodo})


@router.post("/transacoes/recebimento-particular", dependencies=_SO_GESTAO)
async def transacoes_recebimento_particular(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    agendamento_id = _to_int(form.get("agendamento_id"))
    if not agendamento_id:
        raise ErroTela("Agendamento inválido.", 422)
    valor = _to_float(form.get("valor"))
    data_vencimento = form.get("data_vencimento") or ""
    forma_pagamento = form.get("forma_pagamento") or ""
    parcelas = _to_int(form.get("parcelas")) or 1
    pessoa_id = _to_int(form.get("pessoa_id"))
    # Item 1.106: agendamento que não existe dá 404, não erro de formulário.
    if not repo.buscar_agendamento_basico(agendamento_id, conn):
        raise ErroTela("Agendamento não encontrado.", 404)
    try:
        svc.registrar_recebimento_particular(
            agendamento_id, valor, data_vencimento, forma_pagamento, parcelas, pessoa_id, conn, usuario_id
        )
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"ok": True}, headers={"HX-Redirect": f"/atendimento/{agendamento_id}?ok=1"})


# ----------------------------------------------------------------------------
# Operadoras (lista gerenciável)
# ----------------------------------------------------------------------------


def _cancel_url_operadoras(operadora_id: int | None, ret_page: int, ret_q: str, ret_page_size: int | None) -> str:
    anchor = f"_anchor=operadora-row-{operadora_id}" if operadora_id else ""
    if not ret_page:
        return f"/financeiro/operadoras/?{anchor}" if anchor else "/financeiro/operadoras/"
    qs = _qs_retorno_categorias(ret_page, ret_q, ret_page_size)
    return f"/financeiro/operadoras/?{qs}&{anchor}" if anchor else f"/financeiro/operadoras/?{qs}"


def _ctx_lista_operadoras(
    conn: sqlite3.Connection,
    q: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_operadoras(conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    operadoras = repo.listar_operadoras(conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido)
    return {"operadoras": [dict(o) for o in operadoras], "paginacao": paginacao, "q": q}


@router.get("/operadoras/", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def operadoras_index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "financeiro/operadoras/index.html", _ctx_lista_operadoras(conn, q, page, page_size)
    )


@router.get("/operadoras/buscar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def operadoras_buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request,
        "partials/financeiro/operadoras/lista.html",
        _ctx_lista_operadoras(conn, q, page, page_size, primeiro_registro),
    )


@router.get("/operadoras/buscar-filtro", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def buscar_operadoras_filtro(
    request: Request,
    q: str = Query(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    operadoras = repo.listar_operadoras(conn, busca=q, apenas_ativos=True) if len(q.strip()) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/financeiro/operadoras/buscar_filtro_resultados.html",
        {"operadoras": [dict(o) for o in operadoras]},
    )


@router.get("/operadoras/nova", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def operadoras_get_nova(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "financeiro/operadoras/form.html",
        {
            "operadora": None,
            "action_url": "/financeiro/operadoras/nova",
            "cancel_url": _cancel_url_operadoras(None, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/operadoras/nova", dependencies=_SO_GESTAO)
async def operadoras_post_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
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
        operadora_id = svc.criar_operadora(form.get("nome", ""), conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "financeiro/operadoras/form.html",
            {
                "operadora": None,
                "action_url": "/financeiro/operadoras/nova",
                "cancel_url": _cancel_url_operadoras(None, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(
        url=f"/financeiro/operadoras/?ok=1{qs}&_anchor=operadora-row-{operadora_id}", status_code=303
    )


@router.get("/operadoras/{operadora_id}/editar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def operadoras_get_editar(
    operadora_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    operadora = repo.buscar_operadora_por_id(operadora_id, conn)
    if not operadora:
        raise ErroTela("Operadora não encontrada", 404)
    return _templates.TemplateResponse(
        request,
        "financeiro/operadoras/form.html",
        {
            "operadora": dict(operadora),
            "action_url": f"/financeiro/operadoras/{operadora_id}/editar",
            "cancel_url": _cancel_url_operadoras(operadora_id, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/operadoras/{operadora_id}/editar", dependencies=_SO_GESTAO)
async def operadoras_post_editar(
    operadora_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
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
        svc.atualizar_operadora(operadora_id, form.get("nome", ""), conn, usuario_id=usuario_id)
    except ValueError as e:
        operadora = repo.buscar_operadora_por_id(operadora_id, conn)
        if not operadora:
            raise ErroTela("Operadora não encontrada", 404) from None
        return _templates.TemplateResponse(
            request,
            "financeiro/operadoras/form.html",
            {
                "operadora": dict(operadora),
                "action_url": f"/financeiro/operadoras/{operadora_id}/editar",
                "cancel_url": _cancel_url_operadoras(operadora_id, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(
        url=f"/financeiro/operadoras/?ok=1{qs}&_anchor=operadora-row-{operadora_id}", status_code=303
    )


@router.post("/operadoras/{operadora_id}/ativar", dependencies=_SO_GESTAO)
def operadoras_ativar(
    operadora_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.definir_ativo_operadora(operadora_id, True, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    atualizado = repo.buscar_operadora_por_id(operadora_id, conn)
    if not atualizado:
        raise ErroTela("Operadora não encontrada.", 404)
    resposta = _templates.TemplateResponse(
        request, "partials/financeiro/operadoras/linha.html", {"o": dict(atualizado)}
    )
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/operadoras/{operadora_id}/desativar", dependencies=_SO_GESTAO)
def operadoras_desativar(
    operadora_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.definir_ativo_operadora(operadora_id, False, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    atualizado = repo.buscar_operadora_por_id(operadora_id, conn)
    if not atualizado:
        raise ErroTela("Operadora não encontrada.", 404)
    resposta = _templates.TemplateResponse(
        request, "partials/financeiro/operadoras/linha.html", {"o": dict(atualizado)}
    )
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


# ----------------------------------------------------------------------------
# Categorias financeiras (lista gerenciável, sistema=1 protegida)
# ----------------------------------------------------------------------------


def _cancel_url_categorias(categoria_id: int | None, ret_page: int, ret_q: str, ret_page_size: int | None) -> str:
    anchor = f"_anchor=categoria-row-{categoria_id}" if categoria_id else ""
    if not ret_page:
        return f"/financeiro/categorias/?{anchor}" if anchor else "/financeiro/categorias/"
    qs = _qs_retorno_categorias(ret_page, ret_q, ret_page_size)
    return f"/financeiro/categorias/?{qs}&{anchor}" if anchor else f"/financeiro/categorias/?{qs}"


def _ctx_lista_categorias(
    conn: sqlite3.Connection,
    q: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_categorias(conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    categorias = repo.listar_categorias(conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido)
    return {"categorias": [dict(c) for c in categorias], "paginacao": paginacao, "q": q}


@router.get("/categorias/", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def categorias_index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "financeiro/categorias/index.html", _ctx_lista_categorias(conn, q, page, page_size)
    )


@router.get("/categorias/buscar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def categorias_buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request,
        "partials/financeiro/categorias/lista.html",
        _ctx_lista_categorias(conn, q, page, page_size, primeiro_registro),
    )


@router.get("/categorias/buscar-filtro", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def buscar_categorias_filtro(
    request: Request,
    q: str = Query(default=""),
    tipo: str = Query(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    categorias = (
        repo.listar_categorias(conn, busca=q, tipo=(tipo or None), apenas_ativos=True) if len(q.strip()) >= 2 else []
    )
    return _templates.TemplateResponse(
        request,
        "partials/financeiro/categorias/buscar_filtro_resultados.html",
        {"categorias": [dict(c) for c in categorias]},
    )


@router.get("/categorias/nova", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def categorias_get_nova(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "financeiro/categorias/form.html",
        {
            "categoria": None,
            "action_url": "/financeiro/categorias/nova",
            "cancel_url": _cancel_url_categorias(None, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/categorias/nova", dependencies=_SO_GESTAO)
async def categorias_post_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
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
        categoria_id = svc.criar_categoria(form.get("nome", ""), form.get("tipo", ""), conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "financeiro/categorias/form.html",
            {
                "categoria": None,
                "action_url": "/financeiro/categorias/nova",
                "cancel_url": _cancel_url_categorias(None, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(
        url=f"/financeiro/categorias/?ok=1{qs}&_anchor=categoria-row-{categoria_id}", status_code=303
    )


@router.get("/categorias/importar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def get_importar_categorias(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Categorias Financeiras",
            "voltar_url": "/financeiro/categorias/",
            "url_analisar": "/financeiro/categorias/importar/analisar",
            "url_confirmar": "/financeiro/categorias/importar/confirmar",
            "max_mb": 2,
            "colunas": ["nome", "tipo"],
        },
    )


@router.post("/categorias/importar/analisar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
async def post_importar_categorias_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(arquivo, conn, svc_imp.validar_arquivo, svc_imp.analisar_para_preview)
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post("/categorias/importar/confirmar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
async def post_importar_categorias_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/financeiro/categorias/", "label_ver": "Ver categorias"}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar(conteudo, usuario_id, conn)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/categorias/{categoria_id}/editar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def categorias_get_editar(
    categoria_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    categoria = repo.buscar_categoria_por_id(categoria_id, conn)
    if not categoria:
        raise ErroTela("Categoria não encontrada", 404)
    if categoria["sistema"]:
        return RedirectResponse(url=f"/financeiro/categorias/?_anchor=categoria-row-{categoria_id}", status_code=303)
    return _templates.TemplateResponse(
        request,
        "financeiro/categorias/form.html",
        {
            "categoria": dict(categoria),
            "action_url": f"/financeiro/categorias/{categoria_id}/editar",
            "cancel_url": _cancel_url_categorias(categoria_id, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/categorias/{categoria_id}/editar", dependencies=_SO_GESTAO)
async def categorias_post_editar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    # Item 1.106: as recusas da abertura (que redireciona), sem reabrir o formulário como erro.
    categoria = repo.buscar_categoria_por_id(categoria_id, conn)
    if not categoria:
        raise ErroTela("Categoria não encontrada", 404)
    if categoria["sistema"]:
        raise ErroTela("Categorias do sistema não podem ser editadas.", 409)
    try:
        svc.atualizar_categoria(categoria_id, form.get("nome", ""), form.get("tipo", ""), conn, usuario_id=usuario_id)
    except ValueError as e:
        categoria = repo.buscar_categoria_por_id(categoria_id, conn)
        if not categoria:
            raise ErroTela("Categoria não encontrada", 404) from None
        return _templates.TemplateResponse(
            request,
            "financeiro/categorias/form.html",
            {
                "categoria": dict(categoria),
                "action_url": f"/financeiro/categorias/{categoria_id}/editar",
                "cancel_url": _cancel_url_categorias(categoria_id, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"&{_qs_retorno_categorias(_ret_page, _ret_q, _ret_page_size)}"
    else:
        qs = ""
    return RedirectResponse(
        url=f"/financeiro/categorias/?ok=1{qs}&_anchor=categoria-row-{categoria_id}", status_code=303
    )


@router.post("/categorias/{categoria_id}/ativar", dependencies=_SO_GESTAO)
def categorias_ativar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.definir_ativo_categoria(categoria_id, True, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    atualizado = repo.buscar_categoria_por_id(categoria_id, conn)
    if not atualizado:
        raise ErroTela("Categoria não encontrada.", 404)
    resposta = _templates.TemplateResponse(
        request, "partials/financeiro/categorias/linha.html", {"c": dict(atualizado)}
    )
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/categorias/{categoria_id}/desativar", dependencies=_SO_GESTAO)
def categorias_desativar(
    categoria_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.definir_ativo_categoria(categoria_id, False, conn, usuario_id=usuario_id)
    except ValueError as e:
        erro = str(e)
    atualizado = repo.buscar_categoria_por_id(categoria_id, conn)
    if not atualizado:
        raise ErroTela("Categoria não encontrada.", 404)
    resposta = _templates.TemplateResponse(
        request, "partials/financeiro/categorias/linha.html", {"c": dict(atualizado)}
    )
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


# ----------------------------------------------------------------------------
# Transações (lançamentos manuais, baixa, estorno, cancelamento)
# ----------------------------------------------------------------------------


def _filtros_query(tipo, status, categoria_id, data_inicio, data_fim, q) -> dict:
    return {
        "tipo": tipo or None,
        "status": status or None,
        "categoria_id": _to_int(categoria_id),
        "data_inicio": data_inicio or None,
        "data_fim": data_fim or None,
        "busca": q or None,
    }


def _ctx_lista_transacoes(
    conn: sqlite3.Connection,
    filtros: dict,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_transacoes(conn, **filtros)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    transacoes = repo.listar_transacoes(conn, **filtros, offset=paginacao["offset"], limit=page_size_resolvido)
    return {"transacoes": [dict(t) for t in transacoes], "paginacao": paginacao}


def _extrair_dados_transacao_form(form, tipo: str) -> dict:
    return {
        "tipo": tipo,
        "categoria_id": _to_int(form.get("categoria_id")),
        "pessoa_id": _to_int(form.get("pessoa_id")),
        "descricao": (form.get("descricao") or "").strip(),
        "valor": _to_float(form.get("valor")),
        "data_vencimento": form.get("data_vencimento") or "",
        "forma_pagamento": form.get("forma_pagamento") or None,
    }


def _qs_retorno_transacoes(
    ret_page: int,
    ret_q: str,
    ret_tipo: str,
    ret_status: str,
    ret_categoria_id: str,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
    prefixo: str = "ret_",
) -> str:
    partes = [f"{prefixo}page={ret_page or 1}", f"{prefixo}page_size={resolver_page_size(ret_page_size)}"]
    if ret_q:
        partes.append(f"{prefixo}q={quote(ret_q)}")
    if ret_tipo:
        partes.append(f"{prefixo}tipo={quote(ret_tipo)}")
    if ret_status:
        partes.append(f"{prefixo}status={quote(ret_status)}")
    if ret_categoria_id:
        partes.append(f"{prefixo}categoria_id={quote(ret_categoria_id)}")
    if ret_data_inicio:
        partes.append(f"{prefixo}data_inicio={quote(ret_data_inicio)}")
    if ret_data_fim:
        partes.append(f"{prefixo}data_fim={quote(ret_data_fim)}")
    return "&".join(partes)


def _cancel_url_transacoes_lista(
    transacao_id: int | None,
    ret_page: int,
    ret_q: str,
    ret_tipo: str,
    ret_status: str,
    ret_categoria_id: str,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    anchor = f"_anchor=transacao-row-{transacao_id}" if transacao_id else ""
    if not ret_page:
        return f"/financeiro/transacoes/?{anchor}" if anchor else "/financeiro/transacoes/"
    qs = _qs_retorno_transacoes(
        ret_page,
        ret_q,
        ret_tipo,
        ret_status,
        ret_categoria_id,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
        prefixo="",
    )
    return f"/financeiro/transacoes/?{qs}&{anchor}" if anchor else f"/financeiro/transacoes/?{qs}"


def _cancel_url_transacoes_detalhe(
    transacao_id: int,
    ret_page: int,
    ret_q: str,
    ret_tipo: str,
    ret_status: str,
    ret_categoria_id: str,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    if not ret_page:
        return f"/financeiro/transacoes/{transacao_id}"
    qs = _qs_retorno_transacoes(
        ret_page, ret_q, ret_tipo, ret_status, ret_categoria_id, ret_data_inicio, ret_data_fim, ret_page_size
    )
    return f"/financeiro/transacoes/{transacao_id}?{qs}"


def _editar_url_transacoes(
    transacao_id: int,
    ret_page: int,
    ret_q: str,
    ret_tipo: str,
    ret_status: str,
    ret_categoria_id: str,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    if not ret_page:
        return f"/financeiro/transacoes/{transacao_id}/editar"
    qs = _qs_retorno_transacoes(
        ret_page, ret_q, ret_tipo, ret_status, ret_categoria_id, ret_data_inicio, ret_data_fim, ret_page_size
    )
    return f"/financeiro/transacoes/{transacao_id}/editar?{qs}"


# Item 1.115: a abertura do detalhe e as voltas com erro montam a tela pelo mesmo contexto.
def _contexto_detalhe_transacao(
    transacao: sqlite3.Row,
    papel: str,
    conn: sqlite3.Connection,
    ret_page: int = 0,
    ret_q: str = "",
    ret_tipo: str = "",
    ret_status: str = "",
    ret_categoria_id: str = "",
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
) -> dict:
    transacao_id = transacao["id"]
    comissoes = repo.buscar_comissoes_derivadas(transacao_id, conn) if transacao["tipo"] == "receita" else []
    ret = (ret_page, ret_q, ret_tipo, ret_status, ret_categoria_id, ret_data_inicio, ret_data_fim, ret_page_size)
    cobranca = None
    if recursos.cobranca_whatsapp_habilitada() and transacao["tipo"] == "receita" and transacao["status"] == "pendente":
        cobranca = svc_cobranca.resumo_para_a_tela(dict(transacao), conn)
    return {
        "transacao": dict(transacao),
        "comissoes": [dict(c) for c in comissoes],
        "cobranca": cobranca,
        "cobranca_em_aberto": transacao["status"] == "pendente" and svc.tem_cobranca_em_aberto(transacao),
        "papel": papel,
        "voltar_url": _cancel_url_transacoes_lista(transacao_id, *ret),
        "editar_url": _editar_url_transacoes(transacao_id, *ret),
    }


def _detalhe_transacao_com_erro(
    request: Request, transacao_id: int, papel: str, erro: str, conn: sqlite3.Connection, dados: dict | None = None
) -> HTMLResponse:
    transacao = repo.buscar_transacao_por_id(transacao_id, conn)
    if not transacao:
        raise ErroTela("Lançamento não encontrado", 404)
    contexto = _contexto_detalhe_transacao(transacao, papel, conn)
    contexto["erro"] = erro
    if dados is not None:
        contexto["dados"] = dados
    return _templates.TemplateResponse(request, "financeiro/transacoes/detalhe.html", contexto, status_code=409)


@router.get("/transacoes/", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def transacoes_index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    tipo: str = "",
    status: str = "",
    categoria_id: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    filtros = _filtros_query(tipo, status, categoria_id, data_inicio, data_fim, q)
    ctx = _ctx_lista_transacoes(conn, filtros, page, page_size)
    categoria_nome_atual = _categoria_nome_inicial(categoria_id, conn)
    resposta = _templates.TemplateResponse(
        request,
        "financeiro/transacoes/index.html",
        {
            **ctx,
            "q": q,
            "tipo": tipo,
            "status": status,
            "categoria_id": categoria_id,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "categoria_nome_atual": categoria_nome_atual,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/transacoes/buscar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def transacoes_buscar(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    q: str = "",
    tipo: str = "",
    status: str = "",
    categoria_id: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    filtros = _filtros_query(tipo, status, categoria_id, data_inicio, data_fim, q)
    ctx = _ctx_lista_transacoes(conn, filtros, page, page_size, primeiro_registro)
    resposta = _templates.TemplateResponse(
        request,
        "partials/financeiro/transacoes/lista.html",
        {
            **ctx,
            "q": q,
            "tipo": tipo,
            "status": status,
            "categoria_id": categoria_id,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/transacoes/nova", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def transacoes_get_nova(
    request: Request,
    tipo: str = "receita",
    ret_page: int = 0,
    ret_q: str = "",
    ret_tipo: str = "",
    ret_status: str = "",
    ret_categoria_id: str = "",
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if tipo not in ("receita", "despesa"):
        tipo = "receita"
    return _templates.TemplateResponse(
        request,
        "financeiro/transacoes/form.html",
        {
            "transacao": None,
            "tipo": tipo,
            "categoria_nome_inicial": "",
            "action_url": "/financeiro/transacoes/nova",
            "cancel_url": _cancel_url_transacoes_lista(
                None,
                ret_page,
                ret_q,
                ret_tipo,
                ret_status,
                ret_categoria_id,
                ret_data_inicio,
                ret_data_fim,
                ret_page_size,
            ),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_tipo": ret_tipo,
            "ret_status": ret_status,
            "ret_categoria_id": ret_categoria_id,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/transacoes/nova", dependencies=_SO_GESTAO)
async def transacoes_post_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    tipo = form.get("tipo", "receita")
    dados = _extrair_dados_transacao_form(form, tipo)
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    _ret_tipo = form.get("ret_tipo", "")
    _ret_status = form.get("ret_status", "")
    _ret_categoria_id = form.get("ret_categoria_id", "")
    _ret_data_inicio = form.get("ret_data_inicio", "")
    _ret_data_fim = form.get("ret_data_fim", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    try:
        transacao_id = svc.criar_transacao_manual(dados, conn, usuario_id)
    except ValueError as e:
        dados_erro = dict(form)
        dados_erro["valor"] = _to_float(form.get("valor"))
        categoria_nome_inicial = _categoria_nome_inicial(dados_erro.get("categoria_id"), conn)
        return _templates.TemplateResponse(
            request,
            "financeiro/transacoes/form.html",
            {
                "transacao": None,
                "tipo": tipo,
                "categoria_nome_inicial": categoria_nome_inicial,
                "categoria_id_inicial": dados_erro.get("categoria_id") if categoria_nome_inicial else "",
                "action_url": "/financeiro/transacoes/nova",
                "cancel_url": _cancel_url_transacoes_lista(
                    None,
                    _ret_page,
                    _ret_q,
                    _ret_tipo,
                    _ret_status,
                    _ret_categoria_id,
                    _ret_data_inicio,
                    _ret_data_fim,
                    _ret_page_size,
                ),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_tipo": _ret_tipo,
                "ret_status": _ret_status,
                "ret_categoria_id": _ret_categoria_id,
                "ret_data_inicio": _ret_data_inicio,
                "ret_data_fim": _ret_data_fim,
                "ret_page_size": _ret_page_size,
                "dados": dados_erro,
                "erro": str(e),
            },
            status_code=422,
        )
    url = f"/financeiro/transacoes/{transacao_id}?ok=1"
    if _ret_page:
        qs = _qs_retorno_transacoes(
            _ret_page,
            _ret_q,
            _ret_tipo,
            _ret_status,
            _ret_categoria_id,
            _ret_data_inicio,
            _ret_data_fim,
            _ret_page_size,
        )
        url += f"&{qs}"
    return RedirectResponse(url=url, status_code=303)


@router.get("/transacoes/{transacao_id}", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def transacoes_detalhe(
    transacao_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_tipo: str = "",
    ret_status: str = "",
    ret_categoria_id: str = "",
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    transacao = repo.buscar_transacao_por_id(transacao_id, conn)
    if not transacao:
        raise ErroTela("Lançamento não encontrado", 404)
    return _templates.TemplateResponse(
        request,
        "financeiro/transacoes/detalhe.html",
        _contexto_detalhe_transacao(
            transacao,
            papel,
            conn,
            ret_page,
            ret_q,
            ret_tipo,
            ret_status,
            ret_categoria_id,
            ret_data_inicio,
            ret_data_fim,
            ret_page_size,
        ),
    )


@router.get("/transacoes/{transacao_id}/editar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def transacoes_get_editar(
    transacao_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_tipo: str = "",
    ret_status: str = "",
    ret_categoria_id: str = "",
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    transacao = repo.buscar_transacao_por_id(transacao_id, conn)
    if not transacao:
        raise ErroTela("Lançamento não encontrado", 404)
    if transacao["status"] != "pendente":
        url = f"/financeiro/transacoes/{transacao_id}?erro=nao_editavel"
        if ret_page:
            qs = _qs_retorno_transacoes(
                ret_page,
                ret_q,
                ret_tipo,
                ret_status,
                ret_categoria_id,
                ret_data_inicio,
                ret_data_fim,
                ret_page_size,
            )
            url += f"&{qs}"
        return RedirectResponse(url=url, status_code=303)
    categoria_nome_inicial = _categoria_nome_inicial(transacao["categoria_id"], conn)
    return _templates.TemplateResponse(
        request,
        "financeiro/transacoes/form.html",
        {
            "transacao": dict(transacao),
            "tipo": transacao["tipo"],
            "categoria_nome_inicial": categoria_nome_inicial,
            "action_url": f"/financeiro/transacoes/{transacao_id}/editar",
            "cobranca_em_aberto": svc.tem_cobranca_em_aberto(transacao),
            "cancel_url": _cancel_url_transacoes_detalhe(
                transacao_id,
                ret_page,
                ret_q,
                ret_tipo,
                ret_status,
                ret_categoria_id,
                ret_data_inicio,
                ret_data_fim,
                ret_page_size,
            ),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_tipo": ret_tipo,
            "ret_status": ret_status,
            "ret_categoria_id": ret_categoria_id,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/transacoes/{transacao_id}/editar", dependencies=_SO_GESTAO)
async def transacoes_post_editar(
    transacao_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    existente = repo.buscar_transacao_por_id(transacao_id, conn)
    if not existente:
        raise ErroTela("Lançamento não encontrado", 404)
    # Item 1.106: lançamento que não está pendente não reabre o formulário; a abertura redireciona.
    if existente["status"] != "pendente":
        raise ErroTela("Apenas lançamentos pendentes podem ser editados.", 409)
    dados = _extrair_dados_transacao_form(form, existente["tipo"])
    # Item 1.102: o formulário de editar não tem o pagador; o serviço mantém o que está gravado.
    del dados["pessoa_id"]
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    _ret_tipo = form.get("ret_tipo", "")
    _ret_status = form.get("ret_status", "")
    _ret_categoria_id = form.get("ret_categoria_id", "")
    _ret_data_inicio = form.get("ret_data_inicio", "")
    _ret_data_fim = form.get("ret_data_fim", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    try:
        svc.atualizar_transacao(transacao_id, dados, conn, usuario_id)
    except ValueError as e:
        dados_erro = dict(form)
        dados_erro["valor"] = _to_float(form.get("valor"))
        categoria_nome_inicial = _categoria_nome_inicial(dados_erro.get("categoria_id"), conn)
        return _templates.TemplateResponse(
            request,
            "financeiro/transacoes/form.html",
            {
                "transacao": dict(existente),
                "tipo": existente["tipo"],
                "categoria_nome_inicial": categoria_nome_inicial,
                "categoria_id_inicial": dados_erro.get("categoria_id") if categoria_nome_inicial else "",
                "action_url": f"/financeiro/transacoes/{transacao_id}/editar",
                "cobranca_em_aberto": svc.tem_cobranca_em_aberto(existente),
                "cancel_url": _cancel_url_transacoes_detalhe(
                    transacao_id,
                    _ret_page,
                    _ret_q,
                    _ret_tipo,
                    _ret_status,
                    _ret_categoria_id,
                    _ret_data_inicio,
                    _ret_data_fim,
                    _ret_page_size,
                ),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_tipo": _ret_tipo,
                "ret_status": _ret_status,
                "ret_categoria_id": _ret_categoria_id,
                "ret_data_inicio": _ret_data_inicio,
                "ret_data_fim": _ret_data_fim,
                "ret_page_size": _ret_page_size,
                "dados": dados_erro,
                "erro": str(e),
            },
            status_code=422,
        )
    url = "/financeiro/transacoes/?ok=1"
    if _ret_page:
        qs = _qs_retorno_transacoes(
            _ret_page,
            _ret_q,
            _ret_tipo,
            _ret_status,
            _ret_categoria_id,
            _ret_data_inicio,
            _ret_data_fim,
            _ret_page_size,
            prefixo="",
        )
        url += f"&{qs}"
    url += f"&_anchor=transacao-row-{transacao_id}"
    return RedirectResponse(url=url, status_code=303)


@router.post("/transacoes/{transacao_id}/baixa", dependencies=_SO_GESTAO)
async def transacoes_baixa(
    transacao_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    try:
        svc.dar_baixa(
            transacao_id,
            form.get("data_pagamento") or None,
            form.get("forma_pagamento") or None,
            conn,
            usuario_id,
            origem="ui",
        )
    except ValueError as e:  # noqa: BR6 — _detalhe_transacao_com_erro devolve 409
        dados = {c: form.get(c, "") for c in ("data_pagamento", "forma_pagamento")}
        return _detalhe_transacao_com_erro(request, transacao_id, papel, str(e), conn, dados)
    return RedirectResponse(url=f"/financeiro/transacoes/{transacao_id}?ok=1", status_code=303)


@router.post("/transacoes/{transacao_id}/estorno", dependencies=_SO_ADMIN)
def transacoes_estorno(
    transacao_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.estornar(transacao_id, conn, usuario_id, papel, origem="ui")
    except ValueError as e:  # noqa: BR6 — _detalhe_transacao_com_erro devolve 409
        return _detalhe_transacao_com_erro(request, transacao_id, papel, str(e), conn)
    return RedirectResponse(url=f"/financeiro/transacoes/{transacao_id}?ok=1", status_code=303)


@router.post("/transacoes/{transacao_id}/cobranca-whatsapp", dependencies=_SO_COBRANCA)
async def transacoes_cobranca_whatsapp(
    transacao_id: int,
    request: Request,
    emissor_tipo: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    # D25: o caminho da rota não muda; a cobrança sai por todos os canais disponíveis (WhatsApp e e-mail).
    try:
        await svc_cobranca.emitir_cobranca(transacao_id, emissor_tipo, usuario_id, conn)
    except (ValueError, PagamentoGatewayError) as e:  # noqa: BR6 — _detalhe_transacao_com_erro devolve 409
        dados = {"emissor_tipo": emissor_tipo}
        return _detalhe_transacao_com_erro(request, transacao_id, papel, str(e), conn, dados)
    return RedirectResponse(url=f"/financeiro/transacoes/{transacao_id}?ok=cobranca", status_code=303)


@router.post("/transacoes/{transacao_id}/limpar-cobranca", dependencies=_SO_COBRANCA)
async def transacoes_limpar_cobranca(
    transacao_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        resultado = await svc_cobranca.limpar_cobranca(transacao_id, usuario_id, conn)
    except (ValueError, PagamentoGatewayError) as e:  # noqa: BR6 — _detalhe_transacao_com_erro devolve 409
        return _detalhe_transacao_com_erro(request, transacao_id, papel, str(e), conn)
    ok_flag = "baixa_auto" if resultado["acao"] == "baixa_aplicada" else "1"
    return RedirectResponse(url=f"/financeiro/transacoes/{transacao_id}?ok={ok_flag}", status_code=303)


@router.post("/transacoes/{transacao_id}/cancelar", dependencies=_SO_GESTAO)
async def transacoes_cancelar(
    transacao_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    cancelar_futuras = form.get("cancelar_futuras") == "1"
    try:
        svc.cancelar(transacao_id, conn, usuario_id, cancelar_futuras=cancelar_futuras)
    except ValueError as e:  # noqa: BR6 — _detalhe_transacao_com_erro devolve 409
        return _detalhe_transacao_com_erro(request, transacao_id, papel, str(e), conn)
    return RedirectResponse(url="/financeiro/transacoes/?ok=1", status_code=303)


# ----------------------------------------------------------------------------
# Lote de convênio
# ----------------------------------------------------------------------------


@router.get("/lotes/novo", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def lote_novo(
    request: Request,
    operadora_id: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    op_id = _to_int(operadora_id)
    elegiveis = svc.listar_elegiveis_lote(op_id, data_inicio or None, data_fim or None, conn) if op_id else []
    operadora_nome_inicial = ""
    if op_id:
        op = repo.buscar_operadora_por_id(op_id, conn)
        if op:
            operadora_nome_inicial = op["nome"]
    resposta = _templates.TemplateResponse(
        request,
        "financeiro/lote.html",
        {
            "operadora_nome_inicial": operadora_nome_inicial,
            "operadora_id": op_id,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "elegiveis": elegiveis,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/lotes/tabela", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def lote_tabela(
    request: Request,
    operadora_id: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    apenas_linhas: bool = False,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    op_id = _to_int(operadora_id)
    elegiveis = svc.listar_elegiveis_lote(op_id, data_inicio or None, data_fim or None, conn) if op_id else []
    template = "partials/financeiro/lote_linhas.html" if apenas_linhas else "partials/financeiro/lote_tabela.html"
    resposta = _templates.TemplateResponse(
        request,
        template,
        {
            "elegiveis": elegiveis,
            "operadora_id": op_id,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.post("/lotes/novo", dependencies=_SO_GESTAO)
async def lote_post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    operadora_id = _to_int(form.get("operadora_id"))
    agendamento_ids = [i for i in (_to_int(x) for x in form.getlist("agendamento_id")) if i is not None]
    valor_total = _to_float(form.get("valor_total"))
    data_vencimento = form.get("data_vencimento") or ""
    descricao = form.get("descricao") or None
    try:
        transacao_id = svc.montar_lote(
            operadora_id, agendamento_ids, valor_total, data_vencimento, descricao, conn, usuario_id
        )
    except ValueError as e:
        op = repo.buscar_operadora_por_id(operadora_id, conn) if operadora_id else None
        enviados = {
            campo: form.get(campo, "")
            for campo in (
                "data_inicio",
                "data_fim",
                "extra_data_inicio",
                "extra_data_fim",
                "valor_total",
                "data_vencimento",
                "descricao",
            )
        }
        elegiveis = []
        if op:
            data_inicio, data_fim, _ = sanitizar_periodo(enviados["data_inicio"], enviados["data_fim"])
            no_periodo = svc.listar_elegiveis_lote(operadora_id, data_inicio or None, data_fim or None, conn)
            visiveis = {a["id"] for a in no_periodo} | set(agendamento_ids)
            # O marcado que veio de "Buscar mais elegíveis" está fora do período e também precisa voltar.
            todos = svc.listar_elegiveis_lote(operadora_id, None, None, conn)
            elegiveis = [a for a in todos if a["id"] in visiveis]
        return _templates.TemplateResponse(
            request,
            "financeiro/lote.html",
            {
                **enviados,
                "operadora_nome_inicial": op["nome"] if op else form.get("q", ""),
                "operadora_id": operadora_id if op else None,
                "elegiveis": elegiveis,
                "marcados": set(agendamento_ids),
                "erro": str(e),
            },
            status_code=422,
        )
    return RedirectResponse(url=f"/financeiro/transacoes/{transacao_id}?ok=1", status_code=303)


# ----------------------------------------------------------------------------
# Comissões
# ----------------------------------------------------------------------------


@router.get("/comissoes", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def comissoes_index(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    grupos = svc.listar_comissoes_agrupadas(conn)
    return _templates.TemplateResponse(request, "financeiro/comissoes.html", {"grupos": grupos})


@router.get("/comissoes/minhas", response_class=HTMLResponse)
def comissoes_minhas(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    status: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    resultado = svc.listar_comissoes_usuario(
        usuario_id, conn, status or None, page=page, por_pagina=resolver_page_size(page_size)
    )
    return _templates.TemplateResponse(request, "financeiro/comissoes_minhas.html", {**resultado, "status": status})


@router.get("/comissoes/minhas/buscar", response_class=HTMLResponse)
def comissoes_minhas_buscar(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    status: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    resultado = svc.listar_comissoes_usuario(
        usuario_id,
        conn,
        status or None,
        page=page,
        por_pagina=resolver_page_size(page_size),
        primeiro_registro=primeiro_registro,
    )
    return _templates.TemplateResponse(
        request, "partials/financeiro/comissoes_minhas_lista.html", {**resultado, "status": status}
    )


@router.post("/comissoes/{usuario_id_profissional}/pagar", dependencies=_SO_GESTAO)
def comissoes_pagar(
    usuario_id_profissional: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.pagar_comissoes_usuario(usuario_id_profissional, conn, usuario_id)
    except ValueError as e:
        return RedirectResponse(url=f"/financeiro/comissoes?erro={quote(str(e))}", status_code=303)
    return RedirectResponse(url="/financeiro/comissoes?ok=1", status_code=303)
