import sqlite3
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.dependencies import get_current_user, get_db, papel_permitido, usuario_id_visibilidade
from app.jinja_filters import make_templates
from app.repositories import agendamentos as repo_ag
from app.repositories import documentos as repo_doc
from app.repositories import mensageria as repo_msg
from app.utils import agora

# Leituras diretas via repo (sem passar pelo service) são aceitas neste router para
# verificações de ownership e preenchimento de contexto de template — operações sem
# regra de negócio que não justificam uma camada extra de indireção.
router = APIRouter()
_templates = make_templates()


@router.get("/", response_class=HTMLResponse)
def index(request: Request, usuario_id: int = Depends(get_current_user)):
    return _templates.TemplateResponse(request, "dashboard/index.html")


@router.get("/agendamentos/bloco/{periodo}", response_class=HTMLResponse)
def bloco_agendamentos(
    periodo: str,
    request: Request,
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    if periodo not in ("hoje", "semana", "total"):
        return HTMLResponse("", status_code=404)

    hoje = agora().date()

    if periodo == "hoje":
        di = df = hoje.isoformat()
        titulo = hoje.strftime("%d/%m/%Y")
        base_url = "/agendamentos?periodo=hoje"
        link_titulo = base_url
    elif periodo == "semana":
        inicio = hoje - timedelta(days=hoje.weekday())
        fim = inicio + timedelta(days=6)
        di, df = inicio.isoformat(), fim.isoformat()
        titulo = f"Semana {inicio.strftime('%d/%m')} – {fim.strftime('%d/%m')}"
        base_url = "/agendamentos?periodo=semana"
        link_titulo = base_url
    else:  # total
        di = df = None
        titulo = "Todas as agendas"
        base_url = "/agendamentos"
        link_titulo = base_url

    try:
        contagens = repo_ag.contar_por_status(usuario_id, di, df, conn)
    except Exception:
        return _templates.TemplateResponse(
            request,
            "partials/dashboard/bloco_erro.html",
            {
                "aba": "agendamentos",
                "periodo": periodo,
                "titulo": titulo,
                "hx_retry_url": f"/dashboard/agendamentos/bloco/{periodo}",
            },
        )

    sep = "&" if "?" in base_url else "?"
    cards = [
        ("Agendados", f"{base_url}{sep}status=agendado", contagens["agendado"], "--color-agendado"),
        ("Confirmados", f"{base_url}{sep}status=confirmado", contagens["confirmado"], "--color-confirmado"),
        ("Em espera", f"{base_url}{sep}status=em_espera", contagens["em_espera"], "--color-em-espera"),
        (
            "Em atendimento",
            f"{base_url}{sep}status=em_atendimento",
            contagens["em_atendimento"],
            "--color-em-atendimento",
        ),
        ("Concluídos", f"{base_url}{sep}status=concluido", contagens["concluido"], "--color-concluido"),
        ("Faltas", f"{base_url}{sep}status=faltou", contagens["faltou"], "--color-faltou"),
        ("Remarcados", f"{base_url}{sep}status=remarcado", contagens["remarcado"], "--color-remarcado"),
        (
            "Desmarcados/Cancelados",
            f"{base_url}{sep}status=desmarcado,cancelado",
            contagens["desmarcado"] + contagens["cancelado"],
            "--color-cancelado",
        ),
    ]

    return _templates.TemplateResponse(
        request,
        "partials/dashboard/bloco_periodo.html",
        {
            "aba": "agendamentos",
            "periodo": periodo,
            "titulo": titulo,
            "link_titulo": link_titulo,
            "cards": cards,
        },
    )


@router.get("/documentos/bloco/{periodo}", response_class=HTMLResponse)
def bloco_documentos(
    periodo: str,
    request: Request,
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    if periodo not in ("hoje", "semana", "total"):
        return HTMLResponse("", status_code=404)

    hoje = agora().date()

    if periodo == "hoje":
        di = df = hoje.isoformat()
        titulo = hoje.strftime("%d/%m/%Y")
    elif periodo == "semana":
        inicio = hoje - timedelta(days=hoje.weekday())
        fim = inicio + timedelta(days=6)
        di, df = inicio.isoformat(), fim.isoformat()
        titulo = f"Semana {inicio.strftime('%d/%m')} – {fim.strftime('%d/%m')}"
    else:
        di = df = None
        titulo = "Todos os documentos"

    try:
        contagens = repo_doc.contar_por_status(usuario_id, di, df, conn)
    except Exception:
        return _templates.TemplateResponse(
            request,
            "partials/dashboard/bloco_erro.html",
            {
                "aba": "documentos",
                "periodo": periodo,
                "titulo": titulo,
                "hx_retry_url": f"/dashboard/documentos/bloco/{periodo}",
            },
        )

    date_qs = f"&data_inicio={di}&data_fim={df}" if di else ""
    cards = [
        ("Rascunho", f"/documentos/?status=rascunho{date_qs}", contagens["rascunho"], "--color-rascunho"),
        ("Finalizado", f"/documentos/?status=finalizado{date_qs}", contagens["finalizado"], "--color-finalizado"),
        ("Assinado", f"/documentos/?status=assinado{date_qs}", contagens["assinado"], "--color-assinado"),
        ("Cancelado", f"/documentos/?status=cancelado{date_qs}", contagens["cancelado"], "--color-cancelado"),
        ("Importado", f"/documentos/?status=importado{date_qs}", contagens["importado"], "--color-desmarcado"),
    ]

    return _templates.TemplateResponse(
        request,
        "partials/dashboard/bloco_periodo.html",
        {
            "aba": "documentos",
            "periodo": periodo,
            "titulo": titulo,
            "link_titulo": "/documentos/",
            "cards": cards,
            "classe_cards_extra": "periodo-cards--5col",
        },
    )


@router.get(
    "/mensagens/bloco/{periodo}",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def bloco_mensagens(
    periodo: str,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if periodo not in ("hoje", "semana", "total"):
        return HTMLResponse("", status_code=404)

    hoje = agora().date()

    if periodo == "hoje":
        di = df = hoje.isoformat()
        titulo = hoje.strftime("%d/%m/%Y")
    elif periodo == "semana":
        inicio = hoje - timedelta(days=hoje.weekday())
        fim = inicio + timedelta(days=6)
        di, df = inicio.isoformat(), fim.isoformat()
        titulo = f"Semana {inicio.strftime('%d/%m')} – {fim.strftime('%d/%m')}"
    else:
        di = df = None
        titulo = "Todas as mensagens"

    try:
        contagens = repo_msg.contar_por_status(di, df, conn)
    except Exception:
        return _templates.TemplateResponse(
            request,
            "partials/dashboard/bloco_erro.html",
            {
                "aba": "mensagens",
                "periodo": periodo,
                "titulo": titulo,
                "hx_retry_url": f"/dashboard/mensagens/bloco/{periodo}",
            },
        )

    date_qs = f"&data_inicio={di}&data_fim={df}" if di else ""
    cards = [
        ("Pendente", f"/mensageria/fila?status=pendente{date_qs}", contagens["pendente"], "--color-fila-pendente"),
        (
            "Processando",
            f"/mensageria/fila?status=processando{date_qs}",
            contagens["processando"],
            "--color-fila-processando",
        ),
        ("Enviado", f"/mensageria/fila?status=enviado{date_qs}", contagens["enviado"], "--color-fila-enviado"),
        ("Falhou", f"/mensageria/fila?status=falhou{date_qs}", contagens["falhou"], "--color-fila-falhou"),
        ("Cancelado", f"/mensageria/fila?status=cancelado{date_qs}", contagens["cancelado"], "--color-fila-cancelado"),
    ]

    return _templates.TemplateResponse(
        request,
        "partials/dashboard/bloco_periodo.html",
        {
            "aba": "mensagens",
            "periodo": periodo,
            "titulo": titulo,
            "link_titulo": "/mensageria/fila",
            "cards": cards,
            "classe_cards_extra": "periodo-cards--5col",
        },
    )
