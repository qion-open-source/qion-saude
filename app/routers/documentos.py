import logging
import secrets
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import (
    _papel_por_id,
    get_current_user,
    get_current_user_opcional,
    get_db,
    get_papel_usuario,
    papel_permitido,
    recusar_pessoa_mesclada,
    usuario_id_visibilidade,
)
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import certificados_icp as repo_cert
from app.repositories import documento_aceites as repo_aceites
from app.repositories import documentos as repo
from app.repositories import identity as repo_identity
from app.repositories import mensageria as repo_msg
from app.repositories import pessoas as repo_pessoas
from app.repositories import pessoas_juridicas as repo_pj
from app.routers._importacao import analisar_upload
from app.routers._lista_retorno import qs_reabrir_formulario, url_lista_modelo
from app.routers._modelos import buscar_modelos_json
from app.services import certificados_icp as svc_cert
from app.services import documentos as svc
from app.services import documentos_icp as svc_icp
from app.services import documentos_importacao as svc_imp
from app.services import documentos_pdf as svc_pdf
from app.services import mensageria as svc_mensageria
from app.services import pessoas_duplicidade as svc_duplicidade
from app.services import profissional as svc_prof
from app.services.html_seguro import limpar_html_rico
from app.services.recusas import RegistroNaoEncontradoError
from app.settings import settings
from app.utils import (
    aplicar_toast,
    eh_dono_ou_gestor,
    formatar_nome_curto,
    paginar,
    resolver_page_size,
    sanitizar_periodo,
)

_log = logging.getLogger(__name__)

_STATUS_VALIDOS = frozenset({"rascunho", "finalizado", "assinado", "cancelado", "importado"})


def _normalizar_status(raw: list[str]) -> list[str]:
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s in _STATUS_VALIDOS:
                result.append(s)
    return result


def _url_voltar_pessoa(pessoa_id: int, ret_source: str, ret_id: int, conn: sqlite3.Connection) -> str:
    if ret_source == "paciente" and ret_id:
        return f"/pacientes/{ret_id}"
    if ret_source == "atendimento" and ret_id:
        return f"/atendimento/{ret_id}"
    paciente = repo_pessoas.buscar_paciente_por_pessoa_id(pessoa_id, conn)
    if paciente:
        return f"/pacientes/{paciente['id']}"
    return f"/pessoas/{pessoa_id}"


router = APIRouter()
_templates = make_templates()

