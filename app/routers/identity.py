import logging
import secrets
import sqlite3

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app import marca
from app.dependencies import (
    criar_cookie_sessao,
    get_current_user,
    get_db,
    get_papel_usuario,
    ler_cookie_sessao,
    origem_do_pedido,
    papel_permitido,
)
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import identity as repo
from app.services import certificados_icp as svc_cert
from app.services import configuracoes_situacao as svc_situacao
from app.services import email_config as svc_usuarios_email
from app.services import identidade_sistema as svc_identidade
from app.services import identity as svc
from app.services import identity_usuarios as svc_usuarios
from app.services import pessoas_juridicas as svc_pj
from app.services import profissional as svc_prof
from app.services import whatsapp_config as svc_usuarios_wapp
from app.services.implantacao import autoatendimento as svc_autoatendimento
from app.settings import settings

router = APIRouter()
_templates = make_templates()
_log = logging.getLogger(__name__)


# Item 25.8 (F10-06): sem token CSRF nos formulários, o SameSite do cookie é a defesa; o HttpOnly impede a leitura
# por script. Toda gravação da sessão passa por aqui (tests/routers/test_cookie_sessao.py confere).
def _gravar_sessao(resp: RedirectResponse, token: str, max_age: int | None) -> None:
    resp.set_cookie(
        "qion_session", token, httponly=True, samesite="lax", max_age=max_age, secure=settings.secure_cookies
    )


# ── Login ──────────────────────────────────────────────────────────────────────


@router.get("/login", response_class=HTMLResponse)
def get_login(request: Request):
    return _templates.TemplateResponse(request, "identity/login.html", {})


