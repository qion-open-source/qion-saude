import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import get_current_user, get_db, get_papel_usuario, papel_permitido
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import atendimento as ag_repo
from app.repositories import prontuarios as repo
from app.routers._importacao import analisar_upload
from app.routers._lista_retorno import qs_reabrir_formulario, url_lista_modelo
from app.routers._modelos import buscar_modelos_json
from app.services import prontuarios as svc
from app.services import prontuarios_importacao as svc_imp
from app.services.html_seguro import limpar_html_rico
from app.services.recusas import RegistroNaoEncontradoError
from app.utils import eh_dono_ou_gestor, paginar, resolver_page_size

router = APIRouter()
_templates = make_templates()

_SO_GESTAO = [Depends(papel_permitido("administrador", "colaborador"))]
_LEITURA_MODELOS = [Depends(papel_permitido("administrador", "colaborador", "profissional"))]


# 404 × 403 (especificacao_crud_lista_gerenciavel.md §4.7): o agendamento de outro profissional existe.
_MSG_AGENDAMENTO_DE_OUTRO = "Agendamento pertence a outro profissional"


def _ctx_agendamento(agendamento_id: int, usuario_id: int, conn: sqlite3.Connection):
    # Uso: fluxos de criação/edição/assinatura — exclusivos do profissional dono
    # (administrador/colaborador não assinam/alteram prontuário de terceiro).
    ag = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if ag["usuario_id"] != usuario_id:
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    return ag


def _ctx_agendamento_visualizacao(agendamento_id: int, usuario_id: int, papel: str, conn: sqlite3.Connection):
    # Uso: apenas visualização (administrador/colaborador veem qualquer agendamento).
    ag = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    return ag


def _url_calendario(ag: dict) -> str:
    data = ag["data_hora_inicio"][:10]
    return f"/atendimento/?view=semana&data={data}&focus=ag-{ag['id']}"


# ── Modelos ────────────────────────────────────────────────────────────────


