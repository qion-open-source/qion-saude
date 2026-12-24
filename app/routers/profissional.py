import sqlite3

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.dependencies import get_current_user, get_db, get_papel_usuario
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.repositories import profissional as repo_profissional
from app.services import profissional as svc

router = APIRouter()
_templates = make_templates()


@router.get("/buscar-responsavel", response_class=HTMLResponse)
def buscar_responsavel(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    q = q_profissional or q
    pode_escolher = papel != "profissional" and len(q) >= 2
    profissionais = repo_profissional.buscar_ativos(q, conn) if pode_escolher else []
    return _templates.TemplateResponse(
        request,
        "partials/profissional/buscar_responsavel_resultados.html",
        {"profissionais": profissionais},
    )


@router.get("/", response_class=HTMLResponse)
def get_profissional(
    request: Request,
    pendencia: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    profissional = svc.buscar(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "profissional/form.html",
        {"profissional": profissional, "pendencia": pendencia, "papel": papel},
    )


@router.post("/")
def post_profissional(
    request: Request,
    ocupacao: str = Form(default=""),
    especialidade: str = Form(default=""),
    identidade: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {"ocupacao": ocupacao, "especialidade": especialidade, "identidade": identidade}
    try:
        svc.salvar(usuario_id, dados, conn)
    except ValueError as e:
        existente = svc.buscar(usuario_id, conn)
        profissional = {
            "ocupacao": ocupacao,
            "especialidade": especialidade,
            "identidade": identidade,
            "percentual_comissao": existente.get("percentual_comissao") if existente else None,
            "assinatura_imagem": existente.get("assinatura_imagem") if existente else None,
        }
        return _templates.TemplateResponse(
            request,
            "profissional/form.html",
            {"profissional": profissional, "erro": str(e), "papel": papel},
            status_code=422,
        )
    return RedirectResponse(url="/profissional/?ok=1", status_code=303)


@router.post("/assinatura")
async def post_assinatura(
    request: Request,
    assinatura_foto: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await assinatura_foto.read()
    try:
        svc.salvar_assinatura_imagem(usuario_id, conteudo, conn)
    except ValueError as e:
        profissional = svc.buscar(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "profissional/form.html",
            {"profissional": profissional, "erro_assinatura": str(e)},
            status_code=422,
        )
    return RedirectResponse(url="/profissional/?ok=1", status_code=303)


@router.get("/assinatura/{nome_arquivo}")
def get_assinatura_imagem(
    nome_arquivo: str,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    caminho = svc.resolver_caminho_assinatura(usuario_id, nome_arquivo, conn)
    if not caminho:
        raise ErroTela("Imagem não encontrada", 404)
    # Item 24.115: a rubrica serve para assinar documento e não fica no navegador (computador compartilhado)
    return FileResponse(path=caminho, headers={"Cache-Control": "private, no-store"})


@router.post("/assinatura/remover")
def post_assinatura_remover(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    svc.remover_assinatura_imagem(usuario_id, conn)
    return RedirectResponse(url="/profissional/?ok=1", status_code=303)
