import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from app.corpo_limitado import TETO_CORPO_WEBHOOK, ler_corpo_com_teto
from app.dependencies import get_current_user, get_db, origem_do_pedido, papel_permitido, recusar_pessoa_mesclada
from app.erros import status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import mensageria as repo_msg
from app.repositories import pessoas as repo_pessoas
from app.services import mensageria as svc_mensageria
from app.services import whatsapp_config as svc_wapp_config
from app.utils import aplicar_toast, query_int_opcional
from app.whatsapp import optin_manager, templates_sync, webhook_handler

router = APIRouter()
_templates = make_templates()


@router.get(
    "/",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def whatsapp_index(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    config = svc_wapp_config.obter_ativa(conn)
    wapp_configurado = bool(config)

    stats_rows = repo_msg.resumo_fila(conn)
    fila = {row["status"]: row["total"] for row in stats_rows}

    total_templates = repo_msg.contar_templates(conn)

    return _templates.TemplateResponse(
        request,
        "whatsapp/index.html",
        {
            "wapp_configurado": wapp_configurado,
            "wapp_phone_id": config["wapp_phone_id"] if config else "",
            "wapp_waba_id": config["wapp_waba_id"] if config else "",
            "fila": fila,
            "total_templates": total_templates,
        },
    )


@router.get("/webhook")
async def get_webhook(
    hub_mode: str = Query(alias="hub.mode", default=""),
    hub_verify_token: str = Query(alias="hub.verify_token", default=""),
    hub_challenge: str = Query(alias="hub.challenge", default=""),
    conn: sqlite3.Connection = Depends(get_db),
):
    resultado = await webhook_handler.handle_get_webhook(hub_mode, hub_verify_token, hub_challenge, conn)
    if resultado is None:
        raise HTTPException(status_code=403, detail="token_invalido")
    return PlainTextResponse(resultado)


@router.post("/webhook")
async def post_webhook(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
):
    body = await ler_corpo_com_teto(request, TETO_CORPO_WEBHOOK)
    if body is None:
        raise HTTPException(status_code=413, detail="corpo_grande_demais")
    signature = request.headers.get("X-Hub-Signature-256", "")
    resultado = await webhook_handler.handle_post_webhook(body, signature, conn)
    if not resultado.get("ok"):
        # Item 19.124: falha no processamento responde 500 para a Meta reenviar; o resto segue 401.
        status_code = 500 if resultado.get("erro") == webhook_handler.ERRO_PROCESSAMENTO else 401
        raise HTTPException(status_code=status_code, detail=resultado.get("erro"))
    return JSONResponse({"status": "ok"})


@router.get(
    "/status",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_status(
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    stats = repo_msg.resumo_fila(conn)
    return JSONResponse(
        {
            "fila": {row["status"]: row["total"] for row in stats},
        }
    )


@router.get(
    "/fila",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def listar_fila(
    status: str | None = None,
    pessoa_id: str = "",
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    rows = repo_msg.listar_fila_wapp(status, query_int_opcional(pessoa_id), conn)
    return JSONResponse([dict(r) for r in rows])


@router.post(
    "/fila",
    dependencies=[Depends(papel_permitido("administrador"))],
)
async def enfileirar(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    body = await request.json()
    try:
        # W-02: passa pela mesma validação de services/mensageria.py (inclui
        # pessoa_id obrigatório) em vez de gravar direto via repositório — este
        # endpoint bypassava toda validação, permitindo enfileirar sem opt-in.
        msg_id = await svc_mensageria.criar(body, current_user, conn)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({"id": msg_id}, status_code=201)


@router.post(
    "/fila/{msg_id}/cancelar",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def cancelar_mensagem(
    msg_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    row = repo_msg.buscar_mensagem_para_cancelar(msg_id, conn)
    if not row:
        raise HTTPException(status_code=404, detail="nao_encontrado")
    if row["status"] != "pendente":
        raise HTTPException(status_code=409, detail=f"status_atual:{row['status']}")
    try:
        svc_mensageria.cancelar(msg_id, conn, usuario_id=current_user, motivo_whatsapp="cancelado_manualmente")
    except ValueError as exc:
        raise HTTPException(status_code=status_da_recusa(exc), detail=str(exc)) from exc
    return JSONResponse({"ok": True})


@router.get(
    "/optin/{pessoa_id}",
    dependencies=[Depends(papel_permitido("administrador")), Depends(recusar_pessoa_mesclada)],
)
def get_optin(
    pessoa_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    rows = repo_msg.buscar_optin_por_pessoa(pessoa_id, conn)
    return JSONResponse([dict(r) for r in rows])


@router.post(
    "/optin/{pessoa_id}",
    dependencies=[Depends(papel_permitido("administrador")), Depends(recusar_pessoa_mesclada)],
)
async def registrar_optin(
    pessoa_id: int,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    if not repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn):
        raise HTTPException(status_code=404, detail="nao_encontrado")
    body = await request.json()
    numero = body.get("numero", "").strip()
    if not numero:
        raise HTTPException(status_code=422, detail="numero_obrigatorio")
    ip = origem_do_pedido(request) or None
    try:
        await optin_manager.conceder_optin(
            pessoa_id, numero, body.get("origem", "manual"), ip, conn, usuario_id=current_user
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({"ok": True})


@router.post(
    "/optout/{pessoa_id}",
    dependencies=[Depends(papel_permitido("administrador")), Depends(recusar_pessoa_mesclada)],
)
async def registrar_optout(
    pessoa_id: int,
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    if not repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn):
        raise HTTPException(status_code=404, detail="nao_encontrado")
    body = await request.json()
    numero = body.get("numero", "").strip()
    if not numero:
        raise HTTPException(status_code=422, detail="numero_obrigatorio")
    try:
        await optin_manager.revogar_optin(pessoa_id, numero, body.get("motivo"), conn, usuario_id=current_user)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return JSONResponse({"ok": True})


@router.post(
    "/templates/sincronizar",
    dependencies=[Depends(papel_permitido("administrador"))],
)
async def sincronizar_templates(
    conn: sqlite3.Connection = Depends(get_db),
    current_user: int = Depends(get_current_user),
):
    desvinculados: list[str] = []
    n = await templates_sync.sincronizar(conn, desvinculados)
    resposta = JSONResponse({"sincronizados": n})
    aviso = ""
    if desvinculados:
        aviso = (
            "Modelo(s) desvinculado(s) da finalidade porque não atende(m) mais ao que ela exige: "
            + "; ".join(desvinculados)
            + ". Ajuste no Meta Business Manager, sincronize e vincule de novo."
        )
    aplicar_toast(
        resposta,
        sucesso=f"{n} modelo(s) sincronizado(s) da Meta." if n else "Nenhum modelo novo para sincronizar.",
        aviso=aviso,
    )
    resposta.headers["HX-Trigger"] = "templatesSincronizados"
    return resposta


@router.get(
    "/templates/total",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
def total_templates(conn: sqlite3.Connection = Depends(get_db)):
    return HTMLResponse(str(repo_msg.contar_templates(conn)))


@router.get(
    "/config",
    dependencies=[Depends(papel_permitido("administrador"))],
)
def get_config(
    current_user: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    config = svc_wapp_config.obter_ativa(conn)
    return JSONResponse(
        {
            "wapp_phone_id": config["wapp_phone_id"] if config else "",
            "wapp_waba_id": config["wapp_waba_id"] if config else "",
        }
    )