@router.get("/modelos/", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def listar_modelos(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_modelos(conn, busca)
    paginacao = paginar(total, page, page_size_resolvido)
    modelos = repo.listar_modelos_paginado(conn, busca, paginacao["offset"], page_size_resolvido)
    return _templates.TemplateResponse(
        request,
        "prontuarios/modelos/index.html",
        {"modelos": [dict(m) for m in modelos], "paginacao": paginacao, "q": q},
    )


@router.get("/modelos/buscar", response_class=JSONResponse, dependencies=_LEITURA_MODELOS)
def buscar_modelos(
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return JSONResponse(buscar_modelos_json(q, conn, repo.buscar_modelos_por_texto))


@router.get("/modelos/buscar-lista", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def buscar_modelos_lista(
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
    total = repo.contar_modelos(conn, busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    modelos = repo.listar_modelos_paginado(conn, busca, paginacao["offset"], page_size_resolvido)
    return _templates.TemplateResponse(
        request,
        "partials/prontuarios/modelos/lista.html",
        {"modelos": [dict(m) for m in modelos], "paginacao": paginacao, "q": q},
    )


@router.get("/modelos/novo", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def get_novo_modelo(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "prontuarios/modelos/form.html",
        {"ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size},
    )


@router.post("/modelos/novo", dependencies=_SO_GESTAO)
def post_novo_modelo(
    request: Request,
    titulo: str = Form(...),
    descricao: str = Form(""),
    conteudo: str = Form(""),
    acao: str = Form("salvar_sair"),
    ret_page: int = Form(0),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        modelo_id = svc.criar_modelo(titulo, descricao, conteudo, conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "prontuarios/modelos/form.html",
            {
                "modelo": {"titulo": titulo, "descricao": descricao, "conteudo": conteudo},
                "erro": str(e),
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
            },
            status_code=422,
        )
    if acao == "salvar":
        qs = qs_reabrir_formulario(ret_page, ret_page_size, q=ret_q)
        return RedirectResponse(url=f"/prontuarios/modelos/{modelo_id}/editar?ok=1{qs}", status_code=303)
    url = url_lista_modelo("/prontuarios/modelos/", ret_page, ret_page_size, f"modelo-row-{modelo_id}", q=ret_q)
    return RedirectResponse(url=url, status_code=303)


@router.get("/modelos/{modelo_id}/editar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def get_editar_modelo(
    modelo_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo:
        raise ErroTela("Modelo não encontrado", 404)
    return _templates.TemplateResponse(
        request,
        "prontuarios/modelos/form.html",
        {"modelo": dict(modelo), "ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size},
    )


@router.post("/modelos/{modelo_id}/editar", dependencies=_SO_GESTAO)
def post_editar_modelo(
    modelo_id: int,
    request: Request,
    titulo: str = Form(...),
    descricao: str = Form(""),
    conteudo: str = Form(""),
    acao: str = Form("salvar_sair"),
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: modelo que não existe dá 404 antes da validação (com campo vazio reabria o formulário vazio).
    if not repo.buscar_modelo_por_id(modelo_id, conn):
        raise ErroTela("Modelo não encontrado", 404)
    try:
        svc.atualizar_modelo(modelo_id, titulo, descricao, conteudo, conn, usuario_id=usuario_id)
    except ValueError as e:
        if isinstance(e, RegistroNaoEncontradoError):
            raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
        modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
        return _templates.TemplateResponse(
            request,
            "prontuarios/modelos/form.html",
            {
                "modelo": {
                    **(dict(modelo_atual) if modelo_atual else {}),
                    "titulo": titulo,
                    "descricao": descricao,
                    "conteudo": conteudo,
                },
                "erro": str(e),
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
            },
            status_code=422,
        )
    if acao == "salvar":
        qs = qs_reabrir_formulario(ret_page, ret_page_size, q=ret_q)
        return RedirectResponse(url=f"/prontuarios/modelos/{modelo_id}/editar?ok=1{qs}", status_code=303)
    url = url_lista_modelo("/prontuarios/modelos/", ret_page, ret_page_size, f"modelo-row-{modelo_id}", q=ret_q)
    return RedirectResponse(url=url, status_code=303)


@router.get("/modelos/{modelo_id}/conteudo", dependencies=_LEITURA_MODELOS)
def get_modelo_conteudo(
    modelo_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    modelo = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo or not modelo["ativo"]:
        raise ErroTela("Modelo de ficha não encontrado ou inativo.", 404)
    return JSONResponse({"html": limpar_html_rico(modelo["conteudo"])})


@router.post("/modelos/{modelo_id}/ativar", dependencies=_SO_GESTAO)
def ativar_modelo(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        atualizado = svc.definir_ativo_modelo(modelo_id, True, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Modelo não encontrado", 404) from None
    return _templates.TemplateResponse(
        request,
        "partials/prontuarios/modelos/linha.html",
        {"m": atualizado},
    )


@router.post("/modelos/{modelo_id}/desativar", dependencies=_SO_GESTAO)
def desativar_modelo(
    modelo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        atualizado = svc.definir_ativo_modelo(modelo_id, False, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Modelo não encontrado", 404) from None
    return _templates.TemplateResponse(
        request,
        "partials/prontuarios/modelos/linha.html",
        {"m": atualizado},
    )


@router.get("/modelos/importar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def get_importar_modelos(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Modelos de Prontuário",
            "voltar_url": "/prontuarios/modelos/",
            "url_analisar": "/prontuarios/modelos/importar/analisar",
            "url_confirmar": "/prontuarios/modelos/importar/confirmar",
            "max_mb": 2,
            "colunas": ["titulo", "descricao", "conteudo"],
        },
    )


@router.post("/modelos/importar/analisar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
async def post_importar_modelos_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(arquivo, conn, svc_imp.validar_arquivo, svc_imp.analisar_para_preview)
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post("/modelos/importar/confirmar", response_class=HTMLResponse, dependencies=_SO_GESTAO)
async def post_importar_modelos_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/prontuarios/modelos/", "label_ver": "Ver modelos"}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar(conteudo, conn, usuario_id=usuario_id)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


# ── Gateway contextual por agendamento ────────────────────────────────────


@router.get("/agendamento/{agendamento_id}", response_class=HTMLResponse)
def gateway_agendamento(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = _ctx_agendamento_visualizacao(agendamento_id, usuario_id, papel, conn)
    eh_dono = ag["usuario_id"] == usuario_id
    prontuarios = repo.listar_por_agendamento(agendamento_id, conn)
    if not prontuarios and eh_dono and ag["status"] == "em_atendimento":
        return RedirectResponse(url=f"/prontuarios/novo/{agendamento_id}", status_code=303)
    return _templates.TemplateResponse(
        request,
        "prontuarios/lista_agendamento.html",
        {
            "agendamento": dict(ag),
            "prontuarios": [{**dict(p), "eh_responsavel": p["usuario_id"] == usuario_id} for p in prontuarios],
            "url_calendario": _url_calendario(ag),
            "eh_dono": eh_dono,
        },
    )


# ── Novo prontuário ────────────────────────────────────────────────────────


@router.get("/novo/{agendamento_id}", response_class=HTMLResponse)
def get_novo(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ag = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if ag["usuario_id"] != usuario_id:
        raise ErroTela("Apenas o profissional responsável pode criar fichas de evolução para este agendamento.", 403)
    if ag["status"] != "em_atendimento":
        raise ErroTela("Operação não permitida para o status atual", 403)
    return _templates.TemplateResponse(
        request,
        "prontuarios/editor.html",
        {
            "agendamento": dict(ag),
            "prontuario": None,
            "tem_fichas": bool(repo.listar_por_agendamento(agendamento_id, conn)),
            "url_calendario": _url_calendario(ag),
        },
    )


@router.post("/novo/{agendamento_id}")
def post_novo(
    agendamento_id: int,
    conteudo: str = Form(""),
    acao: Literal["salvar", "assinar"] = Form("salvar"),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        pr_id = svc.criar(agendamento_id, usuario_id, conteudo, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    if acao == "assinar":
        try:
            svc.assinar(pr_id, usuario_id, conn)
        except ValueError as e:
            raise ErroTela(str(e), status_code=409) from None
        return RedirectResponse(url=f"/prontuarios/{pr_id}", status_code=303)
    return RedirectResponse(url=f"/prontuarios/{pr_id}/editar", status_code=303)


# ── Visualizar (read-only) ─────────────────────────────────────────────────


@router.get("/{prontuario_id}", response_class=HTMLResponse)
def visualizar(
    prontuario_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise ErroTela("Prontuário não encontrado", 404)
    if not eh_dono_ou_gestor(pr["usuario_id"], usuario_id, papel):
        raise ErroTela("Acesso negado", 403)
    ag = _ctx_agendamento_visualizacao(pr["agendamento_id"], usuario_id, papel, conn)
    return _templates.TemplateResponse(
        request,
        "prontuarios/visualizar.html",
        {
            "prontuario": dict(pr),
            "agendamento": dict(ag),
            "url_calendario": _url_calendario(ag),
            "eh_responsavel": pr["usuario_id"] == usuario_id,
        },
    )


# ── Editar ─────────────────────────────────────────────────────────────────


@router.get("/{prontuario_id}/editar", response_class=HTMLResponse)
def get_editar(
    prontuario_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise ErroTela("Prontuário não encontrado", 404)
    if pr["usuario_id"] != usuario_id:
        raise ErroTela("Acesso negado", 403)
    if pr["assinado"]:
        return RedirectResponse(url=f"/prontuarios/{prontuario_id}", status_code=303)
    ag = _ctx_agendamento(pr["agendamento_id"], usuario_id, conn)
    if ag["status"] != "em_atendimento":
        return RedirectResponse(url=f"/prontuarios/{prontuario_id}", status_code=303)
    return _templates.TemplateResponse(
        request,
        "prontuarios/editor.html",
        {
            "prontuario": dict(pr),
            "agendamento": dict(ag),
            "url_calendario": _url_calendario(ag),
        },
    )


@router.post("/{prontuario_id}/editar")
def post_editar(
    prontuario_id: int,
    conteudo: str = Form(""),
    acao: Literal["salvar", "assinar"] = Form("salvar"),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise ErroTela("Prontuário não encontrado", status_code=404)
    if pr["usuario_id"] != usuario_id:
        raise ErroTela("Acesso negado", status_code=403)
    if pr["assinado"]:
        raise ErroTela("Prontuário já está assinado", status_code=409)
    ag = ag_repo.buscar_agendamento_por_id(pr["agendamento_id"], conn)
    if not ag or ag["status"] != "em_atendimento":
        raise ErroTela("O atendimento desta ficha já foi encerrado.", status_code=409)
    try:
        svc.atualizar_conteudo(prontuario_id, usuario_id, conteudo, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    except Exception:
        raise ErroTela("Erro interno ao salvar", status_code=500) from None
    if acao == "assinar":
        try:
            svc.assinar(prontuario_id, usuario_id, conn)
        except ValueError as e:
            raise ErroTela(str(e), status_code=409) from None
        return RedirectResponse(url=f"/prontuarios/{prontuario_id}", status_code=303)
    return RedirectResponse(url=f"/prontuarios/{prontuario_id}/editar", status_code=303)


# ── Remover ────────────────────────────────────────────────────────────────


@router.post("/{prontuario_id}/remover")
def remover(
    prontuario_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        agendamento_id = svc.remover(prontuario_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return RedirectResponse(url=f"/prontuarios/agendamento/{agendamento_id}", status_code=303)


# ── Reabrir prontuário assinado ────────────────────────────────────────────


@router.post("/{prontuario_id}/reabrir")
def reabrir_prontuario(
    prontuario_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        agendamento_id = svc.reabrir_prontuario(prontuario_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return RedirectResponse(url=f"/prontuarios/agendamento/{agendamento_id}", status_code=303)


# ── Assinar ────────────────────────────────────────────────────────────────


@router.get("/{prontuario_id}/assinar", response_class=HTMLResponse)
def get_assinar(
    prontuario_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise ErroTela("Prontuário não encontrado", 404)
    if pr["usuario_id"] != usuario_id:
        raise ErroTela("Acesso negado", 403)
    ag = _ctx_agendamento(pr["agendamento_id"], usuario_id, conn)
    if pr["assinado"] or ag["status"] == "concluido":
        return RedirectResponse(url=f"/prontuarios/{prontuario_id}", status_code=303)
    if ag["status"] != "em_atendimento":
        raise ErroTela("Operação não permitida para o status atual", 403)
    return _templates.TemplateResponse(
        request,
        "prontuarios/assinar.html",
        {
            "prontuario": dict(pr),
            "agendamento": dict(ag),
            "url_calendario": _url_calendario(ag),
        },
    )


@router.post("/{prontuario_id}/assinar")
def post_assinar(
    prontuario_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.assinar(prontuario_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    pr = repo.buscar_por_id(prontuario_id, conn)
    return RedirectResponse(url=f"/prontuarios/agendamento/{pr['agendamento_id']}", status_code=303)
