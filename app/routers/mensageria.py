import json
import re
import sqlite3
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import get_current_user, get_db, get_papel_usuario, origem_do_pedido, papel_permitido
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.marca import nome_sistema
from app.repositories import mensageria as repo
from app.repositories import pessoas as repo_pessoas
from app.services import mensageria as svc
from app.services import pessoas as svc_pessoas
from app.services import pessoas_duplicidade as svc_duplicidade
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services import profissional as svc_prof
from app.services import whatsapp_config as svc_wapp_config
from app.utils import (
    aplicar_toast,
    formatar_nome_curto,
    paginar,
    query_int_opcional,
    resolver_page_size,
    sanitizar_periodo,
)
from app.whatsapp import audit_log, midias, optin_manager, templates_sync
from app.whatsapp.exceptions import WappError
from app.whatsapp.finalidades import (
    CONTRATO_VARIAVEIS,
    FINALIDADES_COM_TEMPLATE,
    contar_variaveis_body,
    finalidade_label,
)
from app.whatsapp.phone_validator import normalizar_e164

router = APIRouter()
_templates = make_templates()

_STATUS_VALIDOS = frozenset({"pendente", "processando", "enviado", "falhou", "cancelado"})
_STATUS_EDITAVEIS = frozenset({"pendente"})

_STATUS_LABELS = {
    "pendente": "Pendente",
    "processando": "Processando",
    "enviado": "Enviado",
    "falhou": "Falhou",
    "cancelado": "Cancelado",
}


def _normalizar_status(raw: list[str]) -> list[str]:
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s and s in _STATUS_VALIDOS:
                result.append(s)
    return result


_SITUACAO_LABELS = {"ativo": "Ativo", "revogado": "Revogado"}
_SITUACOES_VALIDAS = frozenset({"ativo", "revogado"})


def _normalizar_situacao(raw: list[str]) -> list[str]:
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s and s in _SITUACOES_VALIDAS:
                result.append(s)
    return result


def _ctx_optin(q: str, situacao_raw: list[str], situacao_tocado: bool = False) -> dict:
    situacao_list = _normalizar_situacao(situacao_raw)
    return {
        "q": q,
        "situacao_selecionadas": situacao_list,
        "situacao_tocado": situacao_tocado,
        "situacao_labels": _SITUACAO_LABELS,
        "_situacao_list": situacao_list,
    }


# Item 3.36: o selo do número de mais de uma pessoa, como nas listas de pessoas (a tela é só de gestor).
def _com_numero_compartilhado(registros: list, conn: sqlite3.Connection) -> list[dict]:
    linhas = [dict(r) for r in registros]
    return repo_pessoas.anexar_outras_pessoas_com_numero(linhas, "pessoa_id", conn, campo_telefone="numero_telefone")


def _ctx_base(q, status_raw, data_inicio, data_fim, status_tocado: bool = False) -> dict:
    status_list = _normalizar_status(status_raw)
    return {
        "q": q,
        "status_selecionados": status_list,
        "status_tocado": status_tocado,
        "data_inicio": data_inicio or "",
        "data_fim": data_fim or "",
        "_status_list": status_list,
        "status_labels": _STATUS_LABELS,
        "status_editaveis": _STATUS_EDITAVEIS,
    }


def _qs_retorno_fila(
    ret_page: int,
    ret_q: str,
    ret_q_profissional: str,
    ret_status: list[str],
    ret_status_tocado: bool,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
    prefixo: str = "ret_",
) -> str:
    pares = [(f"{prefixo}page", ret_page or 1), (f"{prefixo}page_size", resolver_page_size(ret_page_size))]
    if ret_q:
        pares.append((f"{prefixo}q", ret_q))
    if ret_q_profissional:
        pares.append((f"{prefixo}q_profissional", ret_q_profissional))
    for s in ret_status:
        if s:
            pares.append((f"{prefixo}status", s))
    if ret_status_tocado:
        pares.append((f"{prefixo}status_tocado", "1"))
    if ret_data_inicio:
        pares.append((f"{prefixo}data_inicio", ret_data_inicio))
    if ret_data_fim:
        pares.append((f"{prefixo}data_fim", ret_data_fim))
    return urlencode(pares)