_SO_GESTAO = [Depends(papel_permitido("administrador", "colaborador"))]
_LEITURA_MODELOS = [Depends(papel_permitido("administrador", "colaborador", "profissional"))]


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
    usuario_atual_id: int = Depends(get_current_user),
    papel_atual: str = Depends(get_papel_usuario),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    status_list = _normalizar_status(status)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_documentos(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        status_tocado=status_tocado,
        usuario_id=usuario_id,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido)
    documentos = repo.listar_documentos_paginado(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        status_tocado=status_tocado,
        usuario_id=usuario_id,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "documentos/index.html",
        {
            "documentos": [dict(d) for d in documentos],
            "paginacao": paginacao,
            "q": q,
            "q_profissional": q_profissional,
            "status_selecionados": status_list,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "usuario_atual_id": usuario_atual_id,
            "papel_usuario_atual": papel_atual,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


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
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    return _templates.TemplateResponse(
        request,
        "documentos/modelos/index.html",
        {"modelos": [dict(m) for m in modelos], "paginacao": paginacao, "q": q, "tem_pj": tem_pj},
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
    tem_pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn) is not None
    return _templates.TemplateResponse(
        request,
        "partials/documentos/modelos/lista.html",
        {"modelos": [dict(m) for m in modelos], "paginacao": paginacao, "q": q, "tem_pj": tem_pj},
    )


@router.get("/modelos/novo", response_class=HTMLResponse, dependencies=_SO_GESTAO)
def get_novo_modelo(
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    return _templates.TemplateResponse(
        request,
        "documentos/modelos/form.html",
        {"tem_pj": tem_pj, "papel": papel, "ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size},
    )


@router.post("/modelos/novo", dependencies=_SO_GESTAO)
def post_novo_modelo(
    request: Request,
    titulo: str = Form(...),
    descricao: str = Form(""),
    tipos_compativeis: str = Form(""),
    conteudo: str = Form(""),
    fonte_cabecalho: Literal["auto", "pf", "pj"] = Form("auto"),
    acao: str = Form("salvar_sair"),
    ret_page: int = Form(0),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    if not tem_pj or papel != "administrador":
        fonte_cabecalho = "auto"
    try:
        modelo_id = svc.criar_modelo(titulo, descricao, tipos_compativeis, conteudo, usuario_id, conn, fonte_cabecalho)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "documentos/modelos/form.html",
            {
                "modelo": {
                    "titulo": titulo,
                    "descricao": descricao,
                    "tipos_compativeis": tipos_compativeis,
                    "conteudo": conteudo,
                    "fonte_cabecalho": fonte_cabecalho,
                },
                "tem_pj": tem_pj,
                "erro": str(e),
                "papel": papel,
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
            },
            status_code=422,
        )
    if acao == "salvar":
        qs = qs_reabrir_formulario(ret_page, ret_page_size, q=ret_q)
        return RedirectResponse(url=f"/documentos/modelos/{modelo_id}/editar?ok=1{qs}", status_code=303)
    url = url_lista_modelo("/documentos/modelos/", ret_page, ret_page_size, f"modelo-row-{modelo_id}", q=ret_q)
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
    papel: str = Depends(get_papel_usuario),
):
    modelo = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo:
        raise ErroTela("Modelo não encontrado", 404)
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    return _templates.TemplateResponse(
        request,
        "documentos/modelos/form.html",
        {
            "modelo": dict(modelo),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "tem_pj": tem_pj,
            "papel": papel,
        },
    )


@router.post("/modelos/{modelo_id}/editar", dependencies=_SO_GESTAO)
def post_editar_modelo(
    modelo_id: int,
    request: Request,
    titulo: str = Form(...),
    descricao: str = Form(""),
    tipos_compativeis: str = Form(""),
    conteudo: str = Form(""),
    fonte_cabecalho: Literal["auto", "pf", "pj"] = Form("auto"),
    acao: str = Form("salvar_sair"),
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    # Item 1.106: modelo que não existe dá 404 antes da validação (com campo vazio reabria o formulário vazio).
    if not repo.buscar_modelo_por_id(modelo_id, conn):
        raise ErroTela("Modelo não encontrado", 404)
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    if papel != "administrador":
        modelo_atual_raw = repo.buscar_modelo_por_id(modelo_id, conn)
        fonte_cabecalho = modelo_atual_raw["fonte_cabecalho"] if modelo_atual_raw else "auto"
    elif not tem_pj:
        fonte_cabecalho = "auto"
    try:
        svc.atualizar_modelo(
            modelo_id,
            titulo,
            descricao,
            tipos_compativeis,
            conteudo,
            conn,
            fonte_cabecalho,
            usuario_id=usuario_id,
        )
    except ValueError as e:
        if isinstance(e, RegistroNaoEncontradoError):
            raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
        modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
        return _templates.TemplateResponse(
            request,
            "documentos/modelos/form.html",
            {
                "modelo": {
                    **(dict(modelo_atual) if modelo_atual else {}),
                    "titulo": titulo,
                    "descricao": descricao,
                    "tipos_compativeis": tipos_compativeis,
                    "conteudo": conteudo,
                    "fonte_cabecalho": fonte_cabecalho,
                },
                "erro": str(e),
                "tem_pj": tem_pj,
                "ret_page": ret_page,
                "ret_q": ret_q,
                "ret_page_size": ret_page_size,
                "papel": papel,
            },
            status_code=422,
        )
    if acao == "salvar":
        qs = qs_reabrir_formulario(ret_page, ret_page_size, q=ret_q)
        return RedirectResponse(url=f"/documentos/modelos/{modelo_id}/editar?ok=1{qs}", status_code=303)
    url = url_lista_modelo("/documentos/modelos/", ret_page, ret_page_size, f"modelo-row-{modelo_id}", q=ret_q)
    return RedirectResponse(url=url, status_code=303)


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
        "partials/documentos/modelos/linha.html",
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
        "partials/documentos/modelos/linha.html",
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
            "titulo": "Importar Modelos de Documento",
            "voltar_url": "/documentos/modelos/",
            "url_analisar": "/documentos/modelos/importar/analisar",
            "url_confirmar": "/documentos/modelos/importar/confirmar",
            "max_mb": 2,
            "colunas": ["titulo", "descricao", "tipos_compativeis", "conteudo"],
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
    ctx = {"url_ver": "/documentos/modelos/", "label_ver": "Ver modelos"}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
        return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)
    ctx["resultado"] = svc_imp.executar(conteudo, usuario_id, conn)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.get("/modelos/{modelo_id}/conteudo-interpolado", dependencies=_LEITURA_MODELOS)
def get_conteudo_interpolado(
    modelo_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        dados = svc.interpolar_modelo(modelo_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), 404) from None
    dados["html"] = limpar_html_rico(dados["html"])
    return JSONResponse(dados)


# Profissional responsável: o id só volta quando o nome aparece na lista (regra do item 3.21).
def _contexto_novo(usuario_id: int, papel: str, conn: sqlite3.Connection, responsavel_id) -> dict:
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    profissionais = svc_prof.listar_ativos(conn) if papel != "profissional" else []
    prof = next((p for p in profissionais if str(p["usuario_id"]) == str(responsavel_id)), None)
    nome = ""
    if prof:
        nome = formatar_nome_curto(prof["nome_completo"])
        if prof["identidade"]:
            nome += f" — {prof['identidade']}"
    return {
        "tem_pj": repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None,
        "papel": papel,
        "profissionais": profissionais,
        "usuario_id_responsavel_padrao": prof["usuario_id"] if prof else "",
        "profissional_nome_inicial": nome,
    }


@router.get("/novo", response_class=HTMLResponse)
def get_novo(
    request: Request,
    pessoa_id: int = 0,
    ret_pessoa_id: int = 0,
    ret_source: str = "",
    ret_id: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    pessoa_bloqueada = bool(pessoa_id)
    pessoa_nome_bloqueada = ""
    if pessoa_bloqueada:
        pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn)
        if not pessoa:
            raise ErroTela("Pessoa não encontrada", 404)
        pessoa_nome_bloqueada = pessoa["nome_completo"]
    return _templates.TemplateResponse(
        request,
        "documentos/editor.html",
        {
            **_contexto_novo(usuario_id, papel, conn, usuario_id),
            "pessoa_bloqueada": pessoa_bloqueada,
            "pessoa_id_bloqueada": pessoa_id,
            "pessoa_nome_bloqueada": pessoa_nome_bloqueada,
            "ret_pessoa_id": ret_pessoa_id,
            "ret_source": ret_source,
            "ret_id": ret_id,
        },
    )


_FONTES_VALIDAS = frozenset({"auto", "pf", "pj"})


@router.post("/novo")
async def post_novo(
    request: Request,
    titulo: str = Form(...),
    conteudo: str = Form(""),
    pessoa_id: int | None = Form(default=None),
    tipos_compativeis: str = Form(""),
    fonte_cabecalho: Literal["auto", "pf", "pj"] = Form("auto"),
    usuario_id_responsavel: str = Form(default=""),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    if not tem_pj or papel != "administrador" or fonte_cabecalho not in _FONTES_VALIDAS:
        fonte_cabecalho = "auto"
    # Lido do formulário cru: Form() troca texto vazio por None e a conferência não rodaria.
    texto_busca = (await request.form()).get("q")
    try:
        svc_duplicidade.exigir_busca_confere(texto_busca, pessoa_id, conn)
        usuario_responsavel_id = svc_prof.resolver_usuario_responsavel(usuario_id, papel, usuario_id_responsavel, conn)
        doc_id = svc.criar_documento(
            titulo,
            conteudo,
            pessoa_id,
            tipos_compativeis,
            usuario_responsavel_id,
            conn,
            fonte_cabecalho=fonte_cabecalho,
        )
    except ValueError as e:
        descartar = str(e) in svc_duplicidade.MSGS_ESCOLHA_DESCARTADA
        pessoa = None if descartar or not pessoa_id else repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn)
        extra = {"pessoa_busca_digitada": texto_busca or ""} if descartar or not pessoa_id else {}
        return _templates.TemplateResponse(
            request,
            "documentos/editor.html",
            {
                **_contexto_novo(usuario_id, papel, conn, usuario_id_responsavel),
                "erro": str(e),
                "dados": {
                    "titulo": titulo,
                    "conteudo": conteudo,
                    "tipos_compativeis": tipos_compativeis,
                    "fonte_cabecalho": fonte_cabecalho,
                    "pessoa_id": pessoa["id"] if pessoa else "",
                    "pessoa_nome": pessoa["nome_completo"] if pessoa else "",
                },
                "pessoa_bloqueada": bool(ret_pessoa_id),
                "pessoa_id_bloqueada": pessoa["id"] if pessoa else "",
                "pessoa_nome_bloqueada": pessoa["nome_completo"] if pessoa else "",
                "ret_pessoa_id": ret_pessoa_id,
                "ret_source": ret_source,
                "ret_id": ret_id,
                **extra,
            },
            status_code=422,
        )
    url = f"/documentos/{doc_id}/editar"
    if ret_pessoa_id:
        url += f"?ret_pessoa_id={ret_pessoa_id}"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    return RedirectResponse(url=url, status_code=303)


@router.get("/buscar", response_class=HTMLResponse)
def buscar(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
    usuario_atual_id: int = Depends(get_current_user),
    papel_atual: str = Depends(get_papel_usuario),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    status_list = _normalizar_status(status)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_documentos(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        status_tocado=status_tocado,
        usuario_id=usuario_id,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    documentos = repo.listar_documentos_paginado(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        status_tocado=status_tocado,
        usuario_id=usuario_id,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/documentos/lista.html",
        {
            "documentos": [dict(d) for d in documentos],
            "paginacao": paginacao,
            "q": q,
            "q_profissional": q_profissional,
            "status_selecionados": status_list,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "usuario_atual_id": usuario_atual_id,
            "papel_usuario_atual": papel_atual,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/pessoa/{pessoa_id}", response_class=HTMLResponse, dependencies=[Depends(recusar_pessoa_mesclada)])
def gateway_pessoa(
    pessoa_id: int,
    request: Request,
    q: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    ret_source: str = "",
    ret_id: int = 0,
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
    usuario_atual_id: int = Depends(get_current_user),
    papel_atual: str = Depends(get_papel_usuario),
):
    pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ErroTela("Pessoa não encontrada", 404)
    if repo.contar_documentos(conn, pessoa_id=pessoa_id, usuario_id=usuario_id) == 0:
        return RedirectResponse(
            url=f"/documentos/novo?pessoa_id={pessoa_id}&ret_pessoa_id={pessoa_id}",
            status_code=303,
        )
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    status_list = _normalizar_status(status)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_documentos(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
        incluir_nome_pessoa=False,
        usuario_id=usuario_id,
    )
    paginacao = paginar(total, page, page_size_resolvido)
    documentos = repo.listar_documentos_paginado(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
        incluir_nome_pessoa=False,
        usuario_id=usuario_id,
    )
    resposta = _templates.TemplateResponse(
        request,
        "documentos/lista_pessoa.html",
        {
            "pessoa": dict(pessoa),
            "pessoa_id": pessoa_id,
            "documentos": [dict(d) for d in documentos],
            "paginacao": paginacao,
            "q": q,
            "status_selecionados": status_list,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "url_voltar": _url_voltar_pessoa(pessoa_id, ret_source, ret_id, conn),
            "ret_source": ret_source,
            "ret_id": ret_id,
            "usuario_atual_id": usuario_atual_id,
            "papel_usuario_atual": papel_atual,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/pessoa/{pessoa_id}/buscar", response_class=HTMLResponse, dependencies=[Depends(recusar_pessoa_mesclada)])
def gateway_pessoa_buscar(
    pessoa_id: int,
    request: Request,
    q: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    ret_source: str = "",
    ret_id: int = 0,
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
    usuario_atual_id: int = Depends(get_current_user),
    papel_atual: str = Depends(get_papel_usuario),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    status_list = _normalizar_status(status)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_documentos(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
        incluir_nome_pessoa=False,
        usuario_id=usuario_id,
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    documentos = repo.listar_documentos_paginado(
        conn,
        q or None,
        status_list or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
        incluir_nome_pessoa=False,
        usuario_id=usuario_id,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/documentos/lista_pessoa.html",
        {
            "documentos": [dict(d) for d in documentos],
            "paginacao": paginacao,
            "pessoa_id": pessoa_id,
            "q": q,
            "status_selecionados": status_list,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "ret_source": ret_source,
            "ret_id": ret_id,
            "usuario_atual_id": usuario_atual_id,
            "papel_usuario_atual": papel_atual,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/{documento_id}", response_class=HTMLResponse)
def visualizar(
    documento_id: int,
    request: Request,
    ret_page: int = 1,
    ret_pessoa_id: int = 0,
    ret_source: str = "",
    ret_id: int = 0,
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not svc.pode_ler_documento(doc, usuario_id, papel, conn):
        raise ErroTela("Acesso negado", 403)
    tem_certificado = repo_cert.tem_certificado_ativo(usuario_id, conn)
    certificado_vencido = tem_certificado and svc_cert.ativo_vencido(usuario_id, conn)
    caminho_icp = svc_icp.obter_caminho_icp(documento_id, conn)
    arquivos_envio = None
    finalidades_wapp = []
    if doc["status"] in ("finalizado", "assinado"):
        arquivos_envio = svc.arquivos_para_envio(documento_id, conn)
        for finalidade in ("envio_documento", "envio_documento_aceite"):
            row = repo_msg.buscar_template_por_finalidade(finalidade, conn)
            if row:
                finalidades_wapp.append({"finalidade": finalidade, "template_nome": row["nome"]})
    aceite_documento = repo_aceites.buscar_mais_recente(documento_id, conn)
    envio_aceite = repo_aceites.buscar_ultimo_envio_aceite(documento_id, conn)
    envio_simples = repo_aceites.buscar_ultimo_envio_documento(documento_id, conn)
    return _templates.TemplateResponse(
        request,
        "documentos/visualizar.html",
        {
            "documento": dict(doc),
            "tem_certificado": tem_certificado,
            "certificado_vencido": certificado_vencido,
            "tem_assinatura_icp": caminho_icp is not None,
            "arquivos_envio": arquivos_envio,
            "finalidades_wapp": finalidades_wapp,
            "aceite_documento": dict(aceite_documento) if aceite_documento else None,
            "envio_aceite": dict(envio_aceite) if envio_aceite else None,
            "envio_simples": dict(envio_simples) if envio_simples else None,
            "ret_page": ret_page,
            "ret_pessoa_id": ret_pessoa_id,
            "ret_source": ret_source,
            "ret_id": ret_id,
            "ret_page_size": ret_page_size,
            "is_owner": doc["usuario_id"] == usuario_id,
            "pode_editar": eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel),
            "papel": papel,
        },
    )


@router.get("/{documento_id}/imprimir")
async def imprimir(
    documento_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not svc.pode_ler_documento(doc, usuario_id, papel, conn):
        raise ErroTela("Acesso negado", 403)
    if doc["status"] not in {"finalizado", "assinado"}:
        raise ErroTela("Apenas documentos finalizados ou assinados podem ser impressos", 403)
    try:
        inicio = time.perf_counter()
        caminho = await run_in_threadpool(svc_pdf.gerar_pdf, documento_id, usuario_id, conn, papel)
    except Exception as exc:
        _log.error("Falha ao gerar PDF doc_id=%s: %s", documento_id, type(exc).__name__)
        raise ErroTela("Erro ao gerar o PDF. Tente de novo; se continuar, avise o suporte.", 500) from None
    duracao_ms = round((time.perf_counter() - inicio) * 1000)
    numero = doc["numero_documento"] or str(documento_id)
    filename = f"doc_{numero.replace('/', '-')}.pdf"
    _log.info(
        "Impressão gerada: doc_id=%s usuario=%s arquivo=%s duration_ms=%s",
        documento_id,
        usuario_id,
        caminho.name,
        duracao_ms,
    )
    return FileResponse(
        path=str(caminho),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "private, no-store"},
    )


@router.post("/{documento_id}/assinar-icp")
async def assinar_icp(
    documento_id: int,
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if doc["usuario_id"] != usuario_id:
        raise ErroTela("Acesso negado", 403)
    # Clique repetido: o 1º envio já assinou (status 'assinado'); volta com sucesso em vez do 403.
    if doc["status"] != "finalizado" and not svc_icp.obter_caminho_icp(documento_id, conn):
        raise ErroTela("Apenas documentos finalizados podem receber assinatura ICP-Brasil", 403)
    retorno = ""
    if ret_pessoa_id:
        retorno = f"&ret_page={ret_page}&ret_page_size={ret_page_size}&ret_pessoa_id={ret_pessoa_id}"
        if ret_source:
            retorno += f"&ret_source={ret_source}&ret_id={ret_id}"
    try:
        inicio = time.perf_counter()
        await svc_icp.assinar_icp(documento_id, usuario_id, conn)
    except ValueError as exc:
        _log.warning("Assinatura ICP recusada doc_id=%s: %s", documento_id, type(exc).__name__)
        return RedirectResponse(url=f"/documentos/{documento_id}?icp=erro{retorno}", status_code=303)
    except Exception as exc:
        # Item 19.157: o erro do pyHanko pode trazer dados do certificado; o log leva só o tipo.
        _log.error("Falha na assinatura ICP doc_id=%s: %s", documento_id, type(exc).__name__)
        return RedirectResponse(url=f"/documentos/{documento_id}?icp=falha{retorno}", status_code=303)
    duracao_ms = round((time.perf_counter() - inicio) * 1000)
    _log.info("Assinatura ICP concluída: doc_id=%s usuario=%s duration_ms=%s", documento_id, usuario_id, duracao_ms)
    return RedirectResponse(url=f"/documentos/{documento_id}?ok=icp{retorno}", status_code=303)


@router.get("/{documento_id}/download-icp")
def download_icp(
    documento_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not svc.pode_ler_documento(doc, usuario_id, papel, conn):
        raise ErroTela("Acesso negado", 403)
    if doc["status"] == "cancelado":
        raise ErroTela("Documento cancelado — download indisponível", 409)
    caminho = svc_icp.obter_caminho_icp(documento_id, conn)
    if not caminho:
        raise ErroTela("Assinatura ICP não encontrada", 404)
    numero = doc["numero_documento"] or str(documento_id)
    filename = f"doc_{numero.replace('/', '-')}_icp.pdf"
    _log.info("Download ICP: doc_id=%s usuario=%s", documento_id, usuario_id)
    return FileResponse(
        path=str(caminho),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "private, no-store"},
    )


def _autorizado_por_sessao(doc: dict, usuario_id: int | None, conn: sqlite3.Connection) -> bool:
    if usuario_id is None:
        return False
    papel = _papel_por_id(usuario_id, conn)
    return eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel)


def _hash_confere(doc: dict, hash_recebido: str) -> bool:
    if doc["status"] != "assinado":
        return False
    esperado = doc["hash_assinatura"] or ""
    return bool(hash_recebido) and bool(esperado) and secrets.compare_digest(hash_recebido, esperado)


@router.get("/{documento_id}/baixar-icp")
def baixar_icp(
    documento_id: int,
    hash: str = "",
    usuario_id: int | None = Depends(get_current_user_opcional),
    conn: sqlite3.Connection = Depends(get_db),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not _autorizado_por_sessao(doc, usuario_id, conn) and not _hash_confere(doc, hash):
        raise ErroTela("Documento não encontrado", 404)
    if doc["status"] == "cancelado":
        raise ErroTela("Documento cancelado — download indisponível", 409)
    caminho = svc_icp.obter_caminho_icp(documento_id, conn)
    if not caminho:
        raise ErroTela("Assinatura ICP não encontrada", 404)
    numero = doc["numero_documento"] or str(documento_id)
    filename = f"doc_{numero.replace('/', '-')}_icp.pdf"
    _log.info("Download forçado ICP: doc_id=%s usuario=%s", documento_id, usuario_id)
    return FileResponse(
        path=str(caminho),
        filename=filename,
        media_type="application/pdf",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/{documento_id}/verificar", response_class=HTMLResponse)
def verificar(
    documento_id: int,
    request: Request,
    hash: str = "",
    usuario_id: int | None = Depends(get_current_user_opcional),
    conn: sqlite3.Connection = Depends(get_db),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    autorizado_sessao = _autorizado_por_sessao(doc, usuario_id, conn)
    autenticidade: bool | None = None
    if hash and doc["hash_assinatura"] and doc["status"] == "assinado":
        autenticidade = secrets.compare_digest(hash, doc["hash_assinatura"])
    if not autorizado_sessao and not autenticidade:
        raise ErroTela("Documento não encontrado", 404)
    caminho_icp = svc_icp.obter_caminho_icp(documento_id, conn)
    icp_info = svc_icp.ler_info_assinatura_icp(caminho_icp) if caminho_icp else None
    return _templates.TemplateResponse(
        request,
        "documentos/verificar.html",
        {
            "documento": dict(doc),
            "autenticidade": autenticidade,
            "hash_fornecido": hash,
            "icp_info": icp_info,
            "usuario_logado": autorizado_sessao,
        },
    )


@router.get("/{documento_id}/validar-qr/{hash}")
def validar_qr(
    documento_id: int,
    hash: str,
    formato: str = Query(default="", alias="_format"),
    secret_code: str = Query(default="", alias="_secretCode"),
    usuario_id: int | None = Depends(get_current_user_opcional),
    conn: sqlite3.Connection = Depends(get_db),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not _autorizado_por_sessao(doc, usuario_id, conn) and not _hash_confere(doc, hash):
        raise ErroTela("Documento não encontrado", 404)

    eh_formato_iti = formato.replace(" ", "+") == "application/validador-iti+json"

    # D2: cancelado é 404 nas duas branches (não introduz status fora do protocolo ITI)
    if doc["status"] == "cancelado":
        raise ErroTela("Documento não encontrado", 404)

    if eh_formato_iti:
        codigo_esperado = doc["codigo_verificacao_qr"] or ""
        codigo_confere = (
            bool(secret_code) and bool(codigo_esperado) and secrets.compare_digest(secret_code, codigo_esperado)
        )
        if not codigo_confere:
            return JSONResponse({"error": "Not Authorized"}, status_code=401)
        base_url = settings.public_base_url.rstrip("/") or f"http://{settings.host}:{settings.port}"
        url_arquivo = f"{base_url}/documentos/{documento_id}/baixar-icp?hash={hash}"
        return JSONResponse(
            {
                "version": "1.0.0",
                "prescription": {"signatureFiles": [{"url": url_arquivo}]},
            }
        )

    # Sem _format: espelha /baixar-icp (D4) — não é o método principal, apenas tolerância
    caminho = svc_icp.obter_caminho_icp(documento_id, conn)
    if not caminho:
        raise ErroTela("Assinatura ICP não encontrada", 404)
    numero = doc["numero_documento"] or str(documento_id)
    filename = f"doc_{numero.replace('/', '-')}_icp.pdf"
    _log.info("Validação QR/ITI (fallback arquivo): doc_id=%s usuario=%s", documento_id, usuario_id)
    return FileResponse(
        path=str(caminho),
        filename=filename,
        media_type="application/pdf",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/{documento_id}/finalizar", response_class=HTMLResponse)
def get_finalizar(
    documento_id: int,
    request: Request,
    ret_page: int = 1,
    ret_pessoa_id: int = 0,
    ret_source: str = "",
    ret_id: int = 0,
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise ErroTela("Acesso negado", 403)
    if doc["status"] != "rascunho" or doc["importado"]:
        url = f"/documentos/{documento_id}"
        if ret_pessoa_id:
            url += f"?ret_pessoa_id={ret_pessoa_id}"
            if ret_source:
                url += f"&ret_source={ret_source}&ret_id={ret_id}"
        return RedirectResponse(url=url, status_code=303)
    return _templates.TemplateResponse(
        request,
        "documentos/visualizar.html",
        {
            "documento": dict(doc),
            "tem_certificado": False,
            "tem_assinatura_icp": False,
            "ret_page": ret_page,
            "ret_pessoa_id": ret_pessoa_id,
            "ret_source": ret_source,
            "ret_id": ret_id,
            "ret_page_size": ret_page_size,
            "is_owner": doc["usuario_id"] == usuario_id,
            "pode_editar": eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel),
            "papel": papel,
        },
    )


@router.get("/{documento_id}/editar", response_class=HTMLResponse)
def get_editar(
    documento_id: int,
    request: Request,
    ret_page: int = 1,
    ret_pessoa_id: int = 0,
    ret_source: str = "",
    ret_id: int = 0,
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise ErroTela("Acesso negado", 403)
    if doc["status"] != "rascunho" or doc["importado"]:
        return RedirectResponse(url=f"/documentos/{documento_id}", status_code=303)
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    return _templates.TemplateResponse(
        request,
        "documentos/editor.html",
        {
            "documento": dict(doc),
            "is_owner": doc["usuario_id"] == usuario_id,
            "ret_page": ret_page,
            "tem_pj": tem_pj,
            "papel": papel,
            "pessoa_bloqueada": bool(ret_pessoa_id),
            "ret_pessoa_id": ret_pessoa_id,
            "ret_source": ret_source,
            "ret_id": ret_id,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/{documento_id}/editar")
async def post_editar(
    documento_id: int,
    request: Request,
    titulo: str = Form(...),
    conteudo: str = Form(""),
    pessoa_id: int | None = Form(default=None),
    tipos_compativeis: str = Form(""),
    fonte_cabecalho: Literal["auto", "pf", "pj"] = Form("auto"),
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    # Item 1.103: recusa de acesso não é erro de formulário; não reabre o editor com os dados do dono.
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise ErroTela("Acesso negado", 403)
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    tem_pj = repo_pj.buscar_ativa_por_usuario(admin_id or usuario_id, conn) is not None
    if papel != "administrador":
        fonte_cabecalho_param: str | None = None
    elif not tem_pj:
        fonte_cabecalho_param = "auto"
    else:
        fonte_cabecalho_param = fonte_cabecalho
    # Lido do formulário cru: Form() troca texto vazio por None e a conferência não rodaria.
    texto_busca = (await request.form()).get("q")
    try:
        svc_duplicidade.exigir_busca_confere(texto_busca, pessoa_id, conn)
        svc.atualizar(
            documento_id,
            titulo,
            conteudo,
            pessoa_id,
            tipos_compativeis,
            usuario_id,
            conn,
            fonte_cabecalho=fonte_cabecalho_param,
            papel=papel,
        )
    except ValueError as e:
        extra = {}
        if str(e) in svc_duplicidade.MSGS_ESCOLHA_DESCARTADA:
            pessoa_id = None
        if pessoa_id is None:
            extra["pessoa_busca_digitada"] = texto_busca or ""
        doc = repo.buscar_por_id(documento_id, conn)
        documento_erro = {}
        if doc:
            documento_erro = {
                **dict(doc),
                "titulo": titulo,
                "conteudo": conteudo,
                "pessoa_id": pessoa_id,
                "tipos_compativeis": tipos_compativeis,
            }
            if fonte_cabecalho_param is not None:
                documento_erro["fonte_cabecalho"] = fonte_cabecalho_param
            if pessoa_id != doc["pessoa_id"]:
                pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn) if pessoa_id else None
                documento_erro["pessoa_nome"] = pessoa["nome_completo"] if pessoa else ""
        return _templates.TemplateResponse(
            request,
            "documentos/editor.html",
            {
                "documento": documento_erro,
                "is_owner": bool(doc) and doc["usuario_id"] == usuario_id,
                "erro": str(e),
                "ret_page": ret_page,
                "tem_pj": tem_pj,
                "papel": papel,
                "pessoa_bloqueada": bool(ret_pessoa_id),
                "ret_pessoa_id": ret_pessoa_id,
                "ret_source": ret_source,
                "ret_id": ret_id,
                "ret_page_size": ret_page_size,
                **extra,
            },
            status_code=422,
        )
    url = f"/documentos/{documento_id}?ok=1&ret_page={ret_page}&ret_page_size={ret_page_size}"
    if ret_pessoa_id:
        url += f"&ret_pessoa_id={ret_pessoa_id}"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    return RedirectResponse(url=url, status_code=303)


@router.post("/{documento_id}/finalizar")
async def post_finalizar(
    documento_id: int,
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.finalizar(documento_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    try:
        await run_in_threadpool(svc_pdf.gerar_pdf, documento_id, usuario_id, conn)
    except Exception as exc:
        _log.warning("PDF não gerado após finalização doc_id=%s: %s", documento_id, type(exc).__name__)
    url = f"/documentos/{documento_id}?ok=1&ret_page={ret_page}&ret_page_size={ret_page_size}"
    if ret_pessoa_id:
        url += f"&ret_pessoa_id={ret_pessoa_id}"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    return JSONResponse({"ok": True}, headers={"HX-Redirect": url})


@router.post("/{documento_id}/reabrir")
def reabrir(
    documento_id: int,
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    try:
        svc.reabrir(documento_id, usuario_id, conn, papel)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    if ret_pessoa_id:
        url = f"/documentos/pessoa/{ret_pessoa_id}?ok=1"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    else:
        _qs_ps = resolver_page_size(ret_page_size)
        url = f"/documentos/?ok=1&page={ret_page}&page_size={_qs_ps}&_anchor=doc-row-{documento_id}"
    return JSONResponse({"ok": True}, headers={"HX-Redirect": url})


@router.post("/{documento_id}/remover")
def remover(
    documento_id: int,
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    try:
        svc.remover(documento_id, usuario_id, conn, papel)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    if ret_pessoa_id:
        url = f"/documentos/pessoa/{ret_pessoa_id}?ok=1"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    else:
        _qs_ps = resolver_page_size(ret_page_size)
        url = f"/documentos/?ok=1&page={ret_page}&page_size={_qs_ps}&_anchor=doc-row-{documento_id}"
    return JSONResponse({"ok": True}, headers={"HX-Redirect": url})


@router.post("/{documento_id}/cancelar")
def cancelar(
    documento_id: int,
    ret_page: int = Form(1),
    ret_pessoa_id: int = Form(default=0),
    ret_source: str = Form(default=""),
    ret_id: int = Form(default=0),
    ret_page_size: int = Form(default=0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    try:
        svc.cancelar(documento_id, usuario_id, conn, papel)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    if ret_pessoa_id:
        url = f"/documentos/pessoa/{ret_pessoa_id}?ok=1"
        if ret_source:
            url += f"&ret_source={ret_source}&ret_id={ret_id}"
    else:
        _qs_ps = resolver_page_size(ret_page_size)
        url = f"/documentos/?ok=1&page={ret_page}&page_size={_qs_ps}&_anchor=doc-row-{documento_id}"
    return JSONResponse({"ok": True}, headers={"HX-Redirect": url})


@router.post("/{documento_id}/enviar-whatsapp")
def enviar_whatsapp(
    documento_id: int,
    arquivo_id: int = Form(...),
    finalidade: str = Form(...),
    agendado_para: str = Form(""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    # Item 1.106: documento que não existe ou de outro profissional dá 404/403, não erro de formulário.
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ErroTela("Documento não encontrado", 404)
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise ErroTela("Acesso negado", 403)
    try:
        agendado = svc_mensageria.hora_do_envio(agendado_para)
        svc_mensageria.criar_envio_documento(
            documento_id,
            arquivo_id,
            finalidade,
            agendado,
            usuario_id,
            conn,
            papel=papel,
        )
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"ok": True, "programada": agendado is not None})
