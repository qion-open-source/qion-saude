import sqlite3
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from app.dependencies import get_db, usuario_id_visibilidade
from app.jinja_filters import make_templates
from app.repositories import agendamentos as repo
from app.utils import agora, aplicar_toast, paginar, resolver_page_size, sanitizar_periodo

# Leituras diretas via repo (sem passar pelo service) são aceitas neste router para
# verificações de ownership e preenchimento de contexto de template — operações sem
# regra de negócio que não justificam uma camada extra de indireção.
router = APIRouter()
_templates = make_templates()

_STATUS_ATIVOS = frozenset({"agendado", "confirmado", "em_espera", "em_atendimento"})

_STATUS_VALIDOS = frozenset(
    {
        "agendado",
        "confirmado",
        "em_espera",
        "em_atendimento",
        "concluido",
        "faltou",
        "remarcado",
        "desmarcado",
        "cancelado",
    }
)

_STATUS_LABELS = {
    "agendado": "Agendado",
    "confirmado": "Confirmado",
    "em_espera": "Em espera",
    "em_atendimento": "Em atendimento",
    "concluido": "Concluído",
    "faltou": "Falta",
    "remarcado": "Remarcado",
    "desmarcado": "Desmarcado",
    "cancelado": "Cancelado",
}


def _resolver_periodo(periodo: str, data_inicio: str, data_fim: str) -> tuple[str | None, str | None]:
    """Resolve periodo shorthand into (data_inicio, data_fim) ISO date strings."""
    if data_inicio or data_fim:
        return data_inicio or None, data_fim or None
    hoje = agora().date()
    if periodo == "hoje":
        s = hoje.isoformat()
        return s, s
    if periodo == "semana":
        inicio = hoje - timedelta(days=hoje.weekday())
        fim = inicio + timedelta(days=6)
        return inicio.isoformat(), fim.isoformat()
    return None, None


def _normalizar_status(raw: list[str]) -> list[str]:
    """Accepts both ?status=a,b and ?status=a&status=b forms; filters to known values."""
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s and s not in ("todos", "all") and s in _STATUS_VALIDOS:
                result.append(s)
    return result


def _ctx_base(
    periodo: str,
    status_raw: list[str],
    data_inicio: str,
    data_fim: str,
    q: str,
    status_tocado: bool = False,
) -> dict:
    di, df = _resolver_periodo(periodo, data_inicio, data_fim)
    status_list = _normalizar_status(status_raw)
    return {
        "status_labels": _STATUS_LABELS,
        "status_ativos": _STATUS_ATIVOS,
        "status_validos": _STATUS_VALIDOS,
        "q": q,
        "periodo": periodo,
        "status_selecionados": status_list,
        "status_tocado": status_tocado,
        "data_inicio": di or "",
        "data_fim": df or "",
        "_di": di,
        "_df": df,
        "_status_list": status_list,
    }


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    periodo: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_base(periodo, status, data_inicio, data_fim, q, status_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_lista(
        usuario_id,
        q or None,
        ctx["_status_list"],
        ctx["_di"],
        ctx["_df"],
        conn,
        status_tocado,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido)
    agendamentos = repo.listar_paginado(
        usuario_id,
        q or None,
        ctx["_status_list"],
        ctx["_di"],
        ctx["_df"],
        paginacao["offset"],
        page_size_resolvido,
        conn,
        status_tocado,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "agendamentos/index.html",
        {
            **ctx,
            "q_profissional": q_profissional,
            "agendamentos": [dict(a) for a in agendamentos],
            "paginacao": paginacao,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/buscar", response_class=HTMLResponse)
def buscar(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    periodo: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_base(periodo, status, data_inicio, data_fim, q, status_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_lista(
        usuario_id,
        q or None,
        ctx["_status_list"],
        ctx["_di"],
        ctx["_df"],
        conn,
        status_tocado,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    agendamentos = repo.listar_paginado(
        usuario_id,
        q or None,
        ctx["_status_list"],
        ctx["_di"],
        ctx["_df"],
        paginacao["offset"],
        page_size_resolvido,
        conn,
        status_tocado,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/agendamentos/lista.html",
        {
            **ctx,
            "q_profissional": q_profissional,
            "agendamentos": [dict(a) for a in agendamentos],
            "paginacao": paginacao,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta
