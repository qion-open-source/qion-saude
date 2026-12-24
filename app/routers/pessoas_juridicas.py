import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.dependencies import get_current_user, get_db
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.repositories import identity as repo_identity
from app.repositories import pessoas_juridicas as repo_pj
from app.services import pessoas_juridicas as svc
from app.utils import aplicar_toast, paginar, resolver_page_size

router = APIRouter()
_templates = make_templates()


def _is_ativa(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> bool:
    return repo_identity.buscar_pj_ativa_id(usuario_id, conn) == pj_id


def _voltar_url(pj_id: int, ret_page: int, ret_q: str, ret_page_size: int = 0) -> str:
    if not ret_page:
        return f"/pessoas-juridicas/?_anchor=pj-row-{pj_id}"
    qs = f"page={ret_page}&page_size={resolver_page_size(ret_page_size)}"
    if ret_q:
        qs += f"&q={quote(ret_q)}"
    return f"/pessoas-juridicas/?{qs}&_anchor=pj-row-{pj_id}"


def _ctx_lista(
    usuario_id: int,
    conn: sqlite3.Connection,
    q: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_pjs(usuario_id, conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    pjs = svc.listar_pjs(usuario_id, conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido)
    return {"pjs": pjs, "paginacao": paginacao, "q": q}


@router.get("/", response_class=HTMLResponse)
def lista(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "pessoas_juridicas/index.html", _ctx_lista(usuario_id, conn, q, page, page_size)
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
    return _templates.TemplateResponse(
        request,
        "partials/pessoas_juridicas/lista.html",
        _ctx_lista(usuario_id, conn, q, page, page_size, primeiro_registro),
    )


@router.get("/nova", response_class=HTMLResponse)
def get_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "pessoas_juridicas/form.html",
        {"pj": None, "action_url": "/pessoas-juridicas/nova", "cancel_url": "/pessoas-juridicas/", "dados": {}},
    )


@router.post("/nova")
async def post_nova(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = _extrair_dados_form(form)
    try:
        pj_id = svc.criar(usuario_id, dados, conn)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "pessoas_juridicas/form.html",
            {
                "pj": None,
                "action_url": "/pessoas-juridicas/nova",
                "cancel_url": "/pessoas-juridicas/",
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?ok=1", status_code=303)


@router.get("/{pj_id}", response_class=HTMLResponse)
def detalhe(
    pj_id: int,
    request: Request,
    ret_source: str = "",
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        pj = svc.buscar_pj_por_id(pj_id, usuario_id, conn)
    except ValueError:
        raise ErroTela("Pessoa jurídica não encontrada.", 404) from None
    return _templates.TemplateResponse(
        request,
        "pessoas_juridicas/detalhe.html",
        {
            "pj": pj,
            "is_ativa": _is_ativa(pj_id, usuario_id, conn),
            "ret_source": ret_source,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
        },
    )


@router.get("/{pj_id}/editar", response_class=HTMLResponse)
def get_editar(
    pj_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        pj = svc.buscar_pj_por_id(pj_id, usuario_id, conn)
    except ValueError:
        raise ErroTela("Pessoa jurídica não encontrada.", 404) from None
    return _templates.TemplateResponse(
        request,
        "pessoas_juridicas/form.html",
        {
            "pj": pj,
            "action_url": f"/pessoas-juridicas/{pj_id}/editar",
            "cancel_url": _voltar_url(pj_id, ret_page, ret_q, ret_page_size),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "dados": {},
        },
    )


@router.post("/{pj_id}/editar")
async def post_editar(
    pj_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = _extrair_dados_form(form)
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
        svc.atualizar(pj_id, usuario_id, dados, conn)
    except ValueError as e:
        try:
            pj = svc.buscar_pj_por_id(pj_id, usuario_id, conn)
        except ValueError:
            raise ErroTela("Pessoa jurídica não encontrada.", 404) from None
        return _templates.TemplateResponse(
            request,
            "pessoas_juridicas/form.html",
            {
                "pj": pj,
                "action_url": f"/pessoas-juridicas/{pj_id}/editar",
                "cancel_url": _voltar_url(pj_id, _ret_page, _ret_q, _ret_page_size),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "dados": dict(form),
                "erro": str(e),
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"page={_ret_page}&page_size={resolver_page_size(_ret_page_size)}"
        if _ret_q:
            qs += f"&q={quote(_ret_q)}"
        return RedirectResponse(url=f"/pessoas-juridicas/?ok=1&{qs}&_anchor=pj-row-{pj_id}", status_code=303)
    return RedirectResponse(url=f"/pessoas-juridicas/?ok=1&_anchor=pj-row-{pj_id}", status_code=303)


@router.post("/{pj_id}/vincular")
def post_vincular(
    pj_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: pessoa jurídica que não existe não volta com ?erro= para um detalhe que não abre.
    if not repo_pj.buscar_por_id(pj_id, usuario_id, conn):
        raise ErroTela("Pessoa jurídica não encontrada.", 404)
    try:
        svc.vincular(pj_id, usuario_id, conn)
    except ValueError as e:
        return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?erro={quote(str(e))}", status_code=303)
    return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?ok=1", status_code=303)


@router.post("/{pj_id}/desvincular")
def post_desvincular(
    pj_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    svc.desvincular(usuario_id, conn)
    return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?ok=1", status_code=303)


@router.post("/{pj_id}/excluir")
def post_excluir(
    pj_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.excluir(pj_id, usuario_id, conn)
    except ValueError as e:
        try:
            pj = svc.buscar_pj_por_id(pj_id, usuario_id, conn)
        except ValueError:
            raise ErroTela("Pessoa jurídica não encontrada.", 404) from None
        return _templates.TemplateResponse(
            request,
            "pessoas_juridicas/detalhe.html",
            {"pj": pj, "is_ativa": _is_ativa(pj_id, usuario_id, conn), "erro": str(e)},
            status_code=422,
        )
    return RedirectResponse(url="/pessoas-juridicas/?ok=1", status_code=303)


@router.post("/{pj_id}/logomarca")
async def post_logomarca(
    pj_id: int,
    request: Request,
    logomarca_foto: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await logomarca_foto.read()
    try:
        svc.salvar_logomarca_pj(pj_id, usuario_id, conteudo, conn)
    except ValueError as e:
        try:
            pj = svc.buscar_pj_por_id(pj_id, usuario_id, conn)
        except ValueError:
            raise ErroTela("Pessoa jurídica não encontrada.", 404) from None
        return _templates.TemplateResponse(
            request,
            "pessoas_juridicas/detalhe.html",
            {"pj": pj, "is_ativa": _is_ativa(pj_id, usuario_id, conn), "erro_logo": str(e)},
            status_code=422,
        )
    return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?ok=1", status_code=303)


@router.get("/{pj_id}/logomarca/{nome_arquivo}")
def get_logomarca(
    pj_id: int,
    nome_arquivo: str,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    caminho = svc.resolver_caminho_logomarca_pj(pj_id, usuario_id, nome_arquivo, conn)
    if not caminho:
        raise ErroTela("Imagem não encontrada", 404)
    return FileResponse(path=caminho, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/{pj_id}/logomarca/remover")
def post_logomarca_remover(
    pj_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: pessoa jurídica que não existe não volta com ?erro= para um detalhe que não abre.
    if not repo_pj.buscar_por_id(pj_id, usuario_id, conn):
        raise ErroTela("Pessoa jurídica não encontrada.", 404)
    try:
        svc.remover_logomarca_pj(pj_id, usuario_id, conn)
    except ValueError as e:
        return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?erro={quote(str(e))}", status_code=303)
    return RedirectResponse(url=f"/pessoas-juridicas/{pj_id}?ok=1", status_code=303)


@router.post("/{pj_id}/ativar")
def post_ativar(
    request: Request,
    pj_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.reativar(pj_id, usuario_id, conn)
    except ValueError as e:
        erro = str(e)
    pj_row = repo_pj.buscar_por_id(pj_id, usuario_id, conn)
    if not pj_row:
        raise ErroTela("Pessoa jurídica não encontrada.", 404)
    pj = dict(pj_row)
    pj["is_ativa"] = _is_ativa(pj_id, usuario_id, conn)
    resposta = _templates.TemplateResponse(request, "partials/pessoas_juridicas/linha.html", {"pj": pj})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


@router.post("/{pj_id}/desativar")
def post_desativar(
    request: Request,
    pj_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    erro = None
    try:
        svc.excluir(pj_id, usuario_id, conn)
    except ValueError as e:
        erro = str(e)
    pj_row = repo_pj.buscar_por_id(pj_id, usuario_id, conn)
    if not pj_row:
        raise ErroTela("Pessoa jurídica não encontrada.", 404)
    pj = dict(pj_row)
    pj["is_ativa"] = _is_ativa(pj_id, usuario_id, conn)
    resposta = _templates.TemplateResponse(request, "partials/pessoas_juridicas/linha.html", {"pj": pj})
    if erro:
        aplicar_toast(resposta, erro=erro)
    return resposta


def _extrair_dados_form(form) -> dict:
    return {
        "cnpj": form.get("cnpj", ""),
        "nome_fantasia": form.get("nome_fantasia", "").strip(),
        "codigo": form.get("codigo", "").strip() or None,
        "email": form.get("email", "").strip() or None,
        "telefone": form.get("telefone", "").strip() or None,
        "cep": form.get("cep", "").strip() or None,
        "logradouro": form.get("logradouro", "").strip() or None,
        "numero": form.get("numero", "").strip() or None,
        "complemento": form.get("complemento", "").strip() or None,
        "bairro": form.get("bairro", "").strip() or None,
        "cidade": form.get("cidade", "").strip() or None,
        "estado": form.get("estado", "").strip() or None,
        "pais": form.get("pais", "").strip() or None,
    }