@router.post("/login")
async def post_login(
    request: Request,
    email: str = Form(...),
    senha: str = Form(...),
    lembrar_de_mim: str = Form(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        usuario = await run_in_threadpool(svc.autenticar, email, senha, conn, origem_do_pedido(request))
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/login.html",
            {"erro": str(e), "email": email, "lembrar_de_mim": bool(lembrar_de_mim)},
            status_code=401,
        )

    lembrar = bool(lembrar_de_mim)
    requer_troca = bool(usuario["requer_troca_senha"])
    versao = repo.buscar_sessao_versao(usuario["id"], conn)
    token = criar_cookie_sessao(usuario["id"], lembrar=lembrar, requer_troca=requer_troca, versao=versao)
    max_age = 86400 * 30 if lembrar else None
    destino = "/identity/redefinir-senha" if requer_troca else "/atendimento"

    resp = RedirectResponse(url=destino, status_code=303)
    _gravar_sessao(resp, token, max_age)
    return resp


@router.get("/logout")
async def logout(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    # Item 19.96: só a cópia em vigor soma 1 na versão; uma cópia já derrubada não derruba a sessão nova.
    sessao = ler_cookie_sessao(request.cookies.get("qion_session"))
    if sessao and repo.buscar_sessao_versao(sessao["uid"], conn) == sessao["sv"]:
        await run_in_threadpool(svc.encerrar_sessoes, sessao["uid"], conn)
    resp = RedirectResponse(url="/identity/login", status_code=303)
    resp.delete_cookie("qion_session")
    return resp


# ── Setup (primeiro acesso) ────────────────────────────────────────────────────


@router.get("/setup", response_class=HTMLResponse)
def get_setup(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    if repo.contar_usuarios_ativos(conn) > 0:
        return RedirectResponse(url="/identity/login", status_code=303)
    if not settings.primeiro_acesso_hash:
        return _templates.TemplateResponse(request, "identity/setup.html", {"bloqueado": True}, status_code=403)
    return _templates.TemplateResponse(request, "identity/setup.html", {})


@router.post("/setup")
async def post_setup(
    request: Request,
    cpf: str = Form(...),
    nome_completo: str = Form(...),
    email: str = Form(...),
    telefone: str = Form(...),
    senha: str = Form(...),
    senha_confirm: str = Form(...),
    codigo_primeiro_acesso: str = Form(default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    if repo.contar_usuarios_ativos(conn) > 0:
        return RedirectResponse(url="/identity/login", status_code=303)
    if not settings.primeiro_acesso_hash:
        return _templates.TemplateResponse(request, "identity/setup.html", {"bloqueado": True}, status_code=403)
    if senha != senha_confirm:
        return _templates.TemplateResponse(
            request,
            "identity/setup.html",
            {"erro": "As senhas não coincidem", "form": dict(await request.form())},
            status_code=422,
        )
    try:
        usuario_id = await run_in_threadpool(
            svc.registrar_primeiro_usuario,
            cpf=cpf,
            nome_completo=nome_completo,
            email=email,
            telefone=telefone,
            senha=senha,
            codigo_primeiro_acesso=codigo_primeiro_acesso,
            hash_configurado=settings.primeiro_acesso_hash,
            conn=conn,
        )
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/setup.html",
            {"erro": str(e), "form": dict(await request.form())},
            status_code=422,
        )

    versao = repo.buscar_sessao_versao(usuario_id, conn)
    token = criar_cookie_sessao(usuario_id, lembrar=True, requer_troca=False, versao=versao)
    resp = RedirectResponse(url="/atendimento", status_code=303)
    _gravar_sessao(resp, token, 86400 * 30)
    return resp


# ── Aceitar convite (cadastro de segundo usuário em diante) ───────────────────


@router.get("/aceitar-convite/{token}", response_class=HTMLResponse)
def get_aceitar_convite(
    token: str,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        convite = svc_usuarios.buscar_convite_valido(token, conn)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/aceitar_convite.html",
            {"erro": str(e)},
            status_code=410,
        )
    return _templates.TemplateResponse(
        request,
        "identity/aceitar_convite.html",
        {"convite": convite, "token": token},
    )


@router.post("/aceitar-convite/{token}")
async def post_aceitar_convite(
    token: str,
    request: Request,
    cpf: str = Form(...),
    nome_completo: str = Form(...),
    telefone: str = Form(...),
    senha: str = Form(...),
    senha_confirm: str = Form(...),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        convite = svc_usuarios.buscar_convite_valido(token, conn)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/aceitar_convite.html",
            {"erro": str(e)},
            status_code=410,
        )
    if senha != senha_confirm:
        return _templates.TemplateResponse(
            request,
            "identity/aceitar_convite.html",
            {"convite": convite, "token": token, "erro": "As senhas não coincidem", "form": dict(await request.form())},
            status_code=422,
        )
    try:
        usuario_id = await run_in_threadpool(
            svc_usuarios.aceitar_convite, token, cpf, nome_completo, telefone, senha, conn
        )
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/aceitar_convite.html",
            {"convite": convite, "token": token, "erro": str(e), "form": dict(await request.form())},
            status_code=422,
        )
    versao = repo.buscar_sessao_versao(usuario_id, conn)
    token_sessao = criar_cookie_sessao(usuario_id, lembrar=True, requer_troca=False, versao=versao)
    resp = RedirectResponse(url="/atendimento", status_code=303)
    _gravar_sessao(resp, token_sessao, 86400 * 30)
    return resp


# ── Recuperação de senha ───────────────────────────────────────────────────────


@router.get("/recuperar-senha", response_class=HTMLResponse)
def get_recuperar_senha(request: Request):
    return _templates.TemplateResponse(request, "identity/recuperar_senha.html", {})


async def _enviar_codigo_de_recuperacao(email: str, token: str, conn: sqlite3.Connection) -> None:
    try:
        await svc.recuperar_senha(email, conn, token=token)
    except Exception as exc:
        _log.error("pedido de recuperação de senha não atendido: %s", type(exc).__name__)


@router.post("/recuperar-senha", response_class=HTMLResponse)
def post_recuperar_senha(
    request: Request,
    background_tasks: BackgroundTasks,
    email: str = Form(...),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Itens 25.5 e 25.20: o token é sorteado aqui e o código sai depois da resposta; nem o campo oculto nem o tempo
    # dizem se o e-mail tem conta. Sem conta, sem canal ou acima do limite, o token fica sem linha no banco.
    token = secrets.token_urlsafe(24)
    background_tasks.add_task(_enviar_codigo_de_recuperacao, email, token, conn)
    return _templates.TemplateResponse(
        request,
        "identity/recuperar_senha.html",
        {"etapa": "codigo", "token": token},
    )


# Item 3.45: o link das mensagens não leva o e-mail; a pessoa digita o e-mail na tela.
@router.get("/recuperar-senha/codigo", response_class=HTMLResponse)
def get_recuperar_senha_codigo(request: Request):
    return _templates.TemplateResponse(
        request, "identity/recuperar_senha.html", {"etapa": "codigo", "token": "", "direto": True}
    )


@router.post("/recuperar-senha/confirmar")
async def post_recuperar_senha_confirmar(
    request: Request,
    token: str = Form(default=""),
    email: str = Form(default=""),
    codigo: str = Form(...),
    senha_nova: str = Form(...),
    senha_nova_confirm: str = Form(...),
    conn: sqlite3.Connection = Depends(get_db),
):
    if senha_nova != senha_nova_confirm:
        return _templates.TemplateResponse(
            request,
            "identity/recuperar_senha.html",
            {"etapa": "codigo", "token": token, "email": email, "direto": not token, "erro": "As senhas não coincidem"},
            status_code=422,
        )
    try:
        usuario_id = await run_in_threadpool(
            svc.verificar_codigo_e_redefinir_senha, token, codigo, senha_nova, conn, email
        )
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/recuperar_senha.html",
            {"etapa": "codigo", "token": token, "email": email, "direto": not token, "erro": str(e)},
            status_code=422,
        )
    versao = repo.buscar_sessao_versao(usuario_id, conn)
    token_sessao = criar_cookie_sessao(usuario_id, lembrar=True, requer_troca=False, versao=versao)
    resp = RedirectResponse(url="/atendimento", status_code=303)
    _gravar_sessao(resp, token_sessao, 86400 * 30)
    return resp


# ── Redefinição forçada de senha ───────────────────────────────────────────────


# Item 25.6: sem troca obrigatória pendente, a troca pede a senha atual; o cookie perde a marca de troca, senão
# get_current_user mandaria de volta para cá.
def _ir_para_alterar_senha(request: Request, usuario_id: int, conn: sqlite3.Connection) -> RedirectResponse:
    sessao = ler_cookie_sessao(request.cookies.get("qion_session"))
    lembrar = sessao["lembrar"] if sessao else False
    versao = repo.buscar_sessao_versao(usuario_id, conn)
    token = criar_cookie_sessao(usuario_id, lembrar=lembrar, requer_troca=False, versao=versao)
    resp = RedirectResponse(url="/identity/alterar-senha", status_code=303)
    _gravar_sessao(resp, token, 86400 * 30 if lembrar else None)
    return resp


@router.get("/redefinir-senha", response_class=HTMLResponse)
def get_redefinir_senha(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not svc.troca_obrigatoria_pendente(usuario_id, conn):
        return _ir_para_alterar_senha(request, usuario_id, conn)
    return _templates.TemplateResponse(request, "identity/redefinir_senha.html", {})


@router.post("/redefinir-senha")
async def post_redefinir_senha(
    request: Request,
    senha_nova: str = Form(...),
    senha_nova_confirm: str = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not svc.troca_obrigatoria_pendente(usuario_id, conn):
        return _ir_para_alterar_senha(request, usuario_id, conn)
    if senha_nova != senha_nova_confirm:
        return _templates.TemplateResponse(
            request,
            "identity/redefinir_senha.html",
            {"erro": "As senhas não coincidem"},
            status_code=422,
        )
    try:
        await run_in_threadpool(svc.redefinir_senha, usuario_id, senha_nova, conn)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/redefinir_senha.html",
            {"erro": str(e)},
            status_code=422,
        )

    # Preservar preferência de "lembrar de mim" do cookie atual
    sessao = ler_cookie_sessao(request.cookies.get("qion_session"))
    lembrar = sessao["lembrar"] if sessao else False
    versao = repo.buscar_sessao_versao(usuario_id, conn)
    novo_token = criar_cookie_sessao(usuario_id, lembrar=lembrar, requer_troca=False, versao=versao)
    max_age = 86400 * 30 if lembrar else None
    resp = RedirectResponse(url="/atendimento", status_code=303)
    _gravar_sessao(resp, novo_token, max_age)
    return resp


# ── Configurações ──────────────────────────────────────────────────────────────


@router.get("/configuracoes", response_class=HTMLResponse)
def get_configuracoes(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request, "identity/configuracoes.html", _contexto_configuracoes(usuario_id, papel, conn)
    )


def _contexto_configuracoes(usuario_id: int, papel: str, conn: sqlite3.Connection) -> dict:
    usuario = repo.buscar_usuario_por_id(usuario_id, conn)
    pj = svc_pj.buscar_pj(usuario_id, conn)
    situacao = {
        "perfil": svc_situacao.situacao_perfil(dict(repo.buscar_perfil_usuario(usuario_id, conn)), papel),
        "empresa": svc_situacao.situacao_empresa(pj),
        "profissional": svc_situacao.situacao_profissional(svc_prof.buscar(usuario_id, conn)),
        "certificado": svc_situacao.situacao_certificado(svc_cert.buscar_ativo(usuario_id, conn)),
        "whatsapp": svc_situacao.situacao_whatsapp(svc_usuarios_wapp.obter_usuario(usuario_id, conn)),
        "email": svc_situacao.situacao_email(svc_usuarios_email.obter_usuario(usuario_id, conn)),
        "identidade": svc_situacao.situacao_identidade(
            svc_identidade.nome_gravado(conn), *svc_identidade.arquivos_aplicados(conn).values()
        ),
    }
    return {
        "usuario": dict(usuario),
        "pj": pj,
        "modo_dev": not settings.secure_cookies,
        "versao": settings.versao,
        "url_publica": settings.public_base_url or None,
        "situacao": situacao,
        "importacao_habilitada": svc_autoatendimento.habilitado(conn),
    }


@router.post(
    "/configuracoes/importacao",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_configuracoes_importacao(
    request: Request,
    habilitado: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_autoatendimento.alterar(habilitado == "1", usuario_id, conn)
    except ValueError as e:
        contexto = _contexto_configuracoes(usuario_id, papel, conn)
        contexto["erro_importacao"] = str(e)
        return _templates.TemplateResponse(
            request, "identity/configuracoes.html", contexto, status_code=status_da_recusa(e)
        )
    return RedirectResponse(url="/identity/configuracoes?ok=1#config-importacao", status_code=303)


def _contexto_identidade(conn: sqlite3.Connection) -> dict:
    return {
        "nome_tela": svc_identidade.nome_gravado(conn),
        "nome_campo": marca.nome_sistema(),
        "imagens_tela": marca.imagens_da_tela(),
        "arquivos": svc_identidade.arquivos_aplicados(conn),
        "previa": svc_identidade.tem_previa(),
        "previa_arquivos": svc_identidade.arquivos_previa(),
    }


@router.get(
    "/configuracoes/identidade",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_configuracoes_identidade(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return _templates.TemplateResponse(request, "identity/identidade_sistema.html", _contexto_identidade(conn))


@router.post(
    "/configuracoes/identidade",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_configuracoes_identidade(
    request: Request,
    nome: str = Form(default=""),
    acao: str = Form(default="salvar"),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_identidade.alterar_nome(None if acao == "restaurar" else nome, usuario_id, conn)
    except ValueError as e:
        contexto = _contexto_identidade(conn)
        contexto["erro_nome"] = str(e)
        contexto["nome_campo"] = nome
        return _templates.TemplateResponse(
            request, "identity/identidade_sistema.html", contexto, status_code=status_da_recusa(e)
        )
    return RedirectResponse(url="/identity/configuracoes/identidade?ok=1", status_code=303)


async def _conteudo(arquivo: UploadFile | None) -> bytes | None:
    if arquivo is None or not arquivo.filename:
        return None
    return await arquivo.read() or None


def _nome_enviado(arquivo: UploadFile | None) -> str:
    return (arquivo.filename or "") if arquivo is not None else ""


@router.post(
    "/configuracoes/identidade/imagens",
    dependencies=[Depends(papel_permitido("administrador"))],
)
async def post_configuracoes_identidade_imagens(
    request: Request,
    acao: str = Form(default="enviar"),
    icone: UploadFile | None = File(default=None),
    logo: UploadFile | None = File(default=None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    destino = "/identity/configuracoes/identidade?ok=1"
    try:
        if acao == "aplicar":
            svc_identidade.aplicar_imagens(usuario_id, conn)
        elif acao == "restaurar":
            svc_identidade.restaurar_imagens(usuario_id, conn)
        elif acao == "descartar":
            svc_identidade.descartar_previa()
            destino = "/identity/configuracoes/identidade"
        else:
            await run_in_threadpool(
                svc_identidade.preparar_previa,
                await _conteudo(icone),
                await _conteudo(logo),
                _nome_enviado(icone),
                _nome_enviado(logo),
            )
            destino = "/identity/configuracoes/identidade#identidade-previa"
    except ValueError as e:
        contexto = _contexto_identidade(conn)
        contexto["erro_imagens"] = str(e)
        return _templates.TemplateResponse(
            request, "identity/identidade_sistema.html", contexto, status_code=status_da_recusa(e)
        )
    return RedirectResponse(url=destino, status_code=303)


@router.get(
    "/configuracoes/identidade/previa/{arquivo}",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_configuracoes_identidade_previa(arquivo: str):
    caminho = svc_identidade.arquivo_previa(arquivo)
    if caminho is None:
        raise ErroTela("Imagem não encontrada", 404)
    return FileResponse(path=caminho, media_type="image/png", headers={"Cache-Control": "no-store"})


# ── Configurações WhatsApp ────────────────────────────────────────────────────


@router.get(
    "/configuracoes/whatsapp",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_configuracoes_whatsapp(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    config = svc_usuarios_wapp.obter_usuario(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/whatsapp_config.html",
        {
            "wapp_phone_id": config["wapp_phone_id"] if config else "",
            "wapp_waba_id": config["wapp_waba_id"] if config else "",
            "wapp_verify_token": config["wapp_verify_token"] if config else "",
            "wapp_webhook_secret": config["wapp_webhook_secret"] if config else "",
            "wapp_configurado": bool(config and config.get("wapp_token")),
            "token_ilegivel": bool(config and config["wapp_token_ilegivel"]),
        },
    )


@router.post(
    "/configuracoes/whatsapp",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_configuracoes_whatsapp(
    request: Request,
    wapp_token: str = Form(default=""),
    wapp_phone_id: str = Form(default=""),
    wapp_waba_id: str = Form(default=""),
    wapp_verify_token: str = Form(default=""),
    wapp_webhook_secret: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_usuarios_wapp.salvar(
            usuario_id,
            {
                "wapp_token": wapp_token,
                "wapp_phone_id": wapp_phone_id,
                "wapp_waba_id": wapp_waba_id,
                "wapp_verify_token": wapp_verify_token,
                "wapp_webhook_secret": wapp_webhook_secret,
            },
            conn,
        )
    except ValueError as e:
        config = svc_usuarios_wapp.obter_usuario(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/whatsapp_config.html",
            {
                "erro": str(e),
                "wapp_phone_id": wapp_phone_id,
                "wapp_waba_id": wapp_waba_id,
                "wapp_verify_token": wapp_verify_token,
                "wapp_webhook_secret": wapp_webhook_secret,
                "wapp_configurado": bool(config and config.get("wapp_token")),
                "token_ilegivel": bool(config and config["wapp_token_ilegivel"]),
            },
            status_code=422,
        )
    return RedirectResponse(url="/identity/configuracoes/whatsapp?ok=1", status_code=303)


# ── Configurações de E-mail (Brevo) ──────────────────────────────────────────


@router.get(
    "/configuracoes/email",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_configuracoes_email(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(request, "identity/email_config.html", _contexto_email_config(usuario_id, conn))


def _contexto_email_config(usuario_id: int, conn: sqlite3.Connection) -> dict:
    config = svc_usuarios_email.obter_usuario(usuario_id, conn)
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    return {
        "remetente_email": config["remetente_email"] if config else "",
        "remetente_nome": config["remetente_nome"] if config else "",
        "email_configurado": bool(config and config.get("api_key_cifrada")),
        "chave_ilegivel": bool(config and config["api_key_ilegivel"]),
        "email_teste": usuario["email"] if usuario else "",
    }


@router.post(
    "/configuracoes/email",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def post_configuracoes_email(
    request: Request,
    api_key: str = Form(default=""),
    remetente_email: str = Form(default=""),
    remetente_nome: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_usuarios_email.salvar(
            usuario_id,
            {
                "api_key": api_key,
                "remetente_email": remetente_email,
                "remetente_nome": remetente_nome,
            },
            conn,
        )
    except ValueError as e:
        contexto = _contexto_email_config(usuario_id, conn)
        contexto.update(erro=str(e), remetente_email=remetente_email, remetente_nome=remetente_nome)
        return _templates.TemplateResponse(request, "identity/email_config.html", contexto, status_code=422)
    return RedirectResponse(url="/identity/configuracoes/email?ok=1", status_code=303)


@router.post(
    "/configuracoes/email/teste",
    dependencies=[Depends(papel_permitido("administrador"))],
)
async def post_configuracoes_email_teste(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        await svc_usuarios_email.enviar_email_teste(usuario_id, conn)
    except ValueError as e:
        contexto = _contexto_email_config(usuario_id, conn)
        contexto["erro_teste"] = str(e)
        return _templates.TemplateResponse(request, "identity/email_config.html", contexto, status_code=422)
    return RedirectResponse(url="/identity/configuracoes/email?teste=ok", status_code=303)


# ── Alterar Senha ──────────────────────────────────────────────────────────────


@router.get("/alterar-senha", response_class=HTMLResponse)
def get_alterar_senha(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(request, "identity/alterar_senha.html", {})


@router.post("/alterar-senha")
async def post_alterar_senha(
    request: Request,
    senha_atual: str = Form(...),
    senha_nova: str = Form(...),
    senha_nova_confirm: str = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if senha_nova != senha_nova_confirm:
        return _templates.TemplateResponse(
            request,
            "identity/alterar_senha.html",
            {"erro": "As senhas não coincidem"},
            status_code=422,
        )
    try:
        await run_in_threadpool(svc.alterar_senha, usuario_id, senha_atual, senha_nova, conn)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "identity/alterar_senha.html",
            {"erro": str(e)},
            status_code=422,
        )
    # Item 19.96: a troca soma 1 na versão; esta sessão recebe o cookie novo e as outras cópias saem.
    sessao = ler_cookie_sessao(request.cookies.get("qion_session"))
    lembrar = sessao["lembrar"] if sessao else False
    versao = repo.buscar_sessao_versao(usuario_id, conn)
    novo_token = criar_cookie_sessao(usuario_id, lembrar=lembrar, requer_troca=False, versao=versao)
    max_age = 86400 * 30 if lembrar else None
    resp = RedirectResponse(url="/identity/alterar-senha?ok=1", status_code=303)
    _gravar_sessao(resp, novo_token, max_age)
    return resp


# ── Horários ───────────────────────────────────────────────────────────────────


@router.get("/horarios", response_class=HTMLResponse)
def get_horarios(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    alvo_usuario_id: int = 0,
    pendencia: str = "",
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    alvo = alvo_usuario_id if (alvo_usuario_id and papel != "profissional") else usuario_id
    usuario_alvo = None
    if alvo != usuario_id:
        row = repo.buscar_usuario_com_papel_por_id(alvo, conn)
        if not row:
            raise ErroTela("Usuário não encontrado", 404)
        usuario_alvo = dict(row)
    horarios = repo.listar_horarios(alvo, conn)
    return _templates.TemplateResponse(
        request,
        "identity/horarios.html",
        {
            "horarios": [dict(h) for h in horarios],
            "usuario_alvo": usuario_alvo,
            "alvo_usuario_id": alvo,
            "pendencia": pendencia,
        },
    )


# Volta com erro: dia ativo mostra o que veio no envio; dia desmarcado (campos desabilitados) mostra o gravado.
def _horarios_enviados(form, alvo: int, conn: sqlite3.Connection) -> list[dict]:
    gravados = {h["dia_semana"]: dict(h) for h in repo.listar_horarios(alvo, conn)}
    enviados = {c: form.getlist(c) for c in ("hora_inicio", "hora_fim", "duracao_padrao_minutos")}
    padrao = {"hora_inicio": "08:00", "hora_fim": "18:00", "duracao_padrao_minutos": 30}
    exibidos = []
    posicao = 0
    for dia in form.getlist("dia_semana"):
        if not dia.isdigit():
            continue
        numero = int(dia)
        ativo = "1" in form.getlist(f"ativo_{numero}")
        if ativo:
            linha = {c: v[posicao] if posicao < len(v) else "" for c, v in enviados.items()}
            posicao += 1
        else:
            linha = gravados.get(numero, padrao)
        exibidos.append({**linha, "dia_semana": numero, "ativo": ativo})
    return exibidos


@router.post("/horarios")
async def post_horarios(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    form = await request.form()
    try:
        alvo_usuario_id_form = int(form.get("alvo_usuario_id", "0") or "0")
    except ValueError:
        alvo_usuario_id_form = 0
    alvo = alvo_usuario_id_form if (alvo_usuario_id_form and papel != "profissional") else usuario_id
    # Item 1.106: alvo que não existe dava IntegrityError (500) ao gravar; a abertura da tela já dá 404.
    if alvo != usuario_id and not repo.buscar_usuario_com_papel_por_id(alvo, conn):
        raise ErroTela("Usuário não encontrado", 404)
    horarios = []
    dias = form.getlist("dia_semana")
    horas_inicio = form.getlist("hora_inicio")
    horas_fim = form.getlist("hora_fim")
    duracoes = form.getlist("duracao_padrao_minutos")
    gravados = {h["dia_semana"]: dict(h) for h in repo.listar_horarios(alvo, conn)}
    active_idx = 0
    try:
        for dia in dias:
            dia_num = int(dia)
            # form.get() retornaria o hidden "0" antes do checkbox; getlist() garante
            # que detectamos o valor "1" submetido pelo checkbox quando marcado.
            ativo = "1" in form.getlist(f"ativo_{dia_num}")
            if ativo and active_idx < len(horas_inicio):
                hora_inicio = horas_inicio[active_idx].strip()
                hora_fim = horas_fim[active_idx].strip()
                duracao_str = duracoes[active_idx].strip()
                if not hora_inicio or not hora_fim:
                    raise ValueError("Hora de início e hora de fim são obrigatórias para dias ativos.")
                if not duracao_str:
                    raise ValueError("Duração padrão é obrigatória para dias ativos.")
                duracao = int(duracao_str)
                active_idx += 1
            else:
                # Item 1.105: o dia desmarcado não envia os horários; fica o que está gravado.
                gravado = gravados.get(dia_num, {})
                hora_inicio = gravado.get("hora_inicio", "08:00")
                hora_fim = gravado.get("hora_fim", "18:00")
                duracao = gravado.get("duracao_padrao_minutos", 30)
            horarios.append(
                {
                    "dia_semana": dia_num,
                    "ativo": ativo,
                    "hora_inicio": hora_inicio,
                    "hora_fim": hora_fim,
                    "duracao_padrao_minutos": duracao,
                }
            )
        svc.atualizar_horarios(alvo, horarios, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        usuario_alvo = repo.buscar_usuario_com_papel_por_id(alvo, conn) if alvo != usuario_id else None
        return _templates.TemplateResponse(
            request,
            "identity/horarios.html",
            {
                "horarios": _horarios_enviados(form, alvo, conn),
                "erro": str(e),
                "usuario_alvo": dict(usuario_alvo) if usuario_alvo else None,
                "alvo_usuario_id": alvo,
            },
            status_code=422,
        )
    qs = f"?alvo_usuario_id={alvo}&ok=1" if alvo != usuario_id else "?ok=1"
    return RedirectResponse(url=f"/identity/horarios{qs}", status_code=303)


# ── Perfil do usuário ──────────────────────────────────────────────────────────


@router.get("/configuracoes/perfil", response_class=HTMLResponse)
def get_perfil(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    perfil = repo.buscar_perfil_usuario(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/perfil.html",
        {"perfil": dict(perfil)},
    )


@router.post("/configuracoes/perfil")
def post_perfil(
    request: Request,
    nome_completo: str = Form(...),
    email: str = Form(...),
    data_nascimento: str = Form(default=""),
    sexo: str = Form(default=""),
    telefone: str = Form(default=""),
    cep: str = Form(default=""),
    logradouro: str = Form(default=""),
    numero: str = Form(default=""),
    complemento: str = Form(default=""),
    bairro: str = Form(default=""),
    cidade: str = Form(default=""),
    estado: str = Form(default=""),
    senha_atual: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {
        "nome_completo": nome_completo,
        "email": email,
        "data_nascimento": data_nascimento.strip() or None,
        "sexo": sexo.strip() or None,
        "telefone": telefone.strip() or None,
        "cep": cep.strip() or None,
        "logradouro": logradouro.strip() or None,
        "numero": numero.strip() or None,
        "complemento": complemento.strip() or None,
        "bairro": bairro.strip() or None,
        "cidade": cidade.strip() or None,
        "estado": estado.strip() or None,
    }
    try:
        svc.atualizar_perfil(usuario_id, dict(dados), conn, senha_atual=senha_atual)
    except ValueError as e:
        perfil = repo.buscar_perfil_usuario(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/perfil.html",
            {"perfil": {**dict(perfil), **dados}, "erro": str(e)},
            status_code=422,
        )
    return RedirectResponse(url="/identity/configuracoes/perfil?ok=1", status_code=303)


# ── Pessoa Jurídica ────────────────────────────────────────────────────────────


@router.get("/pj", response_class=HTMLResponse)
def get_pj(usuario_id: int = Depends(get_current_user)):
    return RedirectResponse(url="/pessoas-juridicas/", status_code=302)


@router.post("/pj")
def post_pj(usuario_id: int = Depends(get_current_user)):
    return RedirectResponse(url="/pessoas-juridicas/", status_code=302)


@router.post("/pj/logomarca")
def post_pj_logomarca(usuario_id: int = Depends(get_current_user)):
    return RedirectResponse(url="/pessoas-juridicas/", status_code=302)


@router.post("/pj/logomarca/remover")
def post_pj_logomarca_remover(usuario_id: int = Depends(get_current_user)):
    return RedirectResponse(url="/pessoas-juridicas/", status_code=302)


@router.post("/configuracoes/perfil/logomarca")
async def post_perfil_logomarca(
    request: Request,
    logomarca_foto: UploadFile = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await logomarca_foto.read()
    try:
        svc_pj.salvar_logomarca_pf(usuario_id, conteudo, conn)
    except ValueError as e:
        perfil = repo.buscar_perfil_usuario(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/perfil.html",
            {"perfil": dict(perfil), "erro_logo": str(e)},
            status_code=422,
        )
    return RedirectResponse(url="/identity/configuracoes/perfil?ok=1", status_code=303)


@router.get("/configuracoes/perfil/logomarca/{nome_arquivo}")
def get_perfil_logomarca(
    nome_arquivo: str,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    caminho = svc_pj.resolver_caminho_logomarca_pf(usuario_id, nome_arquivo, conn)
    if not caminho:
        raise ErroTela("Imagem não encontrada", 404)
    return FileResponse(path=caminho, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/configuracoes/perfil/logomarca/remover")
def post_perfil_logomarca_remover(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    svc_pj.remover_logomarca_pf(usuario_id, conn)
    return RedirectResponse(url="/identity/configuracoes/perfil?ok=1", status_code=303)


# ── Certificado Digital ICP-Brasil ────────────────────────────────────────────


@router.get("/certificado", response_class=HTMLResponse)
def get_certificado(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    certificado = svc_cert.buscar_ativo(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/certificado.html",
        {"certificado": certificado},
    )


@router.post("/certificado/importar")
async def post_certificado_importar(
    request: Request,
    pfx_arquivo: UploadFile = File(...),
    pfx_senha: str = Form(...),
    alias: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    conteudo = await pfx_arquivo.read()
    try:
        svc_cert.importar_a1(conteudo, pfx_senha.encode(), alias, usuario_id, conn)
    except ValueError as e:
        certificado = svc_cert.buscar_ativo(usuario_id, conn)
        return _templates.TemplateResponse(
            request,
            "identity/certificado.html",
            {"certificado": certificado, "erro_importar": str(e), "alias": alias},
            status_code=422,
        )
    return RedirectResponse(url="/identity/certificado?ok=1", status_code=303)


@router.post("/certificado/importar-a3")
def post_certificado_importar_a3(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Importação A3 descontinuada (item 19.20); a rota fica só como guarda 403.
    certificado = svc_cert.buscar_ativo(usuario_id, conn)
    return _templates.TemplateResponse(
        request,
        "identity/certificado.html",
        {
            "certificado": certificado,
            "erro": (
                "A importação de certificados A3 (token/smart card) foi descontinuada. "
                "Utilize um certificado A1 (.pfx)."
            ),
        },
        status_code=403,
    )


@router.post("/certificado/revogar")
def post_certificado_revogar(
    request: Request,
    cert_id: int = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_cert.revogar(cert_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return RedirectResponse(url="/identity/certificado?revogado=1", status_code=303)


@router.post("/encerrar")
async def encerrar_sessao(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    await run_in_threadpool(svc.encerrar_sessoes, usuario_id, conn)
    resp = RedirectResponse(url="/identity/login", status_code=303)
    resp.delete_cookie("qion_session")
    return resp
