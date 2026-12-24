import sqlite3
from html import escape as _esc
from pathlib import Path as _Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import (
    get_current_user,
    get_db,
    get_papel_usuario,
    papel_permitido,
    recusar_paciente_mesclado,
)
from app.erros import ErroTela
from app.jinja_filters import make_templates
from app.repositories import agendamentos as repo_ag
from app.repositories import mensageria as repo_msg
from app.repositories import pessoas as repo
from app.repositories import pessoas_mesclagem as repo_mesclagem
from app.services import pessoas as svc
from app.services import pessoas_duplicidade as svc_duplicidade
from app.utils import (
    agora,
    aplicar_toast,
    eh_dono_ou_gestor,
    paginar,
    query_int_opcional,
    resolver_page_size,
    sanitizar_periodo,
)

# Leituras diretas via repo (sem passar pelo service) são aceitas neste router para
# verificações de ownership e preenchimento de contexto de template — operações sem
# regra de negócio que não justificam uma camada extra de indireção.
router = APIRouter()
_templates = make_templates()

_STATUS_VALIDOS_AGENDAMENTOS = frozenset(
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

_STATUS_DEFAULT_PERFIL_CLINICO = ["concluido", "faltou", "remarcado", "desmarcado", "cancelado"]


def _normalizar_status_agendamentos(raw: list[str]) -> list[str]:
    """Aceita tanto ?status=a,b quanto ?status=a&status=b; filtra para valores conhecidos."""
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s and s in _STATUS_VALIDOS_AGENDAMENTOS:
                result.append(s)
    return result


_STATUS_VALIDOS_DOCUMENTOS = frozenset({"rascunho", "finalizado", "assinado", "cancelado", "importado"})

_STATUS_DEFAULT_DOCUMENTOS_PERFIL_CLINICO = ["finalizado", "assinado", "importado"]


def _normalizar_status_documentos(raw: list[str]) -> list[str]:
    """Aceita tanto ?status=a,b quanto ?status=a&status=b; filtra para valores conhecidos."""
    result = []
    for item in raw:
        for s in item.split(","):
            s = s.strip()
            if s and s in _STATUS_VALIDOS_DOCUMENTOS:
                result.append(s)
    return result


def _acesso_permitido(paciente_id: int, usuario_id: int, papel: str, conn: sqlite3.Connection) -> bool:
    """profissional só acessa pacientes com ao menos um agendamento próprio; admin/colaborador veem todos."""
    return papel != "profissional" or repo_ag.paciente_pertence_a_usuario(paciente_id, usuario_id, conn)


# Item 19.129 (exceção escrita do §4.7): o profissional sem agendamento com o paciente recebe o mesmo 404 de um
# paciente que não existe, para não revelar quem é paciente da clínica; nunca 403.
def _paciente_ou_404(paciente_id: int, usuario_id: int, papel: str, conn: sqlite3.Connection) -> dict | None:
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        return None
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    return dict(paciente) if paciente else None


# Item 3.31: o aviso de número de mais de uma pessoa não vai ao profissional (como o chat, base.html).
def _outras_pessoas_numero(pessoa: dict, papel: str, conn: sqlite3.Connection) -> list:
    if papel == "profissional":
        return []
    return repo.listar_outras_pessoas_com_numero(pessoa["telefone"] or "", pessoa["pessoa_id"], conn)


# Item 3.31: responsáveis com o mesmo aviso, sem citar o próprio paciente da página.
def _responsaveis(paciente_id: int, papel: str, conn: sqlite3.Connection) -> list[dict]:
    responsaveis = [dict(r) for r in repo.listar_responsaveis(paciente_id, conn)]
    if papel == "profissional":
        return responsaveis
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    excluir = paciente["pessoa_id"] if paciente else None
    return repo.anexar_outras_pessoas_com_numero(responsaveis, "pessoa_id", conn, excluir=excluir)


def _ctx_evolucao(
    paciente_id: int,
    conn: sqlite3.Connection,
    busca: str,
    data_inicio: str,
    data_fim: str,
    page: int,
    page_size: int | None,
    primeiro_registro: int | None = None,
) -> dict:
    busca = busca or None
    data_inicio = data_inicio or None
    data_fim = data_fim or None
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_evolucao(paciente_id, busca, data_inicio, data_fim, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_evolucao(
        paciente_id, busca, data_inicio, data_fim, paginacao["offset"], page_size_resolvido, conn
    )
    return {"itens_evolucao": itens, "paginacao_evolucao": paginacao}


def _ctx_agendamentos(
    paciente_id: int,
    conn: sqlite3.Connection,
    page: int,
    page_size: int | None,
    busca: str | None,
    status_list: list[str] | None,
    data_inicio: str | None,
    data_fim: str | None,
    status_tocado: bool = False,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_agendamentos_paciente(
        paciente_id, conn, busca, status_list, data_inicio, data_fim, status_tocado
    )
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_agendamentos_paciente(
        paciente_id,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        busca,
        status_list,
        data_inicio,
        data_fim,
        status_tocado,
    )
    return {"itens": itens, "paginacao": paginacao}


def _ctx_documentos(
    paciente_id: int,
    pessoa_id: int,
    conn: sqlite3.Connection,
    page: int,
    page_size: int | None,
    busca: str | None,
    status_list: list[str] | None,
    data_inicio: str | None,
    data_fim: str | None,
    status_tocado: bool = False,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_documentos_paciente(pessoa_id, conn, busca, status_list, data_inicio, data_fim, status_tocado)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_documentos_paciente(
        pessoa_id,
        paginacao["offset"],
        page_size_resolvido,
        conn,
        busca,
        status_list,
        data_inicio,
        data_fim,
        status_tocado,
    )
    return {"itens": itens, "paginacao": paginacao}


def _ctx_mensagens(
    pessoa_id: int,
    conn: sqlite3.Connection,
    page: int,
    page_size: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_mensagens_paciente(pessoa_id, conn, busca, data_inicio, data_fim)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_mensagens_paciente(
        pessoa_id, paginacao["offset"], page_size_resolvido, conn, busca, data_inicio, data_fim
    )
    return {"itens": itens, "paginacao": paginacao}


def _ctx_arquivos(
    paciente_id: int,
    conn: sqlite3.Connection,
    page: int,
    page_size: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    primeiro_registro: int | None = None,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_arquivos_paciente(paciente_id, conn, busca, data_inicio, data_fim)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_arquivos_paciente(
        paciente_id, paginacao["offset"], page_size_resolvido, conn, busca, data_inicio, data_fim
    )
    return {"itens": itens, "paginacao": paginacao}


def _agrupar_imagens_perfil_clinico(itens: list[dict]) -> list[dict]:
    # Nível externo: dia calendário de data_referencia (DESC, já ordenado pela query).
    # Dentro do dia: imagens de agendamento continuam sub-agrupadas por agendamento_id
    # (cabeçalho com serviços); imagens de anexo direto (sem agendamento) formam um
    # subgrupo à parte no mesmo dia (Decisão D4). A query já ordena por data_referencia
    # DESC — como a data de agendamento inclui hora (mais específica/"maior" que a data
    # pura de paciente_anexos), imagens de um mesmo agendamento e de um mesmo dia chegam
    # contíguas, sem precisar reordenar aqui.
    dias: list[dict] = []
    dia_atual: dict | None = None
    subgrupo_atual: dict | None = None
    for img in itens:
        dia_str = img["data_referencia"][:10]
        if dia_atual is None or dia_atual["data"] != dia_str:
            dia_atual = {"data": dia_str, "subgrupos": []}
            dias.append(dia_atual)
            subgrupo_atual = None
        if img["origem"] == "agendamento":
            precisa_novo = (
                subgrupo_atual is None
                or subgrupo_atual["tipo"] != "agendamento"
                or subgrupo_atual["agendamento_id"] != img["agendamento_id"]
            )
            if precisa_novo:
                subgrupo_atual = {
                    "tipo": "agendamento",
                    "agendamento_id": img["agendamento_id"],
                    "data_referencia": img["data_referencia"],
                    "servicos": img["servicos"],
                    "imagens": [],
                }
                dia_atual["subgrupos"].append(subgrupo_atual)
        else:
            if subgrupo_atual is None or subgrupo_atual["tipo"] != "paciente":
                subgrupo_atual = {
                    "tipo": "paciente",
                    "profissional_nome": img["profissional_nome"],
                    "imagens": [],
                }
                dia_atual["subgrupos"].append(subgrupo_atual)
        subgrupo_atual["imagens"].append(img)
    return dias


def _ctx_galeria(
    paciente_id: int,
    conn: sqlite3.Connection,
    page: int,
    page_size: int | None,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    primeiro_registro: int | None = None,
    *,
    usuario_id: int,
    papel: str,
) -> dict:
    page_size_resolvido = resolver_page_size(page_size)
    total = svc.contar_galeria_paciente(paciente_id, busca, data_inicio, data_fim, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    itens = svc.listar_galeria_paciente(
        paciente_id, busca, data_inicio, data_fim, paginacao["offset"], page_size_resolvido, conn
    )
    # Item 1.28: "Ver agendamento" só aparece para quem abre a tela do atendimento (dono ou gestor).
    for item in itens:
        item["pode_abrir_agendamento"] = item["origem"] == "agendamento" and eh_dono_ou_gestor(
            item["agendamento_usuario_id"], usuario_id, papel
        )
    return {"itens": itens, "grupos": _agrupar_imagens_perfil_clinico(itens), "paginacao": paginacao}


@router.get(
    "/",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def index(
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    q: str = "",
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    busca = q or None
    page_size_resolvido = resolver_page_size(page_size)
    total = repo.contar_pacientes(busca, conn)
    paginacao = paginar(total, page, page_size_resolvido)
    pacientes = repo.listar_pacientes(busca, conn, offset=paginacao["offset"], limit=page_size_resolvido)
    pacientes = repo.anexar_outras_pessoas_com_numero([dict(p) for p in pacientes], "pessoa_id", conn)
    return _templates.TemplateResponse(
        request,
        "pacientes/index.html",
        {"pacientes": pacientes, "paginacao": paginacao, "q": q},
    )


@router.get(
    "/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def buscar(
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
    total = repo.contar_pacientes(busca, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    pacientes = repo.listar_pacientes(busca, conn, offset=paginacao["offset"], limit=page_size_resolvido)
    pacientes = repo.anexar_outras_pessoas_com_numero([dict(p) for p in pacientes], "pessoa_id", conn)
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/lista.html",
        {"pacientes": pacientes, "paginacao": paginacao, "q": q},
    )


@router.get("/novo", response_class=HTMLResponse)
def get_novo(
    request: Request,
    pessoa_id: int | None = Query(default=None),  # noqa: BR3 — link direto com id numérico (pessoas/detalhes.html), nunca form HTMX com opção vazia
    mensagem_recebida_id: str = "",
    ret_source: str = "",
    ret_page: int = 0,
    ret_page_size: int = 0,
    ret_data_inicio: str = "",
    ret_data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 3.45: o telefone vem da mensagem recebida, não da URL.
    telefone = repo_msg.buscar_numero_da_recebida(query_int_opcional(mensagem_recebida_id), conn)
    pessoa_presel = None
    # Item 25.6: o link com pessoa_id só sai da tela da pessoa (administrador e colaborador); o profissional não o usa.
    if pessoa_id and papel != "profissional" and not repo_mesclagem.buscar_destino_da_pessoa(pessoa_id, conn):
        row = repo.buscar_pessoa_por_id(pessoa_id, conn)
        pessoa_presel = dict(row) if row else None
    return _templates.TemplateResponse(
        request,
        "pacientes/form.html",
        {
            "pessoa_presel": pessoa_presel,
            "dados": {"telefone": telefone} if telefone else {},
            "ret_source": ret_source,
            "ret_page": ret_page,
            "ret_page_size": ret_page_size,
            "ret_data_inicio": ret_data_inicio,
            "ret_data_fim": ret_data_fim,
        },
    )


@router.post("/novo")
async def post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    pessoa_id_existente = form.get("pessoa_id_existente", "").strip()
    observacoes = form.get("observacoes")
    # Item 17.42: quem veio das mensagens recebidas volta a elas pelo Cancelar, também depois de um erro.
    ret_source = form.get("ret_source", "")
    ret_page = query_int_opcional(form.get("ret_page", "")) or 0
    ret_page_size = query_int_opcional(form.get("ret_page_size", "")) or 0
    ret_data_inicio = form.get("ret_data_inicio", "")
    ret_data_fim = form.get("ret_data_fim", "")

    if pessoa_id_existente:
        mesclada = repo_mesclagem.buscar_destino_da_pessoa(int(pessoa_id_existente), conn)
        pessoa = None if mesclada else repo.buscar_pessoa_por_id(int(pessoa_id_existente), conn)
        if not pessoa or not svc_duplicidade.busca_confere_com_pessoa(form.get("q"), pessoa["nome_completo"]):
            return _templates.TemplateResponse(
                request,
                "pacientes/form.html",
                {
                    "erro": svc_duplicidade.MSG_BUSCA_NAO_CONFERE,
                    "dados": dict(form),
                    "ret_source": ret_source,
                    "ret_page": ret_page,
                    "ret_page_size": ret_page_size,
                    "ret_data_inicio": ret_data_inicio,
                    "ret_data_fim": ret_data_fim,
                },
                status_code=422,
            )
        codigo = form.get("codigo") or None
        try:
            paciente_id = svc.criar_paciente_para_pessoa(
                int(pessoa_id_existente), observacoes, conn, codigo=codigo, usuario_id=usuario_id
            )
        except ValueError as e:
            row = repo.buscar_pessoa_por_id(int(pessoa_id_existente), conn)
            return _templates.TemplateResponse(
                request,
                "pacientes/form.html",
                {
                    "erro": str(e),
                    "pessoa_presel": dict(row) if row else None,
                    "dados": dict(form),
                    "ret_source": ret_source,
                    "ret_page": ret_page,
                    "ret_page_size": ret_page_size,
                    "ret_data_inicio": ret_data_inicio,
                    "ret_data_fim": ret_data_fim,
                },
                status_code=422,
            )
    else:
        dados = {k: v for k, v in form.items() if k not in ("observacoes", "pessoa_id_existente", "q")}
        barreira = svc_duplicidade.barreira_envio(dados, conn, usuario_id if papel == "profissional" else None)
        if barreira:
            return _templates.TemplateResponse(
                request,
                "pacientes/form.html",
                {
                    **barreira,
                    "dados": dict(form),
                    "contexto": "paciente",
                    "ret_source": ret_source,
                    "ret_page": ret_page,
                    "ret_page_size": ret_page_size,
                    "ret_data_inicio": ret_data_inicio,
                    "ret_data_fim": ret_data_fim,
                },
                status_code=422,
            )
        try:
            paciente_id = svc.criar_paciente_completo(dados, observacoes, conn, usuario_id=usuario_id)
        except ValueError as e:
            return _templates.TemplateResponse(
                request,
                "pacientes/form.html",
                {
                    "erro": str(e),
                    "dados": dict(form),
                    "ret_source": ret_source,
                    "ret_page": ret_page,
                    "ret_page_size": ret_page_size,
                    "ret_data_inicio": ret_data_inicio,
                    "ret_data_fim": ret_data_fim,
                },
                status_code=422,
            )

    return RedirectResponse(url=f"/pacientes/{paciente_id}", status_code=303)


@router.post("/novo-inline", response_class=JSONResponse)
async def post_novo_inline(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = {k: v for k, v in form.items() if k != "observacoes"}
    observacoes = form.get("observacoes")
    barreira = svc_duplicidade.barreira_envio(dados, conn, usuario_id if papel == "profissional" else None)
    if barreira:
        return JSONResponse(barreira, status_code=409)
    try:
        paciente_id = svc.criar_paciente_completo(dados, observacoes, conn, usuario_id=usuario_id)
    except ValueError as e:
        # Item 1.125: 409 nesta rota é a barreira de duplicidade (cadastro-rapido-pessoa.js:84).
        raise ErroTela(str(e), status_code=422) from None
    pac = repo.buscar_paciente_por_id(paciente_id, conn)
    return JSONResponse({"paciente_id": paciente_id, "nome": pac["nome_completo"]})


@router.get("/{paciente_id}", response_class=HTMLResponse)
def detalhes(
    paciente_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    destino = repo_mesclagem.buscar_destino_do_paciente(paciente_id, conn)
    if destino:
        return RedirectResponse(url=f"/pacientes/{destino}", status_code=303)
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    responsaveis = _responsaveis(paciente_id, papel, conn)
    anexos = repo.listar_anexos_paciente(paciente_id, conn)
    return _templates.TemplateResponse(
        request,
        "pacientes/detalhes.html",
        {
            "paciente": dict(paciente),
            "responsaveis": responsaveis,
            "anexos": [dict(a) for a in anexos],
            "outras_pessoas_numero": _outras_pessoas_numero(paciente, papel, conn),
            "paciente_id": paciente_id,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "hoje": agora().date().isoformat(),
        },
    )


@router.get("/{paciente_id}/editar", response_class=HTMLResponse)
def get_editar(
    paciente_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_source: str = "",
    ret_page_size: int = 0,
    ag_id: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
    papel: str = Depends(get_papel_usuario),
):
    destino = repo_mesclagem.buscar_destino_do_paciente(paciente_id, conn)
    if destino:
        return RedirectResponse(url=f"/pacientes/{destino}", status_code=303)
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    if papel == "profissional" and ret_source != "atendimento":
        raise HTTPException(status_code=403, detail="Acesso não permitido para este papel.")
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    paciente = dict(paciente)
    optin_status = None
    if paciente.get("telefone"):
        optin_status = repo_msg.buscar_optin_status(paciente["pessoa_id"], paciente["telefone"], conn)
    return _templates.TemplateResponse(
        request,
        "pacientes/form.html",
        {
            "paciente": paciente,
            "dados": {},
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_source": ret_source,
            "ret_page_size": ret_page_size,
            "ag_id": ag_id,
            "optin_status": optin_status,
        },
    )


@router.post("/{paciente_id}/editar", dependencies=[Depends(recusar_paciente_mesclado)])
async def post_editar(
    paciente_id: int,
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
    _ag_id = int(form.get("ag_id", "0") or "0")
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    if papel == "profissional" and _ret_source != "atendimento":
        raise HTTPException(status_code=403, detail="Acesso não permitido para este papel.")
    dados = {
        k: v
        for k, v in form.items()
        if k not in ("observacoes", "ret_page", "ret_q", "ret_source", "ret_page_size", "ag_id")
    }
    observacoes = form.get("observacoes")
    try:
        svc.atualizar_dados_paciente(paciente_id, dados, observacoes, conn, usuario_id=usuario_id)
    except ValueError as e:
        paciente = repo.buscar_paciente_por_id(paciente_id, conn)
        if not paciente:
            raise ErroTela("Paciente não encontrado", 404) from None
        paciente_erro = dict(paciente)
        optin_status = None
        if paciente_erro.get("telefone"):
            optin_status = repo_msg.buscar_optin_status(paciente_erro["pessoa_id"], paciente_erro["telefone"], conn)
        paciente_erro.update({k: v for k, v in dados.items() if k in paciente_erro and k not in ("id", "pessoa_id")})
        paciente_erro["observacoes"] = observacoes
        return _templates.TemplateResponse(
            request,
            "pacientes/form.html",
            {
                "paciente": paciente_erro,
                "erro": str(e),
                "dados": {},
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_source": _ret_source,
                "ret_page_size": _ret_page_size,
                "ag_id": _ag_id,
                "optin_status": optin_status,
            },
            status_code=422,
        )
    if _ret_source == "atendimento" and _ag_id:
        return RedirectResponse(url=f"/atendimento/{_ag_id}", status_code=303)
    if _ret_page:
        qs = f"page={_ret_page}&page_size={resolver_page_size(_ret_page_size)}"
        if _ret_q:
            qs += f"&q={quote(_ret_q)}"
        return RedirectResponse(url=f"/pacientes/?ok=1&{qs}&_anchor=pac-row-{paciente_id}", status_code=303)
    return RedirectResponse(url=f"/pacientes/{paciente_id}", status_code=303)


@router.post(
    "/{paciente_id}/desativar",
    dependencies=[Depends(papel_permitido("administrador", "colaborador")), Depends(recusar_paciente_mesclado)],
)
def post_desativar(
    paciente_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc.desativar_paciente(paciente_id, conn, usuario_id=usuario_id)
    except ValueError:
        raise ErroTela("Paciente não encontrado", 404) from None
    return RedirectResponse(url=f"/pacientes/{paciente_id}", status_code=303)


@router.post(
    "/{paciente_id}/reativar",
    dependencies=[Depends(papel_permitido("administrador", "colaborador")), Depends(recusar_paciente_mesclado)],
)
def post_reativar(
    paciente_id: int,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not repo.buscar_paciente_por_id(paciente_id, conn):
        raise ErroTela("Paciente não encontrado", 404)
    try:
        svc.reativar_paciente(paciente_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        # Item 1.106: com o paciente conferido acima, a recusa é "Paciente já está ativo" (409), não 404.
        raise ErroTela(str(e), status_code=409) from None
    return RedirectResponse(url=f"/pacientes/{paciente_id}", status_code=303)


@router.get(
    "/{paciente_id}/responsaveis", response_class=HTMLResponse, dependencies=[Depends(recusar_paciente_mesclado)]
)
def get_responsaveis(
    paciente_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    responsaveis = _responsaveis(paciente_id, papel, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/responsaveis.html",
        {"responsaveis": responsaveis, "paciente_id": paciente_id},
    )


@router.post(
    "/{paciente_id}/responsaveis", response_class=HTMLResponse, dependencies=[Depends(recusar_paciente_mesclado)]
)
async def add_responsavel(
    paciente_id: int,
    request: Request,
    pessoa_id: int = Form(...),
    grau: Literal["pai", "mae", "avo", "tutor", "outros"] = Form(...),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    # Item 1.106: paciente que não existe não reabre a lista de responsáveis com 422.
    if not repo.buscar_paciente_por_id(paciente_id, conn):
        raise ErroTela("Paciente não encontrado", 404)
    # Lido do formulário cru: Form() troca texto vazio por None e a conferência não rodaria.
    texto_busca = (await request.form()).get("q")
    try:
        svc_duplicidade.exigir_busca_confere(texto_busca, pessoa_id, conn)
        svc.vincular_responsavel(paciente_id, pessoa_id, grau, conn, usuario_id=usuario_id)
    except ValueError as e:
        responsaveis = _responsaveis(paciente_id, papel, conn)
        descartada = str(e) in svc_duplicidade.MSGS_ESCOLHA_DESCARTADA
        dados = {"q": texto_busca or "", "pessoa_id": "" if descartada else pessoa_id, "grau": grau}
        resposta = _templates.TemplateResponse(
            request,
            "partials/pacientes/responsaveis.html",
            {"responsaveis": responsaveis, "paciente_id": paciente_id, "erro": str(e), "dados": dados},
            status_code=422,
        )
        resposta.headers["HX-Retarget"] = "#responsaveis-lista"
        resposta.headers["HX-Reswap"] = "innerHTML"
        aplicar_toast(resposta, erro=str(e))
        return resposta
    responsaveis = _responsaveis(paciente_id, papel, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/responsaveis.html",
        {"responsaveis": responsaveis, "paciente_id": paciente_id},
    )


@router.post(
    "/{paciente_id}/responsaveis/{rel_id}/principal",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def set_principal_responsavel(
    paciente_id: int,
    rel_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    try:
        svc.definir_responsavel_principal(paciente_id, rel_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        # Item 1.121: o serviço só recusa paciente ou responsável que não existe para este paciente.
        raise ErroTela(str(e), 404) from None
    responsaveis = _responsaveis(paciente_id, papel, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/responsaveis.html",
        {"responsaveis": responsaveis, "paciente_id": paciente_id},
    )


@router.get(
    "/{paciente_id}/perfil-clinico", response_class=HTMLResponse, dependencies=[Depends(recusar_paciente_mesclado)]
)
def perfil_clinico(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    ret_source: str = "",
    ag_id: int = 0,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    paciente = svc.cabecalho_perfil_clinico(paciente_id, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx_ev = _ctx_evolucao(paciente_id, conn, busca, data_inicio, data_fim, page, page_size)
    resposta = _templates.TemplateResponse(
        request,
        "pacientes/perfil_clinico.html",
        {
            "paciente": paciente,
            "paciente_id": paciente_id,
            "outras_pessoas_numero": _outras_pessoas_numero(paciente, papel, conn),
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "ret_source": ret_source,
            "ag_id": ag_id,
            **ctx_ev,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/evolucao",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_evolucao(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_evolucao(paciente_id, conn, busca, data_inicio, data_fim, page, page_size)
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/evolucao.html",
        {"paciente_id": paciente_id, "busca": busca, "data_inicio": data_inicio, "data_fim": data_fim, **ctx},
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/evolucao/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_evolucao_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_evolucao(paciente_id, conn, busca, data_inicio, data_fim, page, page_size, primeiro_registro)
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/evolucao_lista.html",
        {"paciente_id": paciente_id, "busca": busca, "data_inicio": data_inicio, "data_fim": data_fim, **ctx},
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/agendamentos",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_agendamentos(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    status_normalizados = _normalizar_status_agendamentos(status)
    status_selecionados = status_normalizados or ([] if status_tocado else _STATUS_DEFAULT_PERFIL_CLINICO)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_agendamentos(
        paciente_id,
        conn,
        page,
        page_size,
        busca or None,
        status_selecionados,
        data_inicio or None,
        data_fim or None,
        status_tocado,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/agendamentos.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "status_selecionados": status_selecionados,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/agendamentos/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_agendamentos_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    status_normalizados = _normalizar_status_agendamentos(status)
    status_selecionados = status_normalizados or ([] if status_tocado else _STATUS_DEFAULT_PERFIL_CLINICO)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_agendamentos(
        paciente_id,
        conn,
        page,
        page_size,
        busca or None,
        status_selecionados,
        data_inicio or None,
        data_fim or None,
        status_tocado,
        primeiro_registro,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/agendamentos_lista.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "status_selecionados": status_selecionados,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/documentos",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_documentos(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    status_normalizados = _normalizar_status_documentos(status)
    status_selecionados = status_normalizados or ([] if status_tocado else _STATUS_DEFAULT_DOCUMENTOS_PERFIL_CLINICO)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_documentos(
        paciente_id,
        paciente["pessoa_id"],
        conn,
        page,
        page_size,
        busca or None,
        status_selecionados,
        data_inicio or None,
        data_fim or None,
        status_tocado,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/documentos.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "status_selecionados": status_selecionados,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/documentos/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_documentos_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    status: list[str] = Query(default=[]),
    status_tocado: bool = Query(default=False),
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    status_normalizados = _normalizar_status_documentos(status)
    status_selecionados = status_normalizados or ([] if status_tocado else _STATUS_DEFAULT_DOCUMENTOS_PERFIL_CLINICO)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_documentos(
        paciente_id,
        paciente["pessoa_id"],
        conn,
        page,
        page_size,
        busca or None,
        status_selecionados,
        data_inicio or None,
        data_fim or None,
        status_tocado,
        primeiro_registro,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/documentos_lista.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "status_selecionados": status_selecionados,
            "status_tocado": status_tocado,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/mensagens",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_mensagens(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_mensagens(
        paciente["pessoa_id"], conn, page, page_size, busca or None, data_inicio or None, data_fim or None
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/mensagens.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/mensagens/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_mensagens_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_mensagens(
        paciente["pessoa_id"],
        conn,
        page,
        page_size,
        busca or None,
        data_inicio or None,
        data_fim or None,
        primeiro_registro,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/mensagens_lista.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/arquivos",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_arquivos(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_arquivos(paciente_id, conn, page, page_size, busca or None, data_inicio or None, data_fim or None)
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/arquivos.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/arquivos/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_arquivos_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_arquivos(
        paciente_id, conn, page, page_size, busca or None, data_inicio or None, data_fim or None, primeiro_registro
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/arquivos_lista.html",
        {
            "paciente_id": paciente_id,
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/galeria",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_galeria(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_galeria(
        paciente_id,
        conn,
        page,
        page_size,
        busca or None,
        data_inicio or None,
        data_fim or None,
        usuario_id=usuario_id,
        papel=papel,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/galeria.html",
        {
            "paciente_id": paciente_id,
            "paciente_nome": paciente["nome_completo"],
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.get(
    "/{paciente_id}/perfil-clinico/galeria/buscar",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def perfil_clinico_galeria_buscar(
    paciente_id: int,
    request: Request,
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    busca: str = "",
    data_inicio: str = "",
    data_fim: str = "",
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    paciente = _paciente_ou_404(paciente_id, usuario_id, papel, conn)
    if not paciente:
        raise ErroTela("Paciente não encontrado", 404)
    data_inicio, data_fim, _aviso_periodo = sanitizar_periodo(data_inicio, data_fim)
    ctx = _ctx_galeria(
        paciente_id,
        conn,
        page,
        page_size,
        busca or None,
        data_inicio or None,
        data_fim or None,
        primeiro_registro,
        usuario_id=usuario_id,
        papel=papel,
    )
    resposta = _templates.TemplateResponse(
        request,
        "partials/pacientes/perfil_clinico/galeria_lista.html",
        {
            "paciente_id": paciente_id,
            "paciente_nome": paciente["nome_completo"],
            "busca": busca,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            **ctx,
        },
    )
    if _aviso_periodo:
        aplicar_toast(resposta, aviso=_aviso_periodo)
    return resposta


@router.delete(
    "/{paciente_id}/responsaveis/{rel_id}",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def del_responsavel(
    paciente_id: int,
    rel_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _acesso_permitido(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    try:
        svc.remover_responsavel(paciente_id, rel_id, conn, usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), 404) from None
    responsaveis = _responsaveis(paciente_id, papel, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/responsaveis.html",
        {"responsaveis": responsaveis, "paciente_id": paciente_id},
    )


def _tabela_anexos_paciente(request: Request, paciente_id: int, conn: sqlite3.Connection):
    anexos = repo.listar_anexos_paciente(paciente_id, conn)
    tabela_html = _templates.env.get_template("partials/pacientes/anexos_paciente_tabela.html").render(
        anexos=[dict(a) for a in anexos], paciente_id=paciente_id
    )
    oob_html = _templates.env.get_template("partials/pacientes/anexos_paciente_erro_oob.html").render()
    return HTMLResponse(tabela_html + oob_html)


@router.post("/{paciente_id}/anexos", response_class=HTMLResponse, dependencies=[Depends(recusar_paciente_mesclado)])
async def upload_anexos_paciente(
    paciente_id: int,
    request: Request,
    data_aquisicao: str = Form(...),
    arquivos: list[UploadFile] = File(...),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    try:
        await svc.salvar_anexos_paciente(paciente_id, usuario_id, data_aquisicao, arquivos, conn)
    except ValueError as e:
        resp = _templates.TemplateResponse(
            request,
            "partials/pacientes/anexos_paciente_erro.html",
            {"erro": _esc(str(e))},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = "#anexos-paciente-erro"
        resp.headers["HX-Reswap"] = "outerHTML"
        return resp
    response = _tabela_anexos_paciente(request, paciente_id, conn)
    response.headers["HX-Retarget"] = "#anexos-paciente-container"
    response.headers["HX-Reswap"] = "innerHTML"
    return response


@router.get("/{paciente_id}/anexos/{anexo_id}/baixar", dependencies=[Depends(recusar_paciente_mesclado)])
def baixar_anexo_paciente(
    paciente_id: int,
    anexo_id: int,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
    if not anexo or anexo["paciente_id"] != paciente_id:
        raise ErroTela("Anexo não encontrado", 404)
    if not _Path(anexo["caminho_arquivo"]).exists():
        raise ErroTela("Arquivo não encontrado no disco", 404)
    return FileResponse(
        path=anexo["caminho_arquivo"],
        filename=anexo["nome_arquivo_original"],
        media_type=anexo["mime_type"],
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/{paciente_id}/anexos/{anexo_id}/preview", dependencies=[Depends(recusar_paciente_mesclado)])
def preview_anexo_paciente(
    paciente_id: int,
    anexo_id: int,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
    if not anexo or anexo["paciente_id"] != paciente_id:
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


@router.post(
    "/{paciente_id}/anexos/{anexo_id}/editar-data",
    response_class=HTMLResponse,
    dependencies=[Depends(recusar_paciente_mesclado)],
)
def editar_data_anexo_paciente(
    paciente_id: int,
    anexo_id: int,
    request: Request,
    data_aquisicao: str = Form(...),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    # Item 1.106: anexo que não existe ou é de outro paciente dá 404, não o aviso de erro da tabela.
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
    if not anexo or anexo["paciente_id"] != paciente_id:
        raise ErroTela("Anexo não encontrado", 404)
    try:
        svc.editar_data_aquisicao_paciente(paciente_id, anexo_id, data_aquisicao, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        resp = _templates.TemplateResponse(
            request,
            "partials/pacientes/anexos_paciente_erro.html",
            {"erro": _esc(str(e))},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = "#anexos-paciente-erro"
        resp.headers["HX-Reswap"] = "outerHTML"
        aplicar_toast(resp, erro=str(e))
        return resp
    return _tabela_anexos_paciente(request, paciente_id, conn)


@router.delete(
    "/{paciente_id}/anexos/{anexo_id}", response_class=HTMLResponse, dependencies=[Depends(recusar_paciente_mesclado)]
)
def remover_anexo_paciente(
    paciente_id: int,
    anexo_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    if not _paciente_ou_404(paciente_id, usuario_id, papel, conn):
        raise ErroTela("Paciente não encontrado", 404)
    try:
        svc.excluir_anexo_paciente(paciente_id, anexo_id, conn, ator_usuario_id=usuario_id)
    except ValueError as e:
        # Itens 1.106 e 1.107: o serviço só recusa anexo que não existe ou é de outro paciente.
        raise ErroTela(str(e), status_code=404) from None
    return _tabela_anexos_paciente(request, paciente_id, conn)