def _cancel_url_fila_lista(
    msg_id: int | None,
    ret_page: int,
    ret_q: str,
    ret_q_profissional: str,
    ret_status: list[str],
    ret_status_tocado: bool,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    anchor = f"_anchor=msg-row-{msg_id}" if msg_id else ""
    if not ret_page:
        return f"/mensageria/fila?{anchor}" if anchor else "/mensageria/fila"
    qs = _qs_retorno_fila(
        ret_page,
        ret_q,
        ret_q_profissional,
        ret_status,
        ret_status_tocado,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
        prefixo="",
    )
    return f"/mensageria/fila?{qs}&{anchor}" if anchor else f"/mensageria/fila?{qs}"


# Item 17.42: "Responder" da lista de mensagens recebidas volta a ela (Cancelar e depois de enviar).
def _url_recebidas(ret_page: int, ret_data_inicio: str, ret_data_fim: str, ret_page_size: int | None) -> str:
    if not ret_page:
        return "/mensageria/mensagens-recebidas/"
    pares = [("page", ret_page), ("page_size", resolver_page_size(ret_page_size))]
    if ret_data_inicio:
        pares.append(("data_inicio", ret_data_inicio))
    if ret_data_fim:
        pares.append(("data_fim", ret_data_fim))
    return f"/mensageria/mensagens-recebidas/?{urlencode(pares)}"


def _cancel_url_fila_detalhe(
    msg_id: int,
    ret_page: int,
    ret_q: str,
    ret_q_profissional: str,
    ret_status: list[str],
    ret_status_tocado: bool,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    if not ret_page:
        return f"/mensageria/fila/{msg_id}/ver"
    qs = _qs_retorno_fila(
        ret_page,
        ret_q,
        ret_q_profissional,
        ret_status,
        ret_status_tocado,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
    )
    return f"/mensageria/fila/{msg_id}/ver?{qs}"


def _editar_url_fila(
    msg_id: int,
    ret_page: int,
    ret_q: str,
    ret_q_profissional: str,
    ret_status: list[str],
    ret_status_tocado: bool,
    ret_data_inicio: str,
    ret_data_fim: str,
    ret_page_size: int | None,
) -> str:
    if not ret_page:
        return f"/mensageria/fila/{msg_id}/editar"
    qs = _qs_retorno_fila(
        ret_page,
        ret_q,
        ret_q_profissional,
        ret_status,
        ret_status_tocado,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
    )
    return f"/mensageria/fila/{msg_id}/editar?{qs}"


# ── Endpoints estáticos ───────────────────────────────────────────────────────


@router.get("/fila/buscar", response_class=HTMLResponse)
def fila_buscar(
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
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_base(q, status, data_inicio, data_fim, status_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_fila(
        q or None,
        ctx["_status_list"],
        data_inicio or None,
        data_fim or None,
        conn,
        status_tocado=status_tocado,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    mensagens = repo.listar_fila_paginada(
        q or None,
        ctx["_status_list"],
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        status_tocado=status_tocado,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/mensageria/lista.html",
        {**ctx, "q_profissional": q_profissional, "mensagens": [dict(m) for m in mensagens], "paginacao": paginacao},
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


def _prefill_pessoa(pessoa_id: int | None, conn: sqlite3.Connection) -> dict | None:
    row = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn) if pessoa_id else None
    if not row:
        return None
    return {"id": row["id"], "nome_completo": row["nome_completo"], "telefone": row["telefone"]}


@router.get("/fila/nova", response_class=HTMLResponse)
def fila_nova_form(
    request: Request,
    pessoa_id: str = "",
    mensagem_recebida_id: str = "",
    ret_source: str = "",
    ret_page: int = 0,
    ret_q: str = "",
    ret_q_profissional: str = "",
    ret_status: list[str] = Query(default=[]),
    ret_status_tocado: bool = Query(default=False),
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    pessoa_id = query_int_opcional(pessoa_id)
    prefill_pessoa = _prefill_pessoa(pessoa_id, conn)
    profissionais = svc_prof.listar_ativos(conn) if papel != "profissional" else []
    usuario_id_padrao = usuario_id if any(p["usuario_id"] == usuario_id for p in profissionais) else ""
    profissional_nome_inicial = ""
    if usuario_id_padrao:
        prof = next((p for p in profissionais if p["usuario_id"] == usuario_id_padrao), None)
        if prof:
            profissional_nome_inicial = formatar_nome_curto(prof["nome_completo"])
            if prof["identidade"]:
                profissional_nome_inicial += f" — {prof['identidade']}"

    if query_int_opcional(mensagem_recebida_id):
        finalidade = "mensagem_resposta"
        template_configurado = True
    else:
        finalidade = "mensagem_livre"
        template_configurado = repo.buscar_template_por_finalidade("mensagem_livre", conn) is not None

    if ret_source == "recebidas":
        cancel_url = _url_recebidas(ret_page, ret_data_inicio, ret_data_fim, ret_page_size)
    else:
        cancel_url = _cancel_url_fila_lista(
            None,
            ret_page,
            ret_q,
            ret_q_profissional,
            ret_status,
            ret_status_tocado,
            ret_data_inicio,
            ret_data_fim,
            ret_page_size,
        )
    return _templates.TemplateResponse(
        request,
        "mensageria/fila/form.html",
        {
            "mensagem": None,
            "erro": None,
            "status_labels": _STATUS_LABELS,
            "prefill_numero": repo.buscar_numero_da_recebida(query_int_opcional(mensagem_recebida_id), conn),
            "prefill_pessoa": prefill_pessoa,
            "papel": papel,
            "profissionais": profissionais,
            "usuario_id_responsavel_padrao": usuario_id_padrao,
            "profissional_nome_inicial": profissional_nome_inicial,
            "finalidade": finalidade,
            "template_configurado": template_configurado,
            "cancel_url": cancel_url,
            "ret_source": ret_source,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_q_profissional": ret_q_profissional,
            "ret_status": ret_status,
            "ret_status_tocado": ret_status_tocado,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/fila/nova")
async def fila_nova_post(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    form = await request.form()
    try:
        pessoa_id = int(form["pessoa_id"]) if form.get("pessoa_id") else None
    except ValueError:
        pessoa_id = None
    finalidade = form.get("finalidade") or "mensagem_livre"
    dados = {
        "numero_destino": form.get("numero_destino", ""),
        "corpo": form.get("corpo", ""),
        "finalidade": finalidade,
        "agendado_para": form.get("agendado_para") or None,
        "pessoa_id": pessoa_id,
        "usuario_id_responsavel": form.get("usuario_id_responsavel") or "",
    }
    try:
        _ret_page = int(form.get("ret_page") or 0)
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    _ret_q_profissional = form.get("ret_q_profissional", "")
    _ret_status = form.getlist("ret_status")
    _ret_status_tocado = form.get("ret_status_tocado") == "1"
    _ret_data_inicio = form.get("ret_data_inicio", "")
    _ret_data_fim = form.get("ret_data_fim", "")
    try:
        _ret_page_size = int(form.get("ret_page_size") or 0)
    except ValueError:
        _ret_page_size = 0
    _ret_source = form.get("ret_source", "")
    if _ret_source == "recebidas":
        cancel_url = _url_recebidas(_ret_page, _ret_data_inicio, _ret_data_fim, _ret_page_size)
    else:
        cancel_url = _cancel_url_fila_lista(
            None,
            _ret_page,
            _ret_q,
            _ret_q_profissional,
            _ret_status,
            _ret_status_tocado,
            _ret_data_inicio,
            _ret_data_fim,
            _ret_page_size,
        )
    try:
        svc_duplicidade.exigir_busca_confere(form.get("q"), pessoa_id, conn)
        usuario_responsavel_id = svc_prof.resolver_usuario_responsavel(
            usuario_id, papel, form.get("usuario_id_responsavel"), conn
        )
        await svc.criar(dados, usuario_responsavel_id, conn)
    except ValueError as exc:
        # O número veio do cadastro descartado e sai junto.
        if str(exc) in svc_duplicidade.MSGS_ESCOLHA_DESCARTADA:
            dados.update(pessoa_id=None, numero_destino="")
        profissionais = svc_prof.listar_ativos(conn) if papel != "profissional" else []
        profissional_nome_inicial = ""
        usuario_id_responsavel_padrao = ""
        try:
            usuario_id_form = int(dados.get("usuario_id_responsavel") or "")
        except ValueError:
            usuario_id_form = None
        if usuario_id_form:
            prof = next((p for p in profissionais if p["usuario_id"] == usuario_id_form), None)
            if prof:
                usuario_id_responsavel_padrao = str(usuario_id_form)
                profissional_nome_inicial = formatar_nome_curto(prof["nome_completo"])
                if prof["identidade"]:
                    profissional_nome_inicial += f" — {prof['identidade']}"
        template_configurado = (
            True
            if finalidade == "mensagem_resposta"
            else repo.buscar_template_por_finalidade("mensagem_livre", conn) is not None
        )
        return _templates.TemplateResponse(
            request,
            "mensageria/fila/form.html",
            {
                "mensagem": dados,
                "erro": str(exc),
                "status_labels": _STATUS_LABELS,
                "prefill_numero": dados["numero_destino"] or None,
                "busca_pessoa": form.get("q"),
                "prefill_pessoa": _prefill_pessoa(dados["pessoa_id"], conn),
                "papel": papel,
                "profissionais": profissionais,
                "usuario_id_responsavel_padrao": usuario_id_responsavel_padrao,
                "profissional_nome_inicial": profissional_nome_inicial,
                "finalidade": finalidade,
                "template_configurado": template_configurado,
                "cancel_url": cancel_url,
                "ret_source": _ret_source,
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_q_profissional": _ret_q_profissional,
                "ret_status": _ret_status,
                "ret_status_tocado": _ret_status_tocado,
                "ret_data_inicio": _ret_data_inicio,
                "ret_data_fim": _ret_data_fim,
                "ret_page_size": _ret_page_size,
            },
            status_code=422,
        )
    return RedirectResponse(cancel_url, status_code=303)


# ── Endpoints paramétricos ────────────────────────────────────────────────────


@router.get("/fila/{id}/ver", response_class=HTMLResponse)
def fila_ver(
    request: Request,
    id: int,
    ret_page: int = 0,
    ret_q: str = "",
    ret_q_profissional: str = "",
    ret_status: list[str] = Query(default=[]),
    ret_status_tocado: bool = Query(default=False),
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    msg = repo.buscar_mensagem_por_id(id, conn)
    if msg is None:
        raise ErroTela("Mensagem não encontrada.", 404)
    msg_dict = dict(msg)
    mensagem_preview = svc.montar_preview_mensagem(msg_dict, conn)
    voltar_url = _cancel_url_fila_lista(
        id,
        ret_page,
        ret_q,
        ret_q_profissional,
        ret_status,
        ret_status_tocado,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
    )
    editar_url = _editar_url_fila(
        id,
        ret_page,
        ret_q,
        ret_q_profissional,
        ret_status,
        ret_status_tocado,
        ret_data_inicio,
        ret_data_fim,
        ret_page_size,
    )
    return _templates.TemplateResponse(
        request,
        "mensageria/fila/detalhe.html",
        {
            "msg": msg_dict,
            "status_labels": _STATUS_LABELS,
            "status_editaveis": _STATUS_EDITAVEIS,
            "mensagem_preview": mensagem_preview,
            "voltar_url": voltar_url,
            "editar_url": editar_url,
        },
    )


@router.get("/fila/{id}/editar", response_class=HTMLResponse)
def fila_editar_form(
    request: Request,
    id: int,
    ret_page: int = 0,
    ret_q: str = "",
    ret_q_profissional: str = "",
    ret_status: list[str] = Query(default=[]),
    ret_status_tocado: bool = Query(default=False),
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    msg = repo.buscar_mensagem_por_id(id, conn)
    if msg is None or msg["status"] not in _STATUS_EDITAVEIS or msg["wamid"]:
        raise ErroTela("Esta mensagem não pode ser editada.", 403)
    msg_dict = dict(msg)
    templates_lista = repo.listar_templates_aprovados(conn)
    mensagem_preview = svc.montar_preview_mensagem(msg_dict, conn)
    return _templates.TemplateResponse(
        request,
        "mensageria/fila/form.html",
        {
            "templates": [dict(t) for t in templates_lista],
            "mensagem": msg_dict,
            "erro": None,
            "status_labels": _STATUS_LABELS,
            "mensagem_preview": mensagem_preview,
            "cancel_url": _cancel_url_fila_detalhe(
                id,
                ret_page,
                ret_q,
                ret_q_profissional,
                ret_status,
                ret_status_tocado,
                ret_data_inicio,
                ret_data_fim,
                ret_page_size,
            ),
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_q_profissional": ret_q_profissional,
            "ret_status": ret_status,
            "ret_status_tocado": ret_status_tocado,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
            "ret_page_size": ret_page_size,
        },
    )


@router.post("/fila/{id}/editar")
async def fila_editar_post(
    request: Request,
    id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    nova_data = form.get("agendado_para", "")
    try:
        _ret_page = int(form.get("ret_page") or 0)
    except ValueError:
        _ret_page = 0
    _ret_q = form.get("ret_q", "")
    _ret_q_profissional = form.get("ret_q_profissional", "")
    _ret_status = form.getlist("ret_status")
    _ret_status_tocado = form.get("ret_status_tocado") == "1"
    _ret_data_inicio = form.get("ret_data_inicio", "")
    _ret_data_fim = form.get("ret_data_fim", "")
    try:
        _ret_page_size = int(form.get("ret_page_size") or 0)
    except ValueError:
        _ret_page_size = 0
    # Item 1.106: mensagem que deixou de ser pendente não reabre o editor; a abertura já dá 403.
    msg = repo.buscar_mensagem_por_id(id, conn)
    if msg is None:
        raise ErroTela("Mensagem não encontrada.", 404)
    if msg["status"] not in _STATUS_EDITAVEIS or msg["wamid"]:
        raise ErroTela("Esta mensagem não pode ser editada.", 403)
    try:
        svc.reagendar(id, nova_data, conn, usuario_id=usuario_id)
    except ValueError as exc:
        msg = repo.buscar_mensagem_por_id(id, conn)
        if msg is None:
            raise ErroTela("Mensagem não encontrada.", 404) from None
        templates_lista = repo.listar_templates_aprovados(conn)
        return _templates.TemplateResponse(
            request,
            "mensageria/fila/form.html",
            {
                "templates": [dict(t) for t in templates_lista],
                "mensagem": {**dict(msg), "agendado_para": nova_data},
                "erro": str(exc),
                "status_labels": _STATUS_LABELS,
                "mensagem_preview": svc.montar_preview_mensagem(dict(msg), conn),
                "cancel_url": _cancel_url_fila_detalhe(
                    id,
                    _ret_page,
                    _ret_q,
                    _ret_q_profissional,
                    _ret_status,
                    _ret_status_tocado,
                    _ret_data_inicio,
                    _ret_data_fim,
                    _ret_page_size,
                ),
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_q_profissional": _ret_q_profissional,
                "ret_status": _ret_status,
                "ret_status_tocado": _ret_status_tocado,
                "ret_data_inicio": _ret_data_inicio,
                "ret_data_fim": _ret_data_fim,
                "ret_page_size": _ret_page_size,
            },
            status_code=422,
        )
    url = _cancel_url_fila_lista(
        id,
        _ret_page,
        _ret_q,
        _ret_q_profissional,
        _ret_status,
        _ret_status_tocado,
        _ret_data_inicio,
        _ret_data_fim,
        _ret_page_size,
    )
    return RedirectResponse(url, status_code=303)


@router.post("/fila/{id}/cancelar")
def fila_cancelar(
    id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.cancelar(id, conn, usuario_id=usuario_id)
    except ValueError as exc:
        raise ErroTela(str(exc), status_code=status_da_recusa(exc)) from None
    return RedirectResponse("/mensageria/fila", status_code=303)


# ── Página completa (por último) ──────────────────────────────────────────────


@router.get("/fila", response_class=HTMLResponse)
def fila_index(
    request: Request,
    q: str = "",
    q_profissional: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_base(q, status, data_inicio, data_fim, status_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_fila(
        q or None,
        ctx["_status_list"],
        data_inicio or None,
        data_fim or None,
        conn,
        status_tocado=status_tocado,
        busca_profissional=q_profissional or None,
    )
    paginacao = paginar(total, page, page_size_resolvido)
    mensagens = repo.listar_fila_paginada(
        q or None,
        ctx["_status_list"],
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        status_tocado=status_tocado,
        busca_profissional=q_profissional or None,
    )
    resposta = _templates.TemplateResponse(
        request,
        "mensageria/fila/index.html",
        {**ctx, "q_profissional": q_profissional, "mensagens": [dict(m) for m in mensagens], "paginacao": paginacao},
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


# ── Endpoints opt-in ─────────────────────────────────────────────────────────


@router.get("/optin/buscar", response_class=HTMLResponse)
def optin_buscar(
    request: Request,
    q: str = "",
    situacao: list[str] = Query(default=[]),
    situacao_tocado: bool = Query(default=False),
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _ctx_optin(q, situacao, situacao_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_optin_paginada(
        q or None,
        ctx["_situacao_list"],
        conn,
        situacao_tocado=situacao_tocado,
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    registros = repo.listar_optin_paginada(
        q or None,
        ctx["_situacao_list"],
        paginacao["offset"],
        page_size_resolvido,
        conn,
        situacao_tocado=situacao_tocado,
    )
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/optin_lista.html",
        {**ctx, "registros": _com_numero_compartilhado(registros, conn), "paginacao": paginacao},
    )


@router.post("/optin/conceder")
async def optin_conceder(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    raw_pessoa_id = form.get("pessoa_id")
    if not raw_pessoa_id:
        raise ErroTela("pessoa_id obrigatório", 422)
    try:
        pessoa_id = int(raw_pessoa_id)
    except ValueError:
        raise ErroTela("pessoa_id inválido", 422) from None
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    if not repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn):
        raise ErroTela("Pessoa não encontrada", 404)
    numero = (form.get("numero") or "").strip()
    if not numero:
        raise ErroTela("numero obrigatório", 422)
    ip = origem_do_pedido(request) or None
    try:
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        await optin_manager.conceder_optin(pessoa_id, numero, "manual", ip, conn, usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"ok": True})


@router.post("/optin/revogar")
async def optin_revogar(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    raw_pessoa_id = form.get("pessoa_id")
    if not raw_pessoa_id:
        raise ErroTela("pessoa_id obrigatório", 422)
    try:
        pessoa_id = int(raw_pessoa_id)
    except ValueError:
        raise ErroTela("pessoa_id inválido", 422) from None
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    if not repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn):
        raise ErroTela("Pessoa não encontrada", 404)
    numero = (form.get("numero") or "").strip()
    if not numero:
        raise ErroTela("numero obrigatório", 422)
    motivo = (form.get("motivo") or "").strip() or None
    try:
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        await optin_manager.revogar_optin(pessoa_id, numero, motivo, conn, usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return JSONResponse({"ok": True})


@router.get("/optin/", response_class=HTMLResponse)
def optin_index(
    request: Request,
    q: str = "",
    situacao: list[str] = Query(default=[]),
    situacao_tocado: bool = Query(default=False),
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _ctx_optin(q, situacao, situacao_tocado)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_optin_paginada(
        q or None,
        ctx["_situacao_list"],
        conn,
        situacao_tocado=situacao_tocado,
    )
    paginacao = paginar(total, page, page_size_resolvido)
    registros = repo.listar_optin_paginada(
        q or None,
        ctx["_situacao_list"],
        paginacao["offset"],
        page_size_resolvido,
        conn,
        situacao_tocado=situacao_tocado,
    )
    return _templates.TemplateResponse(
        request,
        "mensageria/optin/index.html",
        {**ctx, "registros": _com_numero_compartilhado(registros, conn), "paginacao": paginacao},
    )


# ── Audit Log ────────────────────────────────────────────────────────────────


@router.get("/audit-log/buscar", response_class=HTMLResponse)
def audit_log_buscar(
    request: Request,
    acao: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    mensagem_fila_id: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    mensagem_fila_id = query_int_opcional(mensagem_fila_id)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_audit_log(acao or None, data_inicio or None, data_fim or None, conn, mensagem_fila_id)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    registros = repo.listar_audit_log_paginado(
        acao or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        mensagem_fila_id,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/mensageria/audit_log_lista.html",
        {
            "registros": [dict(r) for r in registros],
            "paginacao": paginacao,
            "acao": acao,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/audit-log/", response_class=HTMLResponse)
def audit_log_index(
    request: Request,
    acao: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    mensagem_fila_id: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    mensagem_fila_id = query_int_opcional(mensagem_fila_id)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_audit_log(acao or None, data_inicio or None, data_fim or None, conn, mensagem_fila_id)
    paginacao = paginar(total, page, page_size_resolvido)
    registros = repo.listar_audit_log_paginado(
        acao or None,
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        mensagem_fila_id,
    )
    resposta = _templates.TemplateResponse(
        request,
        "mensageria/audit-log/index.html",
        {
            "registros": [dict(r) for r in registros],
            "paginacao": paginacao,
            "acao": acao,
            "acoes_auditoria": audit_log.ACOES,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "mensagem_fila_id": mensagem_fila_id,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


# ── Mensagens Recebidas ───────────────────────────────────────────────────────


@router.get("/mensagens-recebidas/buscar", response_class=HTMLResponse)
def mensagens_recebidas_buscar(
    request: Request,
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_mensagens_recebidas(data_inicio or None, data_fim or None, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    mensagens = repo.listar_mensagens_recebidas_paginada(
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/mensageria/mensagens_recebidas_lista.html",
        {
            "mensagens": [dict(m) for m in mensagens],
            "paginacao": paginacao,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get("/mensagens-recebidas/", response_class=HTMLResponse)
def mensagens_recebidas_index(
    request: Request,
    data_inicio: str = "",
    data_fim: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_mensagens_recebidas(data_inicio or None, data_fim or None, conn)
    paginacao = paginar(total, page, page_size_resolvido)
    mensagens = repo.listar_mensagens_recebidas_paginada(
        data_inicio or None,
        data_fim or None,
        paginacao["offset"],
        page_size_resolvido,
        conn,
    )
    resposta = _templates.TemplateResponse(
        request,
        "mensageria/mensagens-recebidas/index.html",
        {
            "mensagens": [dict(m) for m in mensagens],
            "paginacao": paginacao,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


# ── Chat (WhatsApp Web) ────────────────────────────────────────────────────────


# Página de contatos do chat abre com mais itens por padrão que o resto
# do sistema (10 em vez de PAGE_SIZE_PADRAO=5) — pedido explícito,
# restrito a este funil (_ctx_chat_lista). PAGE_SIZE_PADRAO global e as
# demais ~14 listas do sistema não mudam.
CHAT_PAGE_SIZE_PADRAO = 10


def _ctx_chat_lista(
    busca: str | None,
    page: int,
    page_size: int | None,
    conn: sqlite3.Connection,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size, padrao=CHAT_PAGE_SIZE_PADRAO)
    total = repo.contar_conversas(busca, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    conversas = repo.listar_conversas(busca, paginacao["offset"], page_size_resolvido, conn)
    lista = [dict(c) for c in conversas]
    for c in lista:
        c["previa"] = c["previa"] or svc.rotulo_recebida(c["tipo"])
    return {"conversas": lista, "paginacao": paginacao, "q": busca or ""}


def _render_chat_lista_oob(conn: sqlite3.Connection, page_size: int | None = None) -> str:
    """Re-renderiza a lista de conversas inteira (OOB) — usado após enviar uma
    mensagem para refletir a nova prévia/ordem por atividade mais recente
    (E3.4/E3.6), no mesmo padrão de re-leitura do estado real do banco já
    usado por `_renderizar_lista_e_alerta`."""
    ctx = _ctx_chat_lista(None, 1, page_size, conn)
    corpo = _templates.env.get_template("partials/mensageria/chat_contatos.html").render(**ctx)
    return f'<div id="chat-lista-contatos" hx-swap-oob="innerHTML">{corpo}</div>'


@router.get("/chat", response_class=HTMLResponse)
def chat_index(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _ctx_chat_lista(None, 1, None, conn)
    return _templates.TemplateResponse(
        request,
        "mensageria/chat/index.html",
        {**ctx, "conversa": None, "chave_ativa": None},
    )


@router.get("/chat/drawer", response_class=HTMLResponse)
def chat_drawer(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _ctx_chat_lista(None, 1, None, conn)
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/chat_drawer.html",
        {**ctx, "conversa": None, "chave_ativa": None},
    )


@router.get("/chat/buscar", response_class=HTMLResponse)
def chat_buscar(
    request: Request,
    q: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _ctx_chat_lista(q or None, page, page_size, conn, primeiro_registro)
    return _templates.TemplateResponse(request, "partials/mensageria/chat_contatos.html", ctx)


@router.get("/chat/nao-lidas", response_class=HTMLResponse)
def chat_nao_lidas(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    total = repo.contar_recebidas_nao_lidas(conn)
    return _templates.TemplateResponse(request, "partials/mensageria/chat_nao_lidas.html", {"total": total})


# Polling de 30 s (item 3.15): só as bolhas; o rodapé vai por OOB quando a janela muda, com o texto digitado (1.116).
def _render_chat_polling(conversa: dict, janela: str, corpo: str = "") -> str:
    html = _templates.env.get_template("partials/mensageria/chat_thread_mensagens.html").render(conversa=conversa)
    if janela != ("1" if conversa["janela_aberta"] else "0"):
        rodape = _templates.env.get_template("partials/mensageria/chat_rodape.html")
        html += rodape.render(conversa=conversa, oob=True, corpo_guardado=corpo)
    return html


# Item 3.45: o telefone vai no corpo do pedido, não na URL (log de acesso).
@router.post("/chat/conversa", response_class=HTMLResponse)
def chat_conversa(
    request: Request,
    background_tasks: BackgroundTasks,
    pessoa_id: str = Form(default=""),
    numero: str = Form(default=""),
    parcial: str = Form(default=""),
    janela: str = Form(default=""),
    bsuid: str = Form(default=""),
    corpo: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pid = query_int_opcional(pessoa_id)
    num = numero or None
    if pid and not num:
        pessoa = repo_pessoas.buscar_pessoa_por_id(pid, conn)
        if pessoa and pessoa["telefone"]:
            try:
                num = normalizar_e164(pessoa["telefone"])
            except ValueError:
                num = None
    if not pid and not num and bsuid:
        conversa = svc.obter_conversa_sem_numero(bsuid, conn)
    elif not pid and not num:
        raise ErroTela("Conversa não encontrada.", 404)
    elif pid and not num:
        raise ErroTela("Pessoa sem telefone válido cadastrado.", 404)
    else:
        conversa = svc.obter_conversa(pid, num, usuario_id, conn)
    if parcial == "1":
        response = HTMLResponse(_render_chat_polling(conversa, janela, corpo))
    else:
        response = _templates.TemplateResponse(request, "partials/mensageria/chat_painel.html", {"conversa": conversa})
    if conversa.get("bsuid"):
        lidas, wamid = svc.marcar_conversa_sem_numero_lida(bsuid, conn)
    else:
        lidas, wamid = svc.marcar_conversa_lida(pid, num, conn)
    if lidas:
        response.headers["HX-Trigger"] = "chatLido"
    config = svc_wapp_config.obter_ativa(conn) if wamid else None
    if config:
        background_tasks.add_task(svc.confirmar_leitura_na_meta, wamid, config)
    return response


# Item 3.44: só o QiON entrega o arquivo (login e papel do router); tipo fora da lista segura sempre vai como download.
@router.get("/chat/midia/{recebida_id}")
def chat_midia(
    recebida_id: int,
    baixar: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    recebida = repo.buscar_midia_baixada(recebida_id, conn)
    arquivo = midias.caminho_absoluto(recebida["midia_caminho"]) if recebida else None
    if not arquivo:
        raise ErroTela("Arquivo não encontrado.", 404)
    mime = recebida["midia_mime"]
    abre = midias.abre_na_pagina(mime) and not baixar
    return FileResponse(
        path=arquivo,
        filename=recebida["midia_nome"] or f"whatsapp-{recebida_id}{midias.extensao(mime, None)}",
        media_type=midias.mime_base(mime) if midias.abre_na_pagina(mime) else "application/octet-stream",
        content_disposition_type="inline" if abre else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.post("/chat/responder", response_class=HTMLResponse)
async def chat_responder(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    try:
        pessoa_id = int(form["pessoa_id"]) if form.get("pessoa_id") else None
    except ValueError:
        pessoa_id = None
    page_size = query_int_opcional(form.get("page_size", ""))
    bsuid = form.get("bsuid", "")
    dados = {
        "pessoa_id": pessoa_id,
        "numero_destino": form.get("numero_destino", ""),
        "corpo": form.get("corpo", ""),
        "finalidade": "mensagem_resposta",
    }
    try:
        if bsuid and not pessoa_id and not dados["numero_destino"]:
            # Item 3.28: conversa sem número; a resposta vai pelo BSUID, só com a janela de 24 h aberta.
            msg_id = svc.criar_resposta_sem_numero(bsuid, dados["corpo"], usuario_id, conn)
        else:
            svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
            msg_id = await svc.criar(dados, usuario_id, conn)
    except ValueError as exc:  # noqa: BR6 — erro via hx-swap-oob em #chat-responder-erro, div fixo acima do form
        alerta = _templates.env.get_template("partials/mensageria/chat_alerta.html").render(mensagem=str(exc))
        return HTMLResponse(alerta)
    return _resposta_bolha_enviada(msg_id, page_size, conn)


def _resposta_bolha_enviada(msg_id: int, page_size: int | None, conn: sqlite3.Connection) -> HTMLResponse:
    msg = dict(repo.buscar_mensagem_por_id(msg_id, conn))
    msg["direcao"] = "saida"
    msg["preview"] = svc.montar_preview_mensagem(msg, conn)
    bolha = _templates.env.get_template("partials/mensageria/chat_mensagem.html").render(msg=msg)
    alerta = _templates.env.get_template("partials/mensageria/chat_alerta.html").render(mensagem="")
    response = HTMLResponse(bolha + alerta + _render_chat_lista_oob(conn, page_size))
    # Sinaliza sucesso ao JS (limpar o textarea) — resposta HTML sempre 200,
    # inclusive no caminho de erro acima, então o status por si só não distingue.
    response.headers["HX-Trigger"] = "chatMensagemEnviada"
    return response


# Item 3.28: pede o número a quem escreveu sem número, pelo botão da Meta (mensagem interativa, janela de 24 h).
@router.post("/chat/pedir-numero", response_class=HTMLResponse)
def chat_pedir_numero(
    bsuid: str = Form(default=""),
    page_size: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        msg_id = svc.criar_resposta_sem_numero(bsuid, "", usuario_id, conn, pede_numero=True)
    except ValueError as exc:  # noqa: BR6 — erro via hx-swap-oob em #chat-responder-erro, div fixo acima do form
        alerta = _templates.env.get_template("partials/mensageria/chat_alerta.html").render(mensagem=str(exc))
        return HTMLResponse(alerta)
    return _resposta_bolha_enviada(msg_id, query_int_opcional(page_size), conn)


# Contexto da pessoa no modal "Nova mensagem", com o widget de consentimento (partials/pessoas/optin_widget.html).
def _ctx_pessoa_modal(pessoa_id: int | None, conn: sqlite3.Connection) -> dict:
    row = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn) if pessoa_id else None
    if not row:
        return {"prefill_pessoa": None, "pessoa_id": None, "telefone": None, "optin_status": None, "nome": None}
    return {
        "prefill_pessoa": {"id": row["id"], "nome_completo": row["nome_completo"], "telefone": row["telefone"]},
        "pessoa_id": row["id"],
        "telefone": row["telefone"],
        "optin_status": repo.buscar_optin_status(row["id"], row["telefone"], conn) if row["telefone"] else None,
        "nome": row["nome_completo"],
    }


@router.get("/chat/nova-mensagem", response_class=HTMLResponse)
def chat_nova_mensagem_form(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    return _modal_nova_mensagem(request, None, "", usuario_id, conn, papel)


# Item 3.45: "Nova mensagem" de uma conversa leva o telefone no corpo do pedido, não na URL.
@router.post("/chat/nova-mensagem/abrir", response_class=HTMLResponse)
def chat_nova_mensagem_abrir(
    request: Request,
    pessoa_id: str = Form(default=""),
    numero: str = Form(default=""),
    corpo: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    return _modal_nova_mensagem(request, query_int_opcional(pessoa_id), numero, usuario_id, conn, papel, corpo)


def _modal_nova_mensagem(
    request: Request, pid: int | None, numero: str, usuario_id: int, conn, papel: str, corpo: str = ""
):
    profissionais = svc_prof.listar_ativos(conn) if papel != "profissional" else []
    usuario_id_padrao = usuario_id if any(p["usuario_id"] == usuario_id for p in profissionais) else ""
    profissional_nome_inicial = ""
    if usuario_id_padrao:
        prof = next((p for p in profissionais if p["usuario_id"] == usuario_id_padrao), None)
        if prof:
            profissional_nome_inicial = formatar_nome_curto(prof["nome_completo"])
            if prof["identidade"]:
                profissional_nome_inicial += f" — {prof['identidade']}"
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/chat_modal_nova_mensagem.html",
        {
            "erro": None,
            "prefill_numero": numero,
            "corpo": corpo,
            **_ctx_pessoa_modal(pid, conn),
            "inline": True,
            "papel": papel,
            "profissionais": profissionais,
            "usuario_id_responsavel_padrao": usuario_id_padrao,
            "profissional_nome_inicial": profissional_nome_inicial,
            "template_configurado": repo.buscar_template_por_finalidade("mensagem_livre", conn) is not None,
        },
    )


@router.post("/chat/nova-mensagem", response_class=HTMLResponse)
async def chat_nova_mensagem_post(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    form = await request.form()
    try:
        pessoa_id = int(form["pessoa_id"]) if form.get("pessoa_id") else None
    except ValueError:
        pessoa_id = None
    page_size = query_int_opcional(form.get("page_size", ""))
    dados = {
        "numero_destino": form.get("numero_destino", ""),
        "corpo": form.get("corpo", ""),
        "finalidade": "mensagem_livre",
        "pessoa_id": pessoa_id,
    }
    try:
        svc_duplicidade.exigir_busca_confere(form.get("q"), pessoa_id, conn)
        usuario_responsavel_id = svc_prof.resolver_usuario_responsavel(
            usuario_id, papel, form.get("usuario_id_responsavel"), conn
        )
        msg_id = await svc.criar(dados, usuario_responsavel_id, conn)
    except ValueError as exc:  # noqa: BR6 — erro re-renderizado no modal via HX-Retarget=#modal-nova-mensagem-corpo
        if str(exc) in svc_duplicidade.MSGS_ESCOLHA_DESCARTADA:
            pessoa_id = None
            dados["numero_destino"] = ""
        profissionais = svc_prof.listar_ativos(conn) if papel != "profissional" else []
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
        resposta_erro = _templates.TemplateResponse(
            request,
            "partials/mensageria/chat_modal_nova_mensagem.html",
            {
                "erro": str(exc),
                "prefill_numero": dados.get("numero_destino", ""),
                "corpo": dados["corpo"],
                "busca_pessoa": form.get("q"),
                **_ctx_pessoa_modal(pessoa_id, conn),
                "inline": True,
                "papel": papel,
                "profissionais": profissionais,
                "usuario_id_responsavel_padrao": str(usuario_id_form) if profissional_nome_inicial else "",
                "profissional_nome_inicial": profissional_nome_inicial,
                "template_configurado": repo.buscar_template_por_finalidade("mensagem_livre", conn) is not None,
            },
        )
        # O form declara hx-target="#chat-painel" (usado no sucesso); no erro o
        # swap precisa cair dentro do próprio modal, senão renderiza no painel
        # atrás do overlay ainda aberto e o usuário nunca vê a mensagem.
        resposta_erro.headers["HX-Retarget"] = "#modal-nova-mensagem-corpo"
        resposta_erro.headers["HX-Reswap"] = "innerHTML"
        return resposta_erro
    msg = repo.buscar_mensagem_por_id(msg_id, conn)
    conversa = svc.obter_conversa(msg["pessoa_id"], msg["numero_destino"], usuario_responsavel_id, conn)
    painel = _templates.env.get_template("partials/mensageria/chat_painel.html").render(conversa=conversa)
    response = HTMLResponse(painel + _render_chat_lista_oob(conn, page_size))
    response.headers["HX-Retarget"] = "#chat-painel"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


# Item 3.18: "Salvar contato" usa o mesmo modal do chat (#modal-nova-mensagem) que "Nova mensagem".
@router.post(
    "/chat/salvar-contato/abrir",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def chat_salvar_contato_form(
    request: Request,
    numero: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/chat_modal_salvar_contato.html",
        {"erro": None, "numero": numero, "nome": repo.buscar_perfil_nome(numero, conn) or ""},
    )


@router.post(
    "/chat/salvar-contato",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
async def chat_salvar_contato_post(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    numero = form.get("numero", "")
    nome = form.get("nome", "")
    page_size = query_int_opcional(form.get("page_size", ""))
    try:
        pessoa_id = svc_pessoas.criar_contato_whatsapp(nome, numero, conn, usuario_id=usuario_id)
    except ValueError as exc:  # noqa: BR6 — erro re-renderizado no modal via HX-Retarget=#modal-nova-mensagem-corpo
        resposta_erro = _templates.TemplateResponse(
            request,
            "partials/mensageria/chat_modal_salvar_contato.html",
            {"erro": str(exc), "numero": numero, "nome": nome},
        )
        resposta_erro.headers["HX-Retarget"] = "#modal-nova-mensagem-corpo"
        resposta_erro.headers["HX-Reswap"] = "innerHTML"
        return resposta_erro
    conversa = svc.obter_conversa(pessoa_id, numero, usuario_id, conn)
    painel = _templates.env.get_template("partials/mensageria/chat_painel.html").render(conversa=conversa)
    response = HTMLResponse(painel + _render_chat_lista_oob(conn, page_size))
    response.headers["HX-Retarget"] = "#chat-painel"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


# Item 3.26: "Vincular a cadastro existente" liga a conversa de um número não cadastrado a uma pessoa que já existe.
@router.post(
    "/chat/vincular-contato/abrir",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def chat_vincular_contato_form(
    request: Request,
    numero: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/chat_modal_vincular_contato.html",
        {"erro": None, "numero": numero, "confirmar": None},
    )


# Item 3.46: o texto da busca pode ser um CPF e vai no corpo do pedido, como em /pessoas/buscar-pessoa.
@router.post(
    "/chat/vincular-contato/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def chat_vincular_contato_buscar(
    request: Request,
    numero: str = Form(default=""),
    q: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    pessoas = repo_pessoas.buscar_pessoas_autocomplete(q, conn) if len(q) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/chat_vincular_contato_resultados.html",
        {"numero": numero, "q": q, "pessoas": [dict(p) for p in pessoas]},
    )


@router.post(
    "/chat/vincular-contato",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
async def chat_vincular_contato_post(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    numero = form.get("numero", "")
    pessoa_id = query_int_opcional(form.get("pessoa_id", ""))
    page_size = query_int_opcional(form.get("page_size", ""))
    contexto = {"erro": None, "numero": numero, "confirmar": None}
    try:
        if not pessoa_id:
            raise ValueError("Selecione a pessoa do cadastro.")
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        vinculado = svc_pessoas.vincular_contato_whatsapp(
            pessoa_id, numero, conn, usuario_id=usuario_id, substituir=form.get("substituir") == "1"
        )
    except ValueError as exc:  # noqa: BR6 — erro re-renderizado no modal via HX-Retarget=#modal-nova-mensagem-corpo
        contexto["erro"] = str(exc)
        vinculado = False
    if not vinculado:
        if not contexto["erro"]:
            contexto["confirmar"] = dict(repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn))
        resposta = _templates.TemplateResponse(
            request, "partials/mensageria/chat_modal_vincular_contato.html", contexto
        )
        resposta.headers["HX-Retarget"] = "#modal-nova-mensagem-corpo"
        resposta.headers["HX-Reswap"] = "innerHTML"
        return resposta
    conversa = svc.obter_conversa(pessoa_id, numero, usuario_id, conn)
    painel = _templates.env.get_template("partials/mensageria/chat_painel.html").render(conversa=conversa)
    response = HTMLResponse(painel + _render_chat_lista_oob(conn, page_size))
    response.headers["HX-Retarget"] = "#chat-painel"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


# ── Endpoints de Templates ────────────────────────────────────────────────────


def _linha_template_contexto(row: dict, pode_excluir: bool = False) -> dict:
    """Contexto único da linha de template (variáveis do BODY + opções de
    finalidade compatíveis) — usado tanto na listagem (`templates_buscar`)
    quanto no POST de vinculação (`_renderizar_lista_e_alerta`), garantindo que
    a mesma linha sempre exiba os mesmos dados nos dois caminhos (E4)."""
    ctx = dict(row)
    variaveis_count = contar_variaveis_body(ctx.get("componentes")) if ctx.get("status") == "APPROVED" else 0
    ctx["variaveis_count"] = variaveis_count
    finalidade_atual = ctx.get("finalidade")
    opcoes = []
    tem_compativel = False
    for chave in FINALIDADES_COM_TEMPLATE:
        esperado = CONTRATO_VARIAVEIS[chave]
        compativel_contagem = esperado == variaveis_count
        if compativel_contagem:
            tem_compativel = True
        label = f"{finalidade_label(chave)} — {chave}"
        if not compativel_contagem:
            variavel_pl = "variável" if esperado == 1 else "variáveis"
            label += f" (exige {esperado} {variavel_pl})"
        opcoes.append(
            {
                "chave": chave,
                "label": label,
                "disabled": not compativel_contagem and chave != finalidade_atual,
                "selected": chave == finalidade_atual,
            }
        )
    ctx["opcoes_finalidade"] = opcoes
    ctx["tem_finalidade_compativel"] = tem_compativel
    ctx["pode_excluir"] = pode_excluir and not ctx.get("finalidade")
    return ctx


@router.get("/templates/buscar", response_class=HTMLResponse)
def templates_buscar(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    rows = repo.listar_templates(conn)
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/templates_lista.html",
        {"templates": [_linha_template_contexto(dict(r), papel == "administrador") for r in rows]},
    )


def _renderizar_lista_e_alerta(
    conn: sqlite3.Connection,
    mensagem: str = "",
    variante: str = "error",
    pode_excluir: bool = False,
) -> HTMLResponse:
    # Item 3.54: resposta iniciada por <tr> perde o alerta OOB no htmx 1.9.12; troca a lista inteira.
    rows = repo.listar_templates(conn)
    lista_html = _templates.env.get_template("partials/mensageria/templates_lista.html").render(
        templates=[_linha_template_contexto(dict(r), pode_excluir) for r in rows]
    )
    alerta_html = _templates.env.get_template("partials/mensageria/alerta_templates.html").render(
        mensagem=mensagem, variante=variante
    )
    response = HTMLResponse(lista_html + alerta_html)
    response.headers["HX-Retarget"] = "#templates-lista"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


@router.post("/templates/{template_id}/finalidade", response_class=HTMLResponse)
def atualizar_finalidade(
    template_id: int,
    request: Request,
    finalidade: str = Form(""),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    aceita_json = "application/json" in (request.headers.get("accept") or "")
    pode_excluir = papel == "administrador"
    try:
        svc.atualizar_finalidade_template(template_id, finalidade or None, conn, usuario_id=usuario_id)
    except ValueError as e:
        msg = str(e)
        if aceita_json:
            raise ErroTela(msg, status_code=status_da_recusa(e)) from None
        return _renderizar_lista_e_alerta(conn, msg, pode_excluir=pode_excluir)
    except sqlite3.IntegrityError:
        conflitante = repo.buscar_template_por_finalidade(finalidade, conn)
        nome_conflito = conflitante["nome"] if conflitante else ""
        msg = (
            f"Já existe um modelo configurado para esta finalidade: {nome_conflito}. "
            "Remova a configuração anterior primeiro."
        )
        if aceita_json:
            raise ErroTela(msg, 409) from None
        return _renderizar_lista_e_alerta(conn, msg, pode_excluir=pode_excluir)
    return _renderizar_lista_e_alerta(conn, pode_excluir=pode_excluir)


@router.post(
    "/templates/{template_id}/excluir",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador"))],
)
async def templates_excluir(
    template_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        tpl = await templates_sync.excluir_template(template_id, conn, usuario_id)
    except ValueError as e:
        return _renderizar_lista_e_alerta(conn, str(e), pode_excluir=True)
    except WappError as e:
        msg = f"A Meta recusou a exclusão; nada foi alterado no {nome_sistema()}. Detalhe: {e}"
        return _renderizar_lista_e_alerta(conn, msg, pode_excluir=True)
    msg = f"Modelo '{tpl['nome']}' ({tpl['idioma']}) excluído na Meta e no {nome_sistema()}."
    return _renderizar_lista_e_alerta(conn, msg, variante="success", pode_excluir=True)


@router.get("/templates/{nome}/params-form", response_class=HTMLResponse)
def templates_params_form(
    nome: str,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    row = repo.buscar_template_aprovado(nome, "pt_BR", conn)
    if row is None:
        raise ErroTela("Modelo não encontrado ou não aprovado.", 404)
    componentes = json.loads(row["componentes"] or "[]")
    indices: set[int] = set()
    body_text = ""
    for comp in componentes:
        if comp.get("type", "").upper() == "BODY":
            body_text = comp.get("text", "")
            indices.update(int(n) for n in re.findall(r"\{\{(\d+)\}\}", body_text))
    params = sorted(indices)
    return _templates.TemplateResponse(
        request,
        "partials/mensageria/template_params_form.html",
        {"params": params, "idioma": row["idioma"], "body_text": body_text},
    )


@router.get("/templates/", response_class=HTMLResponse)
def templates_index(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(request, "mensageria/templates/index.html", {})


# ── Endpoints JSON preservados ────────────────────────────────────────────────


@router.get("/")
def index(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    stats = repo.resumo_fila(conn)
    return JSONResponse({"fila": {r["status"]: r["total"] for r in stats}})


@router.get("/optin")
def listar_optin(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    rows = repo.listar_optin(conn)
    return JSONResponse([dict(r) for r in rows])
