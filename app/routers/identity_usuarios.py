import sqlite3
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import get_current_user, get_db, get_papel_usuario, papel_permitido
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.marca import nome_sistema
from app.repositories import identity as repo
from app.repositories import pessoas as repo_pessoas
from app.routers._importacao import analisar_upload
from app.services import auditoria as svc_auditoria
from app.services import identity_usuarios as svc
from app.services import pessoas_duplicidade as svc_duplicidade
from app.services import profissionais_importacao as svc_imp
from app.services import profissional as svc_prof
from app.settings import settings
from app.utils import aplicar_toast, paginar, query_int_opcional, resolver_page_size, sanitizar_periodo

router = APIRouter(dependencies=[Depends(papel_permitido("administrador", "colaborador"))])
_templates = make_templates()

_MENSAGEM_CONVITE = (
    "Olá! O administrador da sua clínica convidou você para criar seu acesso no {nome}. "
    "Como o acesso é restrito e exclusivo para membros da equipe, clique no link "
    "abaixo para concluir o seu cadastro, definir sua senha e "
    "começar a utilizar o sistema. Seja bem-vindo(a)!\n\n{link}"
)
_ROTULO_JA_CADASTRADOS = "Já cadastrados (sem mudança)"
_ORIENTACAO_IMPORTACAO = (
    "O cpf pode ficar vazio. "
    "Cada profissional entra como usuário ativo, com papel profissional e sem senha; nenhuma mensagem é enviada. "
    "O acesso sai depois pelo botão “Enviar código de verificação” na tela do usuário."
)


def _ctx_lista(
    conn: sqlite3.Connection,
    q: str,
    page: int,
    page_size: int | None,
    viewer_id: int,
    viewer_papel: str,
    primeiro_registro: int | None = None,
) -> dict:
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar(conn, busca=busca)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    usuarios = svc.listar(conn, busca=busca, offset=paginacao["offset"], limit=page_size_resolvido)
    return {
        "usuarios": usuarios,
        "paginacao": paginacao,
        "q": q,
        "viewer_id": viewer_id,
        "viewer_papel": viewer_papel,
    }


def _montar_link_convite(request: Request, token: str) -> str:
    esquema = "https" if settings.secure_cookies else request.url.scheme
    return f"{esquema}://{request.url.netloc}/identity/aceitar-convite/{token}"


def _ctx_convites(
    request: Request,
    conn: sqlite3.Connection,
    form_email: str = "",
    form_papel: str = "",
    form_telefone: str = "",
    form_q: str = "",
    form_pessoa_id: int | None = None,
) -> dict:
    form_pessoa = repo_pessoas.buscar_pessoa_por_id(form_pessoa_id, conn) if form_pessoa_id else None
    convites = svc.listar_convites_pendentes(conn)
    for c in convites:
        link = _montar_link_convite(request, c["token"])
        c["link"] = link
        c["mensagem"] = _MENSAGEM_CONVITE.format(nome=nome_sistema(), link=link)
    return {
        "convites": convites,
        "form_email": form_email,
        "form_papel": form_papel,
        "form_telefone": form_telefone,
        "form_q": form_q,
        "form_pessoa": dict(form_pessoa) if form_pessoa else None,
        "wapp_convite_disponivel": svc.template_convite_disponivel(conn),
    }


