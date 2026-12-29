import re
import sqlite3
from datetime import datetime
from html import escape as _esc
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.datastructures import FormData

from app.dependencies import get_current_user, get_db, get_papel_usuario, origem_do_pedido, usuario_id_visibilidade
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.repositories import agendamentos as repo_ag
from app.repositories import atendimento as repo
from app.repositories import financeiro as repo_financeiro
from app.repositories import identity as repo_identity
from app.repositories import mensageria as repo_msg
from app.repositories import prontuarios as repo_prontuarios
from app.repositories import servicos as sv_repo
from app.repositories.pessoas import buscar_paciente_por_id, listar_outras_pessoas_com_numero, listar_pacientes
from app.services import atendimento as svc
from app.services import auditoria
from app.services import financeiro as svc_financeiro
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services import profissional as svc_prof
from app.services import prontuarios as pr_svc
from app.utils import (
    QUANTIDADE_MAXIMA,
    agora,
    aplicar_toast,
    conferir_quantidade,
    eh_dono_ou_gestor,
    fmt_cpf,
    formatar_nome_curto,
    paginar,
    parsear_brl,
    resolver_page_size,
    sanitizar_periodo,
)
from app.whatsapp import optin_manager

# Modo desktop monousuário local ou modo produção multiusuário via `secure_cookies`
# (v1.25.0+) — cookies de sessão usam samesite=lax, que mitiga a maioria dos vetores
# de CSRF cross-site; sem token CSRF explícito nos formulários mutantes.
# Leituras diretas via repo (sem passar pelo service) são aceitas neste router para
# verificações de ownership e preenchimento de contexto de template — operações sem
# regra de negócio que não justificam uma camada extra de indireção.
router = APIRouter()
_templates = make_templates()

# 404 × 403 (especificacao_crud_lista_gerenciavel.md §4.7): o agendamento de outro profissional existe.
_MSG_AGENDAMENTO_DE_OUTRO = "Agendamento pertence a outro profissional"
_MSG_LIMITE_QUANTIDADE = f"A quantidade vai de 1 a {QUANTIDADE_MAXIMA}."
_MSG_SOMA_ACIMA_DO_LIMITE = (
    f"Este serviço já está no atendimento e, somando, a quantidade passa de {QUANTIDADE_MAXIMA}. "
    "Informe uma quantidade menor."
)


def _duracao_por_dia(usuario_id: int, conn: sqlite3.Connection) -> dict:
    rows = repo_identity.listar_horarios_ativos(usuario_id, conn)
    return {r["dia_semana"]: r["duracao_padrao_minutos"] for r in rows}


def _horario_expediente_por_dia(usuario_id: int, conn: sqlite3.Connection) -> dict:
    rows = repo_identity.listar_horarios_ativos(usuario_id, conn)
    return {r["dia_semana"]: {"hora_inicio": r["hora_inicio"], "hora_fim": r["hora_fim"]} for r in rows}


def _redirect_pendencia_profissional(usuario_id: int, papel: str, conn: sqlite3.Connection) -> RedirectResponse | None:
    """Direciona o papel `profissional` sem os pré-requisitos de agendamento ao cadastro
    faltante. Prioridade: dados profissionais antes de horários (ordem lógica de cadastro)."""
    if papel != "profissional":
        return None
    eleg = svc_prof.verificar_elegibilidade(usuario_id, conn)
    if not eleg["tem_dados_profissionais"]:
        return RedirectResponse(url="/profissional/?pendencia=agendamento", status_code=303)
    if not eleg["tem_horarios"]:
        return RedirectResponse(url="/identity/horarios?pendencia=agendamento", status_code=303)
    return None


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    view: Literal["dia", "semana", "mes"] = "semana",
    data: str = "",
    usuario_id_agenda: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    redirect = _redirect_pendencia_profissional(usuario_id, papel, conn)
    if redirect:
        return redirect

    resolvido = svc_prof.resolver_usuario_agenda(usuario_id, papel, usuario_id_agenda, conn)
    if resolvido is None:
        return RedirectResponse(url="/atendimento/selecionar-profissional", status_code=303)

    profissionais = svc_prof.listar_elegiveis(conn)
    prof_row = next((p for p in profissionais if p["usuario_id"] == resolvido), None)
    profissional_ativo = {
        "id": resolvido,
        "nome_formatado": formatar_nome_curto(prof_row["nome_completo"]) if prof_row else "",
        "identidade": prof_row["identidade"] if prof_row else None,
    }
    exibir_btn_voltar = papel != "profissional" and len(profissionais) >= 2

    from datetime import date, timedelta

    try:
        hoje = str(date.fromisoformat(data)) if data else str(agora().date())
    except ValueError:
        hoje = str(agora().date())

    if view == "dia":
        data_inicio = hoje + "T00:00:00"
        data_fim = hoje + "T23:59:59"
    elif view == "mes":
        from datetime import date as _d

        d = _d.fromisoformat(hoje)
        data_inicio = d.replace(day=1).isoformat() + "T00:00:00"
        import calendar

        ultimo = calendar.monthrange(d.year, d.month)[1]
        data_fim = d.replace(day=ultimo).isoformat() + "T23:59:59"
    else:  # semana (default)
        from datetime import date as _d

        d = _d.fromisoformat(hoje)
        inicio_semana = d - timedelta(days=d.weekday())
        fim_semana = inicio_semana + timedelta(days=6)
        data_inicio = inicio_semana.isoformat() + "T00:00:00"
        data_fim = fim_semana.isoformat() + "T23:59:59"

    agendamentos = repo.listar_agendamentos(resolvido, data_inicio, data_fim, conn)
    duracao_por_dia = _duracao_por_dia(resolvido, conn)

    return _templates.TemplateResponse(
        request,
        "atendimento/agendamentos/calendario.html",
        {
            "agendamentos": [dict(a) for a in agendamentos],
            "data_atual": hoje,
            "view": view,
            "duracao_por_dia": duracao_por_dia,
            "profissional_ativo": profissional_ativo,
            "exibir_btn_voltar": exibir_btn_voltar,
        },
    )


@router.get("/eventos", response_class=JSONResponse)
def eventos_json(
    request: Request,
    start: str = "",
    end: str = "",
    usuario_id_agenda: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    """Endpoint para FullCalendar — retorna eventos no intervalo solicitado."""
    resolvido = svc_prof.resolver_usuario_agenda(usuario_id, papel, usuario_id_agenda, conn)
    if resolvido is None:
        return []

    di = start or (str(agora().date()) + "T00:00:00")
    df = end or (str(agora().date()) + "T23:59:59")
    agendamentos = repo.listar_agendamentos(resolvido, di, df, conn)

    _cores = {
        "agendado": "rgb(59, 130, 246)",
        "compromisso_agendado": "rgb(29, 65, 123)",
        "confirmado": "rgb(34, 197, 94)",
        "em_espera": "rgb(234, 179, 8)",
        "em_atendimento": "rgb(249, 115, 22)",
        "concluido": "rgb(166, 124, 0)",
        "faltou": "rgb(239, 68, 68)",
        "remarcado": "rgb(168, 85, 247)",
        "desmarcado": "rgb(28, 25, 23)",
        "cancelado": "rgb(120, 113, 108)",
    }

    eventos = []
    for ag in agendamentos:
        titulo = ag["paciente_nome"] or ag["observacoes"] or "Compromisso"
        chave = f"{ag['tipo']}_{ag['status']}" if f"{ag['tipo']}_{ag['status']}" in _cores else ag["status"]
        cor = _cores.get(chave, "#3b82f6")
        eventos.append(
            {
                "id": ag["id"],
                "title": titulo,
                "start": ag["data_hora_inicio"],
                "end": ag["data_hora_fim"],
                "backgroundColor": cor,
                "borderColor": cor,
                "extendedProps": {
                    "status": ag["status"],
                    "tipo": ag["tipo"],
                    "url": f"/atendimento/{ag['id']}?usuario_id_agenda={resolvido}",
                },
            }
        )
    return eventos


@router.get("/fundo-eventos", response_class=JSONResponse)
def fundo_eventos(
    start: str = "",
    end: str = "",
    usuario_id_agenda: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    """Retorna background events para FullCalendar: verde = horário de trabalho, vermelho = feriado/recesso."""
    from datetime import date, timedelta

    from app.repositories.calendario import datas_bloqueadas

    if not start or not end:
        return []

    resolvido = svc_prof.resolver_usuario_agenda(usuario_id, papel, usuario_id_agenda, conn)
    if resolvido is None:
        return []

    data_inicio = start[:10]
    data_fim_excl = end[:10]  # FullCalendar envia end exclusivo

    bloqueadas = datas_bloqueadas(data_inicio, data_fim_excl, conn)

    rows = repo_identity.listar_horarios_ativos(resolvido, conn)
    horarios_por_dia: dict[int, list] = {}
    for r in rows:
        horarios_por_dia.setdefault(r["dia_semana"], []).append(r)

    eventos = []
    d = date.fromisoformat(data_inicio)
    fim = date.fromisoformat(data_fim_excl)

    while d < fim:
        data_str = d.isoformat()
        iso_wd = d.isoweekday()  # 1=Seg, 7=Dom → dia_semana: Seg=2, …, Sáb=7, Dom=1
        dia_semana = iso_wd + 1 if iso_wd < 7 else 1

        if data_str in bloqueadas:
            eventos.append(
                {
                    "start": f"{data_str}T00:00:00",
                    "end": f"{data_str}T23:59:59",
                    "display": "background",
                    "backgroundColor": "rgba(239, 68, 68, 0.15)",
                }
            )
        else:
            for h in horarios_por_dia.get(dia_semana, []):
                eventos.append(
                    {
                        "start": f"{data_str}T{h['hora_inicio']}:00",
                        "end": f"{data_str}T{h['hora_fim']}:00",
                        "display": "background",
                        "backgroundColor": "rgba(34, 197, 94, 0.13)",
                    }
                )

        d += timedelta(days=1)

    return eventos


@router.get("/novo", response_class=HTMLResponse)
def get_novo(
    request: Request,
    inicio: str = "",
    fim: str = "",
    paciente_id: int = 0,
    usuario_id_responsavel: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    redirect = _redirect_pendencia_profissional(usuario_id, papel, conn)
    if redirect:
        return redirect

    servicos = sv_repo.listar_servicos_para_agendamento(conn=conn)
    paciente_nome_inicial = ""
    if paciente_id:
        pac = buscar_paciente_por_id(paciente_id, conn)
        if pac:
            paciente_nome_inicial = pac["nome_completo"]
    profissionais = svc_prof.listar_elegiveis(conn) if papel != "profissional" else []
    if usuario_id_responsavel:
        # Item 19.167: o dono da agenda pedido no link e que não está mais apto fica em branco, não vira o logado.
        aptos = any(p["usuario_id"] == usuario_id_responsavel for p in profissionais)
        usuario_id_padrao = usuario_id_responsavel if aptos else ""
    else:
        usuario_id_padrao = usuario_id if any(p["usuario_id"] == usuario_id for p in profissionais) else ""
    duracao_por_dia = _duracao_por_dia(usuario_id_padrao or usuario_id, conn)
    profissional_nome_inicial = ""
    if usuario_id_padrao:
        prof = next((p for p in profissionais if p["usuario_id"] == usuario_id_padrao), None)
        if prof:
            profissional_nome_inicial = formatar_nome_curto(prof["nome_completo"])
            if prof["identidade"]:
                profissional_nome_inicial += f" — {prof['identidade']}"
    return _templates.TemplateResponse(
        request,
        "atendimento/agendamentos/form.html",
        {
            "servicos": [dict(s) for s in servicos],
            "dados": {
                "data_hora_inicio": inicio,
                "data_hora_fim": fim,
                "paciente_id": paciente_id or "",
                "usuario_id_responsavel": usuario_id_padrao,
            },
            "duracao_por_dia": duracao_por_dia,
            "paciente_nome_inicial": paciente_nome_inicial,
            "profissional_nome_inicial": profissional_nome_inicial,
            "papel": papel,
            "profissionais": profissionais,
        },
    )


@router.post("/novo")
async def post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    redirect = _redirect_pendencia_profissional(usuario_id, papel, conn)
    if redirect:
        return redirect

    form = await request.form()
    tipo = form.get("tipo", "atendimento")
    paciente_raw = form.get("paciente_id", "")
    try:
        paciente_id = int(paciente_raw) if paciente_raw.strip() else None
    except ValueError:
        # Campo hidden preenchido por JS; falha de conversão indica DOM adulterado.
        # O service rejeitará o None com mensagem de validação adequada.
        paciente_id = None
    operadora_raw = form.get("operadora_id", "")
    try:
        operadora_id = int(operadora_raw) if operadora_raw.strip() else None
    except ValueError:
        operadora_id = None
    dados = {
        "tipo": tipo,
        "data_hora_inicio": form.get("data_hora_inicio", ""),
        "data_hora_fim": form.get("data_hora_fim", ""),
        "observacoes": (form.get("observacoes") or "").strip() or None,
        "paciente_id": paciente_id,
        "operadora_id": operadora_id,
    }
    servicos_ids = form.getlist("servico_id") if tipo == "atendimento" else []
    servicos = []
    if servicos_ids:
        catalogo = {s["id"]: s["valor_unitario"] for s in sv_repo.listar_servicos_para_agendamento(conn=conn)}
        for sid in servicos_ids:
            try:
                sid_int = int(sid)
            except ValueError:
                continue
            valor_catalogo = catalogo.get(sid_int, 0.0)
            valor = valor_catalogo if operadora_id is None and valor_catalogo > 0 else 0.0
            servicos.append({"servico_id": sid_int, "quantidade": 1, "valor": valor})
    try:
        usuario_responsavel_id = svc_prof.resolver_usuario_responsavel(
            usuario_id, papel, form.get("usuario_id_responsavel"), conn, exigir_horarios=True
        )
        ag_id = svc.agendar(usuario_responsavel_id, dados, servicos, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        sv = sv_repo.listar_servicos_para_agendamento(conn=conn)
        paciente_nome_inicial = ""
        paciente_id_inicial = ""
        if not paciente_id or str(e) == svc_mesclagem.MSG_CADASTRO_MESCLADO:
            paciente_nome_inicial = form.get("paciente_busca", "")
        else:
            pac = buscar_paciente_por_id(paciente_id, conn)
            if pac:
                paciente_nome_inicial = pac["nome_completo"]
                paciente_id_inicial = str(paciente_id)
        profissionais = svc_prof.listar_elegiveis(conn) if papel != "profissional" else []
        profissional_nome_inicial = ""
        try:
            usuario_id_form = int(form.get("usuario_id_responsavel") or "")
        except ValueError:
            usuario_id_form = None
        if usuario_id_form:
            prof = next((p for p in profissionais if p["usuario_id"] == usuario_id_form), None)
            if prof:
                profissional_nome_inicial = formatar_nome_curto(prof["nome_completo"])
                if prof["identidade"]:
                    profissional_nome_inicial += f" — {prof['identidade']}"
        duracao_por_dia = _duracao_por_dia(usuario_id_form if profissional_nome_inicial else usuario_id, conn)
        operadora_nome_inicial = ""
        operadora_id_inicial = ""
        if operadora_id:
            op = repo_financeiro.buscar_operadora_por_id(operadora_id, conn)
            if op:
                operadora_nome_inicial = op["nome"]
                operadora_id_inicial = str(operadora_id)
        return _templates.TemplateResponse(
            request,
            "atendimento/agendamentos/form.html",
            {
                "servicos": [dict(s) for s in sv],
                "erro": str(e),
                "dados": dict(form),
                "duracao_por_dia": duracao_por_dia,
                "paciente_nome_inicial": paciente_nome_inicial,
                "profissional_nome_inicial": profissional_nome_inicial,
                "operadora_nome_inicial": operadora_nome_inicial,
                "operadora_id_inicial": operadora_id_inicial,
                "paciente_id_inicial": paciente_id_inicial,
                "usuario_id_responsavel_inicial": str(usuario_id_form) if profissional_nome_inicial else "",
                "servicos_ag": [{"servico_id": int(i)} for i in form.getlist("servico_id") if i.isdigit()],
                "papel": papel,
                "profissionais": profissionais,
            },
            status_code=409 if isinstance(e, svc.ConflitoAgendamentoError) else 422,
        )
    data_ag = dados["data_hora_inicio"][:10]
    # 303 See Other: POST-Redirect-GET — o browser substitui o POST por GET na URL de destino,
    # evitando reenvio acidental do formulário ao recarregar a página.
    return RedirectResponse(
        url=f"/atendimento/?view=semana&data={data_ag}&focus=ag-{ag_id}&usuario_id_agenda={usuario_responsavel_id}",
        status_code=303,
    )


@router.get("/slots", response_class=HTMLResponse)
def get_slots(
    request: Request,
    data: str = "",
    duracao: int = 30,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    slots: list[dict] = []
    if data and re.match(r"^\d{4}-\d{2}-\d{2}$", data) and duracao > 0:
        slots = svc.calcular_slots_disponiveis(usuario_id, data, duracao, conn)
    return _templates.TemplateResponse(
        request,
        "partials/agendamentos/slots.html",
        {"slots": slots, "data": data},
    )


# Item 3.46: o texto da busca pode ser um CPF e vai no corpo do pedido, como em /pessoas/buscar-pessoa.
@router.post("/pacientes/buscar", response_class=JSONResponse)
def buscar_pacientes(
    q: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    """Autocomplete de pacientes — exige ao menos 2 caracteres."""
    if len(q) < 2:
        return []
    resultados = listar_pacientes(busca=q, conn=conn, limit=10)
    return [
        {"id": r["id"], "nome": r["nome_completo"], "cpf": fmt_cpf(r["cpf"]) if r["cpf"] else ""} for r in resultados
    ]


@router.get("/profissionais/buscar", response_class=JSONResponse)
def buscar_profissionais(
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    """Autocomplete de profissionais ativos — exige ao menos 2 caracteres."""
    if len(q) < 2:
        return []
    resultados = svc_prof.buscar_elegiveis(q, conn)
    return [
        {"id": r["usuario_id"], "nome": r["nome_completo"], "identidade": r["identidade"] or ""} for r in resultados
    ]


@router.get("/operadoras/buscar", response_class=JSONResponse)
def buscar_operadoras_agendamento(
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    """Autocomplete de operadoras ativas — exige ao menos 2 caracteres."""
    if len(q) < 2:
        return []
    resultados = repo_financeiro.listar_operadoras(conn, busca=q, apenas_ativos=True)
    return [{"id": r["id"], "nome": r["nome"]} for r in resultados]


@router.get("/servicos/buscar", response_class=JSONResponse)
def buscar_servicos_agendamento(
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    """Autocomplete de serviços para o formulário de agendamento — exige ao menos 2 caracteres."""
    if len(q) < 2:
        return []
    resultados = sv_repo.buscar_servicos_agendamento(q, conn)
    return [{"id": r["id"], "codigo": r["codigo"], "descricao": r["descricao"]} for r in resultados]


@router.get("/servicos/buscar-todos", response_class=JSONResponse)
def buscar_todos_servicos_ativos(
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    """Autocomplete para o CRUD de serviços do agendamento — todos os serviços ativos."""
    if len(q) < 2:
        return []
    resultados = sv_repo.buscar_servicos_ativos(q, conn)
    return [
        {"id": r["id"], "codigo": r["codigo"], "descricao": r["descricao"], "valor_unitario": r["valor_unitario"]}
        for r in resultados
    ]


@router.get("/relatorio", response_class=HTMLResponse)
def relatorio(
    request: Request,
    q: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    di = data_inicio or str(agora().date().replace(day=1))
    df = data_fim or str(agora().date())
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_relatorio(usuario_id, q or None, di, df, conn)
    paginacao = paginar(total, page, page_size_resolvido)
    agendamentos = repo.listar_relatorio_paginado(
        usuario_id,
        q or None,
        di,
        df,
        paginacao["offset"],
        page_size_resolvido,
        conn,
    )
    resposta = _templates.TemplateResponse(
        request,
        "atendimento/agendamentos/relatorio.html",
        {
            "agendamentos": [dict(a) for a in agendamentos],
            "paginacao": paginacao,
            "q": q,
            "data_inicio": di,
            "data_fim": df,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/relatorio/buscar", response_class=HTMLResponse)
def relatorio_buscar(
    request: Request,
    q: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int | None = Depends(usuario_id_visibilidade),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    di = data_inicio or str(agora().date().replace(day=1))
    df = data_fim or str(agora().date())
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_relatorio(usuario_id, q or None, di, df, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    agendamentos = repo.listar_relatorio_paginado(
        usuario_id,
        q or None,
        di,
        df,
        paginacao["offset"],
        page_size_resolvido,
        conn,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/atendimento/relatorio_lista.html",
        {
            "agendamentos": [dict(a) for a in agendamentos],
            "paginacao": paginacao,
            "q": q,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/selecionar-profissional", response_class=HTMLResponse)
def selecionar_profissional(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    if papel == "profissional":
        return RedirectResponse(url="/atendimento/", status_code=303)
    profissionais = [dict(p) for p in svc_prof.listar_elegiveis(conn)]
    for p in profissionais:
        p["nome_formatado"] = formatar_nome_curto(p["nome_completo"])
    return _templates.TemplateResponse(
        request,
        "atendimento/selecionar_profissional.html",
        {"profissionais": profissionais},
    )


@router.get("/{agendamento_id}", response_class=HTMLResponse)
def detalhes(
    agendamento_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_source: str = "",
    ret_page_size: int = 0,
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
    anexos = repo.listar_anexos(agendamento_id, conn)
    ag_dict = dict(ag)
    optin_status = None
    optin_ativo = False
    if ag_dict.get("paciente_telefone"):
        optin_status = repo_msg.buscar_optin_status(ag_dict["pessoa_id"], ag_dict["paciente_telefone"], conn)
        optin_ativo = bool(optin_status and optin_status.get("optin") == 1)
    tem_operadora = bool(ag_dict.get("operadora_id"))
    tem_receita_ativa = bool(repo_financeiro.buscar_transacao_ativa_por_agendamento(agendamento_id, conn))
    tem_prontuario = (
        repo_prontuarios.existe_por_agendamento(agendamento_id, conn) if ag_dict["status"] == "concluido" else True
    )
    tem_template_confirmacao = repo_msg.buscar_template_por_finalidade("confirmacao_agendamento", conn) is not None
    tem_template_lembrete = repo_msg.buscar_template_por_finalidade("lembrete_consulta", conn) is not None
    permissoes = svc.calcular_permissoes(
        ag_dict,
        agora(),
        optin_ativo=optin_ativo,
        tem_operadora=tem_operadora,
        tem_receita_ativa=tem_receita_ativa,
        papel=papel,
        tem_prontuario=tem_prontuario,
        tem_template_confirmacao=tem_template_confirmacao,
        tem_template_lembrete=tem_template_lembrete,
    )
    duracao_por_dia = _duracao_por_dia(ag_dict["usuario_id"], conn)
    horario_expediente_por_dia = _horario_expediente_por_dia(ag_dict["usuario_id"], conn)
    sugestao_recebimento = None
    pessoa_sugerida_id = None
    if permissoes["botoes"]["registrar_recebimento"]:
        sugestao_recebimento = svc_financeiro.sugerir_valor_agendamento(agendamento_id, conn)
        pessoa_sugerida_id = svc_financeiro.sugerir_pagador(agendamento_id, conn)
    # Item 3.31: o aviso de número de mais de uma pessoa não vai ao profissional (como o chat, base.html).
    outras_pessoas_numero = []
    if papel != "profissional":
        outras_pessoas_numero = listar_outras_pessoas_com_numero(
            ag_dict.get("paciente_telefone") or "", ag_dict["pessoa_id"], conn
        )
    return _templates.TemplateResponse(
        request,
        "atendimento/agendamentos/detalhes.html",
        {
            "agendamento": ag_dict,
            "servicos": [dict(s) for s in servicos],
            "anexos": [dict(a) for a in anexos],
            "now_iso": agora().isoformat(timespec="seconds"),
            "permissoes": permissoes,
            "pode_gerenciar_anexos": permissoes["anexos_crud"]["pode_upload"],
            "duracao_por_dia": duracao_por_dia,
            "horario_expediente_por_dia": horario_expediente_por_dia,
            "optin_status": optin_status,
            "pessoa_id": ag_dict["pessoa_id"],
            "outras_pessoas_numero": outras_pessoas_numero,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_source": ret_source,
            "ret_page_size": ret_page_size,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
            "sugestao_recebimento": sugestao_recebimento,
            "pessoa_sugerida_id": pessoa_sugerida_id,
        },
    )


@router.get("/{agendamento_id}/editar", response_class=HTMLResponse)
def get_editar(
    agendamento_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_source: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    servicos_ag = repo.listar_servicos_agendamento(agendamento_id, conn)
    todos_servicos = sv_repo.listar_servicos_para_edicao_agendamento(agendamento_id, conn)
    duracao_por_dia = _duracao_por_dia(ag["usuario_id"], conn)
    ag_dict = dict(ag)
    permissoes = svc.calcular_permissoes(ag_dict, agora(), tem_operadora=bool(ag_dict["operadora_id"]))
    operadora_nome_inicial = ""
    if ag_dict["operadora_id"]:
        op = repo_financeiro.buscar_operadora_por_id(ag_dict["operadora_id"], conn)
        if op:
            operadora_nome_inicial = op["nome"]
    return _templates.TemplateResponse(
        request,
        "atendimento/agendamentos/form.html",
        {
            "agendamento": ag_dict,
            "servicos": [dict(s) for s in todos_servicos],
            "servicos_ag": [dict(s) for s in servicos_ag],
            "duracao_por_dia": duracao_por_dia,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_source": ret_source,
            "ret_page_size": ret_page_size,
            "permissoes": permissoes,
            "operadora_nome_inicial": operadora_nome_inicial,
        },
    )


@router.post("/{agendamento_id}/editar")
async def post_editar(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    form = await request.form()
    try:
        _ret_page = int(form.get("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    _ret_source = form.get("ret_source", "")
    try:
        _ret_page_size = int(form.get("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    operadora_raw = form.get("operadora_id", "")
    try:
        operadora_id = int(operadora_raw) if operadora_raw.strip() else None
    except ValueError:
        operadora_id = None
    dados = {
        "data_hora_inicio": form.get("data_hora_inicio", ""),
        "data_hora_fim": form.get("data_hora_fim", ""),
        "observacoes": (form.get("observacoes") or "").strip() or None,
        "operadora_id": operadora_id,
    }
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    servicos_ids = form.getlist("servico_id") if ag["tipo"] == "atendimento" else []
    servicos = []
    if servicos_ids:
        catalogo = {
            s["id"]: s["valor_unitario"] for s in sv_repo.listar_servicos_para_edicao_agendamento(agendamento_id, conn)
        }
        for sid in servicos_ids:
            try:
                sid_int = int(sid)
            except ValueError:
                continue
            valor_catalogo = catalogo.get(sid_int, 0.0)
            valor = valor_catalogo if operadora_id is None and valor_catalogo > 0 else 0.0
            servicos.append({"servico_id": sid_int, "quantidade": 1, "valor": valor})
    try:
        svc.atualizar(agendamento_id, dados, servicos, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        sv = sv_repo.listar_servicos_para_edicao_agendamento(agendamento_id, conn)
        duracao_por_dia = _duracao_por_dia(ag["usuario_id"], conn)
        ag_dict = dict(ag)
        permissoes = svc.calcular_permissoes(ag_dict, agora(), tem_operadora=bool(ag_dict["operadora_id"]))
        bloqueado = permissoes["campos_disabled"]
        if not bloqueado["inicio"]:
            ag_dict["data_hora_inicio"] = form.get("data_hora_inicio", "")
        if not bloqueado["fim"]:
            ag_dict["data_hora_fim"] = form.get("data_hora_fim", "")
        if not bloqueado["observacoes"]:
            ag_dict["observacoes"] = form.get("observacoes", "")
        ag_dict["operadora_id"] = operadora_id
        servicos_ag = [{"servico_id": s["servico_id"]} for s in servicos]
        if bloqueado["servicos"]:
            servicos_ag = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        operadora_nome_inicial = ""
        if ag_dict["operadora_id"]:
            op = repo_financeiro.buscar_operadora_por_id(ag_dict["operadora_id"], conn)
            if op:
                operadora_nome_inicial = op["nome"]
            else:
                ag_dict["operadora_id"] = None
        return _templates.TemplateResponse(
            request,
            "atendimento/agendamentos/form.html",
            {
                "agendamento": ag_dict,
                "servicos": [dict(s) for s in sv],
                "servicos_ag": servicos_ag,
                "erro": str(e),
                "duracao_por_dia": duracao_por_dia,
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_source": _ret_source,
                "ret_page_size": _ret_page_size,
                "permissoes": permissoes,
                "operadora_nome_inicial": operadora_nome_inicial,
            },
            status_code=409 if isinstance(e, svc.ConflitoAgendamentoError) else 422,
        )
    if _ret_page and _ret_source == "agendamentos":
        qs = f"page={_ret_page}&page_size={resolver_page_size(_ret_page_size)}"
        if _ret_q:
            qs += f"&q={quote(_ret_q)}"
        return RedirectResponse(url=f"/agendamentos/?{qs}&_anchor=ag-row-{agendamento_id}", status_code=303)
    return RedirectResponse(url=f"/atendimento/{agendamento_id}?usuario_id_agenda={ag['usuario_id']}", status_code=303)


@router.post("/{agendamento_id}/status")
def atualizar_status(
    agendamento_id: int,
    status: Literal[
        "agendado",
        "confirmado",
        "em_espera",
        "em_atendimento",
        "concluido",
        "faltou",
        "remarcado",
        "desmarcado",
        "cancelado",
    ] = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    try:
        svc.transicionar_status(agendamento_id, status, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    if status == "em_atendimento" and ag["tipo"] == "atendimento" and ag["usuario_id"] == usuario_id:
        return JSONResponse({"ok": True}, headers={"HX-Redirect": f"/prontuarios/agendamento/{agendamento_id}"})
    data_ag = ag["data_hora_inicio"][:10]
    qs = f"view=semana&data={data_ag}&focus=ag-{agendamento_id}&usuario_id_agenda={ag['usuario_id']}"
    return JSONResponse({"ok": True}, headers={"HX-Redirect": f"/atendimento/?{qs}"})


@router.post("/{agendamento_id}/reabrir")
def reabrir_agendamento(
    agendamento_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    try:
        pr_svc.reabrir_agendamento(agendamento_id, usuario_id, papel, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return RedirectResponse(url=f"/atendimento/{agendamento_id}?usuario_id_agenda={ag['usuario_id']}", status_code=303)


@router.post("/{agendamento_id}/mover")
async def mover_agendamento(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    """Drag-and-drop: reposiciona agendamento para novo horário."""
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    body = await request.json()
    try:
        novo_inicio = body["novo_inicio"]
        novo_fim = body["novo_fim"]
        # Valida formato ISO antes de processar
        datetime.fromisoformat(novo_inicio)
        datetime.fromisoformat(novo_fim)
    except (KeyError, ValueError):
        raise ErroTela("Formato de data/hora inválido", 422) from None
    try:
        resultado = svc.mover(agendamento_id, novo_inicio, novo_fim, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        status_code = 409 if isinstance(e, svc.ConflitoAgendamentoError) else status_da_recusa(e)
        raise ErroTela(str(e), status_code) from None
    return JSONResponse(resultado)


@router.post("/{agendamento_id}/converter")
async def converter_tipo(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    form = await request.form()
    try:
        paciente_id_conv = int(form["paciente_id"]) if form.get("paciente_id") else None
    except ValueError:
        paciente_id_conv = None
    try:
        svc.converter_tipo(
            agendamento_id,
            form.get("novo_tipo", ""),
            paciente_id_conv,
            form.get("observacoes") or None,
            conn,
            ator_usuario_id=usuario_id,
        )
    except ValueError as e:
        status_code = 409 if isinstance(e, svc.ConflitoAgendamentoError) else status_da_recusa(e)
        raise ErroTela(str(e), status_code) from None
    return JSONResponse(
        {"ok": True}, headers={"HX-Redirect": f"/atendimento/{agendamento_id}?usuario_id_agenda={ag['usuario_id']}"}
    )


@router.post("/{agendamento_id}/remarcar")
async def remarcar_agendamento(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    form = await request.form()
    try:
        novo_id = svc.remarcar(
            agendamento_id,
            form.get("novo_inicio", ""),
            form.get("novo_fim", ""),
            conn,
            ator_usuario_id=usuario_id,
        )
    except ValueError as e:
        status_code = 409 if isinstance(e, svc.ConflitoAgendamentoError) else status_da_recusa(e)
        raise ErroTela(str(e), status_code) from None
    return JSONResponse(
        {"ok": True}, headers={"HX-Redirect": f"/atendimento/{novo_id}?usuario_id_agenda={ag['usuario_id']}"}
    )


def _conferir_servicos_crud_na_transacao(agendamento_id: int, acao: str, conn: sqlite3.Connection) -> None:
    # Item 1.16: o status e a operadora podem ter mudado depois da conferência de fora da transação.
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    permissoes = svc.calcular_permissoes(dict(ag), agora(), tem_operadora=bool(ag["operadora_id"]))
    if not permissoes["servicos_crud"][acao]:
        raise ErroTela("Operação não permitida para o status atual", 409)


@router.get("/{agendamento_id}/servicos/novo", response_class=HTMLResponse)
def servico_form_novo(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    if not permissoes["servicos_crud"]["pode_incluir"]:
        raise ErroTela("Operação não permitida para o status atual", 409)
    return _templates.TemplateResponse(
        request,
        "partials/atendimento/servico_form_novo.html",
        {"agendamento_id": agendamento_id, "eh_particular": ag["operadora_id"] is None},
    )


def _servico_novo_com_erro(
    request: Request, ag: sqlite3.Row, form: FormData, erro: str, conn: sqlite3.Connection
) -> HTMLResponse:
    escolhido = str(form.get("servico_id", ""))
    sv = sv_repo.buscar_servico_por_id(int(escolhido), conn) if escolhido.isdigit() else None
    resp = _templates.TemplateResponse(
        request,
        "partials/atendimento/servico_form_novo.html",
        {
            "agendamento_id": ag["id"],
            "erro": erro,
            "eh_particular": ag["operadora_id"] is None,
            "servico_id": sv["id"] if sv else "",
            "servico_label": f"{sv['codigo']} — {sv['descricao']}" if sv else "",
            "quantidade": form.get("quantidade", ""),
            "valor_unitario": form.get("valor_unitario", ""),
        },
        status_code=422,
    )
    resp.headers["HX-Retarget"] = "#modal-servico-corpo"
    resp.headers["HX-Reswap"] = "innerHTML"
    return resp


@router.post("/{agendamento_id}/servicos", response_class=HTMLResponse)
async def servico_incluir(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    sc = permissoes["servicos_crud"]
    if not sc["pode_incluir"]:
        raise ErroTela("Operação não permitida para o status atual", 409)
    form = await request.form()
    try:
        servico_id = int(form.get("servico_id", "") or "")
        quantidade = conferir_quantidade(max(1, int(form.get("quantidade", "1") or "1")))
        valor = parsear_brl(form.get("valor_unitario") or "0")
    except (ValueError, TypeError):
        return _servico_novo_com_erro(
            request, ag, form, f"Preencha todos os campos corretamente. {_MSG_LIMITE_QUANTIDADE}", conn
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        _conferir_servicos_crud_na_transacao(agendamento_id, "pode_incluir", conn)
        antes = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        repo.upsert_servico_agendamento(agendamento_id, servico_id, quantidade, valor, conn)
        depois = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        # Item 25.25: o serviço repetido soma na linha que já existe; o teto vale para o total gravado.
        if any(s["quantidade"] > QUANTIDADE_MAXIMA for s in depois if s["servico_id"] == servico_id):
            conn.rollback()
            return _servico_novo_com_erro(request, ag, form, _MSG_SOMA_ACIMA_DO_LIMITE, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes={"servicos": antes},
            depois={"servicos": depois},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
    response = _templates.TemplateResponse(
        request,
        "partials/atendimento/servicos_tabela.html",
        {"servicos": [dict(s) for s in servicos], "agendamento_id": agendamento_id, "sc": sc},
    )
    response.headers["HX-Retarget"] = "#servicos-container"
    response.headers["HX-Reswap"] = "innerHTML"
    response.headers["HX-Trigger"] = "fecharModalServico"
    return response


@router.get("/{agendamento_id}/servicos/{rel_id}/editar", response_class=HTMLResponse)
def servico_form_editar(
    agendamento_id: int,
    rel_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora(), tem_operadora=bool(ag["operadora_id"]))
    if not permissoes["servicos_crud"]["pode_editar"]:
        raise ErroTela("Operação não permitida para o status atual", 409)
    servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
    sv = next((dict(s) for s in servicos if s["id"] == rel_id), None)
    if not sv:
        raise ErroTela("Serviço não encontrado", 404)
    return _templates.TemplateResponse(
        request,
        "partials/atendimento/servico_form_editar.html",
        {
            "agendamento_id": agendamento_id,
            "rel_id": rel_id,
            "codigo": sv["codigo"],
            "descricao": sv["descricao"],
            "quantidade": sv["quantidade"],
            "valor_unitario": sv["valor_unitario"],
        },
    )


@router.post("/{agendamento_id}/servicos/{rel_id}/editar", response_class=HTMLResponse)
async def servico_atualizar_valor(
    agendamento_id: int,
    rel_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora(), tem_operadora=bool(ag["operadora_id"]))
    sc = permissoes["servicos_crud"]
    if not sc["pode_editar"]:
        raise ErroTela("Operação não permitida para o status atual", 409)
    form = await request.form()
    try:
        quantidade = conferir_quantidade(max(1, int(form.get("quantidade", "1") or "1")))
        valor = parsear_brl(form.get("valor_unitario") or "0")
    except (ValueError, TypeError):
        servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
        sv = next((dict(s) for s in servicos if s["id"] == rel_id), None)
        if not sv:
            raise ErroTela("Serviço não encontrado", 404) from None
        resp = _templates.TemplateResponse(
            request,
            "partials/atendimento/servico_form_editar.html",
            {
                "agendamento_id": agendamento_id,
                "rel_id": rel_id,
                "codigo": sv["codigo"],
                "descricao": sv["descricao"],
                "quantidade": form.get("quantidade", ""),
                "valor_enviado": form.get("valor_unitario", ""),
                "erro": f"Valores inválidos. {_MSG_LIMITE_QUANTIDADE}",
            },
            status_code=422,
        )
        resp.headers["HX-Retarget"] = "#modal-servico-corpo"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp
    try:
        svc.atualizar_servico_do_agendamento(agendamento_id, rel_id, quantidade, valor, conn, usuario_id=usuario_id)
    except svc.ServicoNaoPermitidoError as e:
        raise ErroTela(str(e), status_code=409) from None
    except ValueError as e:
        # Item 1.123: rel_id de outro agendamento respondia sucesso sem mudar nada.
        raise ErroTela(str(e), status_code=404) from None
    servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
    response = _templates.TemplateResponse(
        request,
        "partials/atendimento/servicos_tabela.html",
        {"servicos": [dict(s) for s in servicos], "agendamento_id": agendamento_id, "sc": sc},
    )
    response.headers["HX-Retarget"] = "#servicos-container"
    response.headers["HX-Reswap"] = "innerHTML"
    response.headers["HX-Trigger"] = "fecharModalServico"
    return response


@router.post("/{agendamento_id}/servicos/{rel_id}/remover", response_class=HTMLResponse)
def servico_remover(
    agendamento_id: int,
    rel_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    sc = permissoes["servicos_crud"]
    if not sc["pode_remover"]:
        raise ErroTela("Operação não permitida para o status atual", 409)
    try:
        svc.remover_servico_do_agendamento(agendamento_id, rel_id, conn, usuario_id=usuario_id)
    except svc.ServicoNaoPermitidoError as e:
        raise ErroTela(str(e), status_code=409) from None
    except ValueError as e:
        # Item 1.123: rel_id de outro agendamento respondia sucesso sem mudar nada.
        raise ErroTela(str(e), status_code=404) from None
    servicos = repo.listar_servicos_agendamento(agendamento_id, conn)
    return _templates.TemplateResponse(
        request,
        "partials/atendimento/servicos_tabela.html",
        {"servicos": [dict(s) for s in servicos], "agendamento_id": agendamento_id, "sc": sc},
    )


@router.post("/{agendamento_id}/reenviar")
def reenviar_mensagem(
    agendamento_id: int,
    tipo_mensagem: Literal["agendamento", "lembrete"] = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    try:
        svc.reenviar_mensagem(agendamento_id, tipo_mensagem, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"enviado": True})


@router.post("/{agendamento_id}/optin-conceder", response_class=HTMLResponse)
async def optin_conceder(
    agendamento_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado.", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    ag_dict = dict(ag)
    if not ag_dict.get("paciente_telefone") or not ag_dict.get("pessoa_id"):
        msg_erro = (
            "Paciente sem telefone cadastrado. Cadastre um telefone para o paciente "
            "e recarregue a página para tentar novamente."
        )
        resp = _templates.TemplateResponse(
            request,
            "partials/atendimento/wapp_acoes_erro.html",
            {"erro": msg_erro},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = "#wapp-acoes"
        resp.headers["HX-Reswap"] = "outerHTML"
        aplicar_toast(resp, erro="Paciente sem telefone cadastrado — não é possível registrar o opt-in.")
        return resp
    ip = origem_do_pedido(request) or None
    try:
        # Item 1.16: conceder_optin confere a mesclagem dentro da transação e registra quem concedeu.
        await optin_manager.conceder_optin(
            ag_dict["pessoa_id"], ag_dict["paciente_telefone"], "manual", ip, conn, usuario_id=usuario_id
        )
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    optin_status = repo_msg.buscar_optin_status(ag_dict["pessoa_id"], ag_dict["paciente_telefone"], conn)
    tem_template_confirmacao = repo_msg.buscar_template_por_finalidade("confirmacao_agendamento", conn) is not None
    tem_template_lembrete = repo_msg.buscar_template_por_finalidade("lembrete_consulta", conn) is not None
    permissoes = svc.calcular_permissoes(
        ag_dict,
        agora(),
        optin_ativo=True,
        tem_template_confirmacao=tem_template_confirmacao,
        tem_template_lembrete=tem_template_lembrete,
    )
    return _templates.TemplateResponse(
        request,
        "partials/atendimento/wapp_acoes.html",
        {
            "agendamento": ag_dict,
            "permissoes": permissoes,
            "optin_status": optin_status,
            "pessoa_id": ag_dict["pessoa_id"],
        },
    )


@router.post("/{agendamento_id}/anexos", response_class=HTMLResponse)
async def upload_anexos(
    agendamento_id: int,
    request: Request,
    arquivos: list[UploadFile] = File(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    if not permissoes["anexos_crud"]["pode_upload"]:
        raise ErroTela("Operação não permitida para o tipo/status atual", 409)
    try:
        await svc.salvar_anexos(agendamento_id, ag["paciente_id"], usuario_id, arquivos, conn)
    except ValueError as e:
        resp = _templates.TemplateResponse(
            request,
            "partials/atendimento/anexos_erro.html",
            {"erro": _esc(str(e))},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = "#anexos-erro"
        resp.headers["HX-Reswap"] = "outerHTML"
        return resp
    anexos = repo.listar_anexos(agendamento_id, conn)
    tabela_html = _templates.env.get_template("partials/atendimento/anexos_tabela.html").render(
        anexos=[dict(a) for a in anexos],
        agendamento_id=agendamento_id,
        pode_gerenciar_anexos=True,
    )
    oob_html = _templates.env.get_template("partials/atendimento/anexos_erro_oob.html").render()
    response = HTMLResponse(tabela_html + oob_html)
    response.headers["HX-Retarget"] = "#anexos-container"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


# Item 1.27: o Perfil Clínico mostra os anexos de todos os agendamentos do paciente.
def _pode_ler_anexos(ag, usuario_id: int, papel: str, conn: sqlite3.Connection) -> bool:
    if eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        return True
    return ag["paciente_id"] is not None and repo_ag.paciente_pertence_a_usuario(ag["paciente_id"], usuario_id, conn)


@router.get("/{agendamento_id}/anexos/{anexo_id}/baixar")
def baixar_anexo(
    agendamento_id: int,
    anexo_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    from pathlib import Path as _Path

    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not _pode_ler_anexos(ag, usuario_id, papel, conn):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    if not permissoes["anexos_crud"]["pode_baixar"]:
        raise ErroTela("Operação não permitida para o tipo atual", 409)
    anexo = repo.buscar_anexo_por_id(anexo_id, conn)
    if not anexo or anexo["agendamento_id"] != agendamento_id:
        raise ErroTela("Anexo não encontrado", 404)
    if not _Path(anexo["caminho_arquivo"]).exists():
        raise ErroTela("Arquivo não encontrado no disco", 404)
    return FileResponse(
        path=anexo["caminho_arquivo"],
        filename=anexo["nome_arquivo_original"],
        media_type=anexo["mime_type"],
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/{agendamento_id}/anexos/{anexo_id}/preview")
def preview_anexo(
    agendamento_id: int,
    anexo_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    from pathlib import Path as _Path

    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not _pode_ler_anexos(ag, usuario_id, papel, conn):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    if not permissoes["anexos_crud"]["pode_baixar"]:
        raise ErroTela("Operação não permitida para o tipo atual", 409)
    anexo = repo.buscar_anexo_por_id(anexo_id, conn)
    if not anexo or anexo["agendamento_id"] != agendamento_id:
        raise ErroTela("Anexo não encontrado", 404)
    if anexo["caminho_preview"] and _Path(anexo["caminho_preview"]).exists():
        return FileResponse(
            path=anexo["caminho_preview"], media_type="image/webp", headers={"Cache-Control": "private, no-store"}
        )
    if not _Path(anexo["caminho_arquivo"]).exists():
        raise ErroTela("Arquivo não encontrado no disco", 404)
    # Item 1.32: a prévia abre no navegador (PDF no visualizador); "baixar" segue como download.
    return FileResponse(
        path=anexo["caminho_arquivo"],
        filename=anexo["nome_arquivo_original"],
        media_type=anexo["mime_type"],
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.delete("/{agendamento_id}/anexos/{anexo_id}", response_class=HTMLResponse)
def remover_anexo(
    agendamento_id: int,
    anexo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ErroTela("Agendamento não encontrado", 404)
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise ErroTela(_MSG_AGENDAMENTO_DE_OUTRO, 403)
    permissoes = svc.calcular_permissoes(dict(ag), agora())
    if not permissoes["anexos_crud"]["pode_remover"]:
        raise ErroTela("Operação não permitida para o tipo/status atual", 409)
    try:
        svc.excluir_anexo(agendamento_id, anexo_id, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        # Item 1.106: o serviço só recusa anexo que não existe ou é de outro agendamento.
        raise ErroTela(str(e), status_code=404) from None
    anexos = repo.listar_anexos(agendamento_id, conn)
    tabela_html = _templates.env.get_template("partials/atendimento/anexos_tabela.html").render(
        anexos=[dict(a) for a in anexos],
        agendamento_id=agendamento_id,
        pode_gerenciar_anexos=True,
    )
    oob_html = _templates.env.get_template("partials/atendimento/anexos_erro_oob.html").render()
    response = HTMLResponse(tabela_html + oob_html)
    response.headers["HX-Retarget"] = "#anexos-container"
    response.headers["HX-Reswap"] = "innerHTML"
    return response