@router.get("/", response_class=HTMLResponse)
def lista(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    return _templates.TemplateResponse(
        request, "identity/usuarios/index.html", _ctx_lista(conn, q, page, page_size, usuario_id, papel)
    )


@router.get("/buscar", response_class=HTMLResponse)
def buscar(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    return _templates.TemplateResponse(
        request,
        "partials/identity/usuarios/lista.html",
        _ctx_lista(conn, q, page, page_size, usuario_id, papel, primeiro_registro),
    )


@router.get("/convites", response_class=HTMLResponse)
def get_convites(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(request, "identity/usuarios/convites.html", _ctx_convites(request, conn))


@router.get("/importar", response_class=HTMLResponse, dependencies=[Depends(papel_permitido("administrador"))])
def get_importar(request: Request):
    return _templates.TemplateResponse(
        request,
        "importacao/pagina.html",
        {
            "titulo": "Importar Profissionais",
            "voltar_url": "/identity/usuarios/",
            "url_analisar": "/identity/usuarios/importar/analisar",
            "url_confirmar": "/identity/usuarios/importar/confirmar",
            "max_mb": 2,
            "colunas": svc_imp.COLUNAS,
            "orientacao": _ORIENTACAO_IMPORTACAO,
        },
    )


@router.post(
    "/importar/analisar", response_class=HTMLResponse, dependencies=[Depends(papel_permitido("administrador"))]
)
async def post_importar_analisar(
    request: Request,
    arquivo: UploadFile = File(...),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = await analisar_upload(arquivo, conn, svc_imp.validar_arquivo, svc_imp.analisar_para_preview)
    ctx["rotulo_atualizados"] = _ROTULO_JA_CADASTRADOS
    return _templates.TemplateResponse(request, "partials/importacao/preview.html", ctx)


@router.post(
    "/importar/confirmar", response_class=HTMLResponse, dependencies=[Depends(papel_permitido("administrador"))]
)
async def post_importar_confirmar(
    request: Request,
    arquivo: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await arquivo.read()
    ctx = {"url_ver": "/identity/usuarios/", "label_ver": "Ver usuários", "rotulo_atualizados": _ROTULO_JA_CADASTRADOS}
    erro = svc_imp.validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        ctx["resultado"] = svc_imp.ResultadoImportacao(ok=False, motivo=erro)
    else:
        ctx["resultado"] = svc_imp.executar(conteudo, conn, usuario_id)
    return _templates.TemplateResponse(request, "partials/importacao/resultado.html", ctx)


@router.post("/convite")
def post_convite(
    request: Request,
    email: str = Form(...),
    papel: Literal["profissional", "colaborador"] = Form(...),
    telefone: str = Form(""),
    pessoa_id: str = Form(""),
    q: str = Form(""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pessoa_escolhida = query_int_opcional(pessoa_id)
    try:
        if pessoa_escolhida is not None:
            pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_escolhida, conn)
            if not pessoa or not svc_duplicidade.busca_confere_com_pessoa(q, pessoa["nome_completo"]):
                pessoa_escolhida = None
                raise ValueError(svc_duplicidade.MSG_BUSCA_NAO_CONFERE)
        svc.convidar(email, papel, usuario_id, conn, telefone=telefone or None, pessoa_id=pessoa_escolhida)
    except ValueError as e:
        ctx = _ctx_convites(
            request,
            conn,
            form_email=email,
            form_papel=papel,
            form_telefone=telefone,
            form_q=q,
            form_pessoa_id=pessoa_escolhida,
        )
        ctx["erro"] = str(e)
        return _templates.TemplateResponse(request, "identity/usuarios/convites.html", ctx, status_code=422)
    return RedirectResponse(url="/identity/usuarios/convites?ok=1", status_code=303)


@router.post("/convites/{convite_id}/revogar")
def post_revogar_convite(
    convite_id: int,
    viewer_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: convite que não existe não volta para a lista com ?erro=.
    if not repo.buscar_convite_por_id(convite_id, conn):
        raise ErroTela("Convite não encontrado.", 404)
    try:
        svc.revogar_convite(convite_id, viewer_id, conn)
    except ValueError as e:
        return RedirectResponse(url=f"/identity/usuarios/convites?erro={quote(str(e))}", status_code=303)
    return RedirectResponse(url="/identity/usuarios/convites?ok=1", status_code=303)


@router.post("/convites/{convite_id}/enviar-whatsapp")
def post_enviar_convite_whatsapp(
    convite_id: int,
    ator_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.enviar_convite_whatsapp(convite_id, ator_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"enviado": True})


# ── Auditoria (somente leitura, restrito a administrador) ─────────────────────
# Rotas estáticas — precisam vir antes de "/{usuario_id}" (GET) para não serem
# capturadas pelo path param dinâmico do handler de detalhes.

_ENTIDADES_AUDITORIA = [
    "usuarios",
    "convites_usuario",
    "usuario_horarios",
    "pessoas",
    "pacientes",
    "paciente_responsaveis",
    "pessoas_juridicas",
    "prontuarios",
    "prontuario_modelos",
    "agendamentos",
    "agendamento_anexos",
    "calendario",
    "documentos",
    "documento_modelos",
    "documentos_arquivos",
    "certificados_icp",
    "servicos",
    "profissional",
    "implantacao_lotes",
    "implantacao_descartes",
    "usuario_whatsapp_config",
    "wapp_optin",
    "wapp_templates",
]
_ACOES_AUDITORIA = ["CREATE", "UPDATE", "DELETE", "SOFT_DELETE"]
_ORIGENS_AUDITORIA = ["ui", "importacao", "webhook", "sistema"]


def _filtros_auditoria_query(
    usuario_id_filtro: str, entidade: str, acao: str, origem: str, data_inicio: str, data_fim: str
) -> dict:
    return {
        "usuario_id": query_int_opcional(usuario_id_filtro),
        "entidade": entidade or None,
        "acao": acao or None,
        "origem": origem or None,
        "data_inicio": data_inicio or None,
        "data_fim": data_fim or None,
    }


def _ctx_auditoria(
    conn: sqlite3.Connection,
    filtros: dict,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    resultado = svc_auditoria.listar_auditoria(
        filtros, conn, page, por_pagina=resolver_page_size(page_size), primeiro_registro=primeiro_registro
    )
    usuario_filtrado = (
        repo.buscar_usuario_com_papel_por_id(filtros["usuario_id"], conn) if filtros.get("usuario_id") else None
    )
    return {
        "registros": resultado["registros"],
        "paginacao": resultado["paginacao"],
        "entidades": _ENTIDADES_AUDITORIA,
        "acoes": _ACOES_AUDITORIA,
        "origens": _ORIGENS_AUDITORIA,
        "f_usuario_id": filtros.get("usuario_id") or "",
        "f_usuario_nome": usuario_filtrado["nome_completo"] if usuario_filtrado else "",
        "f_entidade": filtros.get("entidade") or "",
        "f_acao": filtros.get("acao") or "",
        "f_origem": filtros.get("origem") or "",
        "f_data_inicio": filtros.get("data_inicio") or "",
        "f_data_fim": filtros.get("data_fim") or "",
    }


@router.get(
    "/auditoria",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def auditoria_index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id_filtro: str = "",
    entidade: str = "",
    acao: str = "",
    origem: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    filtros = _filtros_auditoria_query(usuario_id_filtro, entidade, acao, origem, data_inicio, data_fim)
    resposta = _templates.TemplateResponse(
        request, "identity/auditoria/index.html", _ctx_auditoria(conn, filtros, page, page_size)
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/auditoria/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def auditoria_buscar(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id_filtro: str = "",
    entidade: str = "",
    acao: str = "",
    origem: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    filtros = _filtros_auditoria_query(usuario_id_filtro, entidade, acao, origem, data_inicio, data_fim)
    resposta = _templates.TemplateResponse(
        request,
        "partials/identity/auditoria/lista.html",
        _ctx_auditoria(conn, filtros, page, page_size, primeiro_registro),
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/auditoria/buscar-usuario",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def auditoria_buscar_usuario(
    request: Request,
    q: str = Query(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    usuarios = svc.listar(conn, busca=q) if len(q.strip()) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/identity/auditoria/usuario_resultados.html",
        {"usuarios": usuarios},
    )


@router.post("/{usuario_id}/ativar", response_class=HTMLResponse)
def post_ativar(
    usuario_id: int,
    request: Request,
    viewer_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    viewer_papel: str = Depends(get_papel_usuario),
):
    erro = None
    try:
        svc.ativar(usuario_id, viewer_id, conn)
    except ValueError as e:
        erro = str(e)
    row = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not row:
        raise ErroTela("Usuário não encontrado.", 404)
    response = _templates.TemplateResponse(
        request,
        "partials/identity/usuarios/linha.html",
        {"u": dict(row), "viewer_id": viewer_id, "viewer_papel": viewer_papel},
    )
    if erro:
        aplicar_toast(response, erro=erro)
    return response


@router.post("/{usuario_id}/desativar", response_class=HTMLResponse)
def post_desativar(
    usuario_id: int,
    request: Request,
    viewer_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    viewer_papel: str = Depends(get_papel_usuario),
):
    erro = None
    try:
        svc.desativar(usuario_id, viewer_id, conn)
    except ValueError as e:
        erro = str(e)
    row = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not row:
        raise ErroTela("Usuário não encontrado.", 404)
    response = _templates.TemplateResponse(
        request,
        "partials/identity/usuarios/linha.html",
        {"u": dict(row), "viewer_id": viewer_id, "viewer_papel": viewer_papel},
    )
    if erro:
        aplicar_toast(response, erro=erro)
    return response


@router.get(
    "/{usuario_id}/transferir-administrador",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_transferir_administrador(
    usuario_id: int,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    alvo = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not alvo:
        raise ErroTela("Usuário não encontrado", 404)
    return _templates.TemplateResponse(request, "identity/usuarios/transferir_administrador.html", {"alvo": dict(alvo)})


@router.post(
    "/{usuario_id}/transferir-administrador",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_transferir_administrador(
    usuario_id: int,
    request: Request,
    atual_usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: destino que não existe dá 404, como a abertura da confirmação.
    if not repo.buscar_usuario_com_papel_por_id(usuario_id, conn):
        raise ErroTela("Usuário não encontrado", 404)
    try:
        svc.transferir_administrador(atual_usuario_id, usuario_id, conn)
    except ValueError as e:
        alvo = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/usuarios/transferir_administrador.html",
            {"alvo": dict(alvo) if alvo else {"id": usuario_id}, "erro": str(e)},
            status_code=422,
        )
    return RedirectResponse(url="/identity/usuarios/?ok=1", status_code=303)


_PAPEL_OPOSTO = {"profissional": "colaborador", "colaborador": "profissional"}


@router.get(
    "/{usuario_id}/trocar-papel",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_trocar_papel(
    usuario_id: int,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    alvo = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not alvo:
        raise ErroTela("Usuário não encontrado", 404)
    if alvo["papel"] not in _PAPEL_OPOSTO:
        raise ErroTela("O papel do administrador só muda pela transferência de administrador.", 400)
    return _templates.TemplateResponse(
        request,
        "identity/usuarios/trocar_papel.html",
        {"alvo": dict(alvo), "novo_papel": _PAPEL_OPOSTO[alvo["papel"]]},
    )


@router.post(
    "/{usuario_id}/trocar-papel",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_trocar_papel(
    usuario_id: int,
    request: Request,
    papel: str = Form(default=""),
    ator_usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: as recusas da abertura da tela, sem reabri-la com os dados do administrador.
    alvo = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not alvo:
        raise ErroTela("Usuário não encontrado", 404)
    if alvo["papel"] not in _PAPEL_OPOSTO:
        raise ErroTela("O papel do administrador só muda pela transferência de administrador.", 400)
    try:
        svc.alterar_papel(usuario_id, papel, ator_usuario_id, conn)
    except ValueError as e:
        alvo = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/usuarios/trocar_papel.html",
            {"alvo": dict(alvo) if alvo else {"id": usuario_id}, "novo_papel": papel, "erro": str(e)},
            status_code=422,
        )
    return RedirectResponse(url=f"/identity/usuarios/{usuario_id}?ok=papel", status_code=303)


# ── Dados profissionais de terceiros ──────────────────────────────────────────


@router.get("/{usuario_id}/profissional", response_class=HTMLResponse)
def get_profissional_terceiro(
    usuario_id: int,
    request: Request,
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ErroTela("Usuário não encontrado", 404)
    profissional = svc_prof.buscar(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/usuarios/profissional_editar.html",
        {"usuario": dict(usuario), "profissional": profissional, "papel": papel},
    )


@router.post("/{usuario_id}/profissional")
def post_profissional_terceiro(
    usuario_id: int,
    request: Request,
    ocupacao: str = Form(default=""),
    especialidade: str = Form(default=""),
    identidade: str = Form(default=""),
    percentual_comissao: str = Form(default=""),
    papel: str = Depends(get_papel_usuario),
    ator_usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ErroTela("Usuário não encontrado", 404)
    dados = {"ocupacao": ocupacao, "especialidade": especialidade, "identidade": identidade}
    if papel == "administrador" and percentual_comissao.strip():
        dados["percentual_comissao"] = percentual_comissao
    try:
        svc_prof.salvar(usuario_id, dados, conn, ator_usuario_id=ator_usuario_id)
    except ValueError as e:
        if papel != "administrador":
            existente = svc_prof.buscar(usuario_id, conn)
            percentual_comissao = existente.get("percentual_comissao") if existente else None
        profissional = {
            "ocupacao": ocupacao,
            "especialidade": especialidade,
            "identidade": identidade,
            "percentual_comissao": percentual_comissao,
        }
        return _templates.TemplateResponse(
            request,
            "identity/usuarios/profissional_editar.html",
            {"usuario": dict(usuario), "profissional": profissional, "papel": papel, "erro": str(e)},
            status_code=422,
        )
    return RedirectResponse(url=f"/identity/usuarios/{usuario_id}/profissional?ok=1", status_code=303)


# ── Detalhe de usuário ─────────────────────────────────────────────────────────


@router.get("/{usuario_id}", response_class=HTMLResponse)
def get_detalhes(
    usuario_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ErroTela("Usuário não encontrado", 404)
    profissional = svc_prof.buscar(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/usuarios/detalhes.html",
        {
            "usuario": dict(usuario),
            "profissional": profissional,
            "viewer_papel": papel,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/{usuario_id}/enviar-codigo-verificacao")
async def post_enviar_codigo_verificacao(
    usuario_id: int,
    viewer_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        canal = await svc.enviar_codigo_verificacao_admin(usuario_id, viewer_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    destino = "por WhatsApp para o telefone cadastrado" if canal == "whatsapp" else "para o e-mail do usuário"
    mensagem = f"Código de verificação enviado {destino}. O usuário define a senha em /identity/recuperar-senha/codigo."
    return JSONResponse({"enviado": True, "canal": canal, "mensagem": mensagem})
