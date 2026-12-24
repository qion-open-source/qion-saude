import sqlite3
from typing import Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.dependencies import (
    get_current_user,
    get_db,
    get_papel_usuario,
    origem_do_pedido,
    papel_permitido,
    recusar_pessoa_mesclada,
)
from app.erros import ErroTela, status_da_recusa
from app.jinja_filters import make_templates
from app.marca import nome_sistema
from app.repositories import identity as repo_identity
from app.repositories import mensageria as repo_msg
from app.repositories import pessoas as repo
from app.repositories import pessoas_mesclagem as repo_mesclagem
from app.services import identity_usuarios as svc_identity_usuarios
from app.services import pessoas as svc
from app.services import pessoas_duplicidade as svc_duplicidade
from app.services import pessoas_mesclagem as svc_mesclagem
from app.settings import settings
from app.utils import aplicar_toast, paginar, resolver_page_size
from app.whatsapp import optin_manager

_MENSAGEM_TORNAR_USUARIO = (
    "Olá! Seu acesso ao {nome} foi criado pelo administrador da sua clínica.\n\n"
    "E-mail: {email}\n\n"
    "{envio}\n\n"
    "Acesse pelo link abaixo:\n{link}"
)

_ENVIO_CODIGO = {
    "whatsapp": "Um código de verificação foi enviado por WhatsApp para o telefone cadastrado.",
    "email": "Um código de verificação foi enviado para o e-mail acima.",
}

_PASSO_CODIGO = (
    "No link abaixo, informe o e-mail, o código e a nova senha. O código vale por 10 minutos; "
    'se expirar, use "Esqueceu a senha?" na tela de acesso.'
)

_SEM_ENVIO_CODIGO = (
    "Atenção: o código de verificação não pôde ser enviado (WhatsApp e e-mail indisponíveis). "
    'Depois de configurar o envio, use "Enviar código de verificação" na tela do usuário.'
)


# Item 3.45: o link não leva o e-mail da pessoa; a tela pede que ela o digite.
def _montar_link_codigo(request: Request) -> str:
    esquema = "https" if settings.secure_cookies else request.url.scheme
    return f"{esquema}://{request.url.netloc}/identity/recuperar-senha/codigo"


router = APIRouter()
_templates = make_templates()
_SO_ADMINISTRADOR = [Depends(papel_permitido("administrador"))]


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
    total = repo.contar_pessoas(busca, conn)
    paginacao = paginar(total, page, page_size_resolvido)
    pessoas = repo.listar_pessoas(busca, conn, offset=paginacao["offset"], limit=page_size_resolvido)
    pessoas = repo.anexar_outras_pessoas_com_numero([dict(p) for p in pessoas], "id", conn)
    return _templates.TemplateResponse(
        request,
        "pessoas/index.html",
        {"pessoas": pessoas, "paginacao": paginacao, "q": q},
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
    total = repo.contar_pessoas(busca, conn)
    paginacao = paginar(total, page, page_size_resolvido, primeiro_registro=primeiro_registro)
    pessoas = repo.listar_pessoas(busca, conn, offset=paginacao["offset"], limit=page_size_resolvido)
    pessoas = repo.anexar_outras_pessoas_com_numero([dict(p) for p in pessoas], "id", conn)
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/lista.html",
        {"pessoas": pessoas, "paginacao": paginacao, "q": q},
    )


# Item 3.38: busca por POST, para o texto digitado (que pode ser um CPF) não ir para a URL.
@router.post("/buscar-pessoa", response_class=HTMLResponse)
def buscar_pessoa(
    request: Request,
    q: str = Form(""),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    profissional_id = usuario_id if papel == "profissional" else None
    pessoas = repo.buscar_pessoas_autocomplete(q, conn, profissional_id) if len(q) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/pacientes/buscar_pessoa_resultados.html",
        {"pessoas": [dict(p) for p in pessoas]},
    )


# Item 3.2: aviso enquanto digita, por POST para CPF, e-mail e telefone não irem para a URL (item 3.9).
@router.post("/possiveis-duplicadas", response_class=HTMLResponse)
def possiveis_duplicadas(
    request: Request,
    nome_completo: str = Form(""),
    cpf: str = Form(""),
    email: str = Form(""),
    data_nascimento: str = Form(""),
    telefone: str = Form(""),
    nome: str = Form(""),
    numero: str = Form(""),
    contexto: str = Query("pessoa"),
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    dados = {
        "nome_completo": nome_completo or nome,
        "cpf": cpf,
        "email": email,
        "data_nascimento": data_nascimento,
        "telefone": telefone or numero,
    }
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/aviso_duplicidade.html",
        {
            "possiveis_duplicadas": svc_duplicidade.procurar_possiveis_duplicadas(
                dados, conn, profissional_id=usuario_id if papel == "profissional" else None
            ),
            "contexto": contexto if contexto in ("pessoa", "paciente", "convite", "contato") else "pessoa",
        },
    )


# Item 3.6: lista de possíveis cadastros duplicados; antes das rotas com {pessoa_id}.
def _contexto_duplicidades(
    q: str,
    marcados: str,
    page: int,
    page_size: int | None,
    conn: sqlite3.Connection,
    primeiro_registro: int | None = None,
) -> dict:
    listar = svc_duplicidade.listar_nao_duplicidades if marcados else svc_duplicidade.listar_pares_suspeitos
    itens = listar(conn, q or None)
    page_size_resolvido = resolver_page_size(page_size)
    paginacao = paginar(len(itens), page, page_size_resolvido, primeiro_registro=primeiro_registro)
    return {
        "itens": itens[paginacao["offset"] : paginacao["offset"] + page_size_resolvido],
        "paginacao": paginacao,
        "q": q,
        "marcados": "1" if marcados else "",
        "rotulos": svc_duplicidade.ROTULOS_MOTIVO,
    }


@router.get("/duplicidades", response_class=HTMLResponse, dependencies=_SO_ADMINISTRADOR)
def duplicidades(
    request: Request,
    q: str = "",
    marcados: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_db),
):
    contexto = _contexto_duplicidades(q, marcados, page, page_size, conn)
    return _templates.TemplateResponse(request, "pessoas/duplicidades.html", contexto)


@router.get("/duplicidades/lista", response_class=HTMLResponse, dependencies=_SO_ADMINISTRADOR)
def duplicidades_lista(
    request: Request,
    q: str = "",
    marcados: str = "",
    page: int = 1,
    page_size: int | None = Query(None),
    primeiro_registro: int | None = Query(None),
    conn: sqlite3.Connection = Depends(get_db),
):
    contexto = _contexto_duplicidades(q, marcados, page, page_size, conn, primeiro_registro)
    return _templates.TemplateResponse(request, "partials/pessoas/duplicidades_lista.html", contexto)


def _url_duplicidades(ret_page: int, ret_q: str, ret_page_size: int, marcados: bool = False) -> str:
    params = {"page": max(1, ret_page), "page_size": resolver_page_size(ret_page_size)}
    if ret_q:
        params["q"] = ret_q
    if marcados:
        params["marcados"] = "1"
    return f"/pessoas/duplicidades?{urlencode(params)}"


def _voltar_para_duplicidades(ret_page: int, ret_q: str, ret_page_size: int, marcados: bool = False):
    return RedirectResponse(url=_url_duplicidades(ret_page, ret_q, ret_page_size, marcados), status_code=303)


@router.post("/duplicidades/nao-duplicidade", dependencies=_SO_ADMINISTRADOR)
def post_nao_duplicidade(
    pessoa_a_id: int = Form(...),
    pessoa_b_id: int = Form(...),
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_duplicidade.marcar_nao_duplicidade(pessoa_a_id, pessoa_b_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    return _voltar_para_duplicidades(ret_page, ret_q, ret_page_size)


@router.post("/duplicidades/{marca_id}/desfazer", dependencies=_SO_ADMINISTRADOR)
def post_desfazer_nao_duplicidade(
    marca_id: int,
    ret_page: int = Form(1),
    ret_q: str = Form(""),
    ret_page_size: int = Form(0),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    try:
        svc_duplicidade.desfazer_nao_duplicidade(marca_id, usuario_id, conn)
    except ValueError as e:
        raise ErroTela(str(e), status_code=404) from None
    return _voltar_para_duplicidades(ret_page, ret_q, ret_page_size, marcados=True)


@router.get(
    "/novo",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def get_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
):
    return _templates.TemplateResponse(request, "pessoas/form.html", {"dados": {}})


@router.post(
    "/novo",
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
async def post_novo(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = dict(form)
    barreira = svc_duplicidade.barreira_envio(dados, conn)
    if barreira:
        return _templates.TemplateResponse(
            request, "pessoas/form.html", {**barreira, "dados": dados, "contexto": "pessoa"}, status_code=422
        )
    try:
        pessoa_id = svc.criar_pessoa_standalone(dados, conn, usuario_id=usuario_id)
    except ValueError as e:
        return _templates.TemplateResponse(
            request,
            "pessoas/form.html",
            {"erro": str(e), "dados": dados},
            status_code=422,
        )
    return RedirectResponse(url=f"/pessoas/{pessoa_id}", status_code=303)


@router.post("/novo-inline")
async def post_novo_inline(
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = dict(form)
    if not dados.get("telefone", "").strip():
        raise ErroTela("Telefone é obrigatório", 422)
    barreira = svc_duplicidade.barreira_envio(dados, conn, usuario_id if papel == "profissional" else None)
    if barreira:
        return JSONResponse(barreira, status_code=409)
    try:
        pessoa_id = svc.criar_pessoa_standalone(dados, conn, usuario_id=usuario_id)
    except ValueError as e:
        # Item 1.125: 409 nesta rota é a barreira de duplicidade (cadastro-rapido-pessoa.js:84).
        raise ErroTela(str(e), status_code=422) from None
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    return JSONResponse(
        {
            "pessoa_id": pessoa_id,
            "nome": pessoa["nome_completo"],
            "telefone": pessoa["telefone"] or "",
        }
    )


_MSG_PESSOA_FORA_DOS_ATENDIMENTOS = "Esta pessoa não é paciente seu nem responsável por um paciente seu."


# Item 25.6: o profissional só vê e muda o consentimento de quem ele atende. Pela regra do §4.7, 404 para a pessoa
# que não existe e 403 para a que existe (o nome dela já aparece na busca de pessoa).
def _exigir_pessoa_do_usuario(pessoa_id: int, usuario_id: int, papel: str, conn: sqlite3.Connection) -> None:
    if not repo.buscar_pessoa_por_id(pessoa_id, conn):
        raise ErroTela("Pessoa não encontrada", 404)
    if papel == "profissional" and not repo.pessoa_atendida_por_usuario(pessoa_id, usuario_id, conn):
        raise ErroTela(_MSG_PESSOA_FORA_DOS_ATENDIMENTOS, 403)


@router.get("/{pessoa_id}/optin-widget", response_class=HTMLResponse, dependencies=[Depends(recusar_pessoa_mesclada)])
def get_optin_widget(
    pessoa_id: int,
    request: Request,
    inline: bool = False,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    _exigir_pessoa_do_usuario(pessoa_id, usuario_id, papel, conn)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    pessoa = dict(pessoa)
    optin_status = None
    if pessoa.get("telefone"):
        optin_status = repo_msg.buscar_optin_status(pessoa_id, pessoa["telefone"], conn)
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/optin_widget.html",
        {
            "pessoa_id": pessoa_id,
            "telefone": pessoa.get("telefone"),
            "optin_status": optin_status,
            "nome": pessoa.get("nome_completo"),
            "inline": inline,
        },
    )


@router.post("/{pessoa_id}/optin", response_class=HTMLResponse, dependencies=[Depends(recusar_pessoa_mesclada)])
async def post_optin(
    pessoa_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    numero = (form.get("numero") or "").strip()
    nome = (form.get("nome") or "").strip()
    inline = form.get("inline") == "1"
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    _exigir_pessoa_do_usuario(pessoa_id, usuario_id, papel, conn)
    if not numero:
        resp = _templates.TemplateResponse(
            request,
            "partials/pessoas/optin_widget.html",
            {"pessoa_id": pessoa_id, "telefone": numero, "optin_status": None, "nome": nome, "inline": inline},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = f"#optin-widget-{pessoa_id}"
        resp.headers["HX-Reswap"] = "outerHTML"
        aplicar_toast(resp, erro="Número obrigatório para registrar o consentimento.")
        return resp
    ip = origem_do_pedido(request) or None
    try:
        await optin_manager.conceder_optin(pessoa_id, numero, "manual", ip, conn, usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    optin_status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/optin_widget.html",
        {"pessoa_id": pessoa_id, "telefone": numero, "optin_status": optin_status, "nome": nome, "inline": inline},
    )


@router.post("/{pessoa_id}/optout", response_class=HTMLResponse, dependencies=[Depends(recusar_pessoa_mesclada)])
async def post_optout(
    pessoa_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    numero = (form.get("numero") or "").strip()
    nome = (form.get("nome") or "").strip()
    inline = form.get("inline") == "1"
    # Item 1.125: pessoa que não existe dava 500 (chave do banco) no consentimento e sucesso falso na revogação.
    _exigir_pessoa_do_usuario(pessoa_id, usuario_id, papel, conn)
    if not numero:
        resp = _templates.TemplateResponse(
            request,
            "partials/pessoas/optin_widget.html",
            {"pessoa_id": pessoa_id, "telefone": numero, "optin_status": None, "nome": nome, "inline": inline},
            status_code=422,
        )
        resp.headers["HX-Retarget"] = f"#optin-widget-{pessoa_id}"
        resp.headers["HX-Reswap"] = "outerHTML"
        aplicar_toast(resp, erro="Número obrigatório para revogar o consentimento.")
        return resp
    try:
        await optin_manager.revogar_optin(pessoa_id, numero, "revogado_manualmente", conn, usuario_id=usuario_id)
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    optin_status = repo_msg.buscar_optin_status(pessoa_id, numero, conn)
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/optin_widget.html",
        {"pessoa_id": pessoa_id, "telefone": numero, "optin_status": optin_status, "nome": nome, "inline": inline},
    )


@router.get(
    "/{pessoa_id}",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def detalhes(
    pessoa_id: int,
    request: Request,
    ret_source: str = "",
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    destino = repo_mesclagem.buscar_destino_da_pessoa(pessoa_id, conn)
    if destino:
        return RedirectResponse(url=f"/pessoas/{destino}", status_code=303)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ErroTela("Pessoa não encontrada", 404)
    paciente = repo.buscar_paciente_por_pessoa_id(pessoa_id, conn)
    mesclada_de = request.query_params.get("mesclagem", "")
    resumo_mesclagem = (
        svc_mesclagem.resumo_da_mesclagem(int(mesclada_de), pessoa_id, conn) if mesclada_de.isdecimal() else None
    )
    usuario_vinculado = repo_identity.buscar_usuario_por_pessoa_id(pessoa_id, conn)
    return _templates.TemplateResponse(
        request,
        "pessoas/detalhes.html",
        {
            "pessoa": dict(pessoa),
            "paciente_id": paciente["id"] if paciente else None,
            "usuario_vinculado": dict(usuario_vinculado) if usuario_vinculado else None,
            "outras_pessoas_numero": repo.listar_outras_pessoas_com_numero(pessoa["telefone"] or "", pessoa_id, conn),
            "mesclagem_ok": resumo_mesclagem is not None,
            "resumo_mesclagem": resumo_mesclagem or [],
            "ret_source": ret_source,
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
        },
    )


@router.post(
    "/{pessoa_id}/tornar-usuario",
    dependencies=[Depends(papel_permitido("administrador", "colaborador")), Depends(recusar_pessoa_mesclada)],
)
async def post_tornar_usuario(
    pessoa_id: int,
    request: Request,
    papel: Literal["profissional", "colaborador"] = Form(...),
    email: str = Form(...),
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    # Item 1.106: pessoa que não existe dava "Não foi possível concluir o cadastro." (422) pela chave do banco.
    if not repo.buscar_pessoa_por_id(pessoa_id, conn):
        raise ErroTela("Pessoa não encontrada", 404)
    try:
        _novo_id, canal = await svc_identity_usuarios.criar_usuario_para_pessoa(
            pessoa_id, email, papel, usuario_id, conn
        )
    except ValueError as e:
        raise ErroTela(str(e), status_code=status_da_recusa(e)) from None
    email_normalizado = email.strip().lower()
    envio = f"{_ENVIO_CODIGO[canal]} {_PASSO_CODIGO}" if canal in _ENVIO_CODIGO else _SEM_ENVIO_CODIGO
    link = _montar_link_codigo(request)
    mensagem = _MENSAGEM_TORNAR_USUARIO.format(nome=nome_sistema(), email=email_normalizado, envio=envio, link=link)
    return JSONResponse({"mensagem": mensagem, "canal": canal})


@router.get(
    "/{pessoa_id}/editar",
    response_class=HTMLResponse,
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
def get_editar(
    pessoa_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    destino = repo_mesclagem.buscar_destino_da_pessoa(pessoa_id, conn)
    if destino:
        return RedirectResponse(url=f"/pessoas/{destino}", status_code=303)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ErroTela("Pessoa não encontrada", 404)
    pessoa = dict(pessoa)
    optin_status = None
    if pessoa.get("telefone"):
        optin_status = repo_msg.buscar_optin_status(pessoa_id, pessoa["telefone"], conn)
    return _templates.TemplateResponse(
        request,
        "pessoas/form.html",
        {
            "pessoa": pessoa,
            "dados": {},
            "ret_page": ret_page,
            "ret_q": ret_q,
            "ret_page_size": ret_page_size,
            "optin_status": optin_status,
        },
    )


@router.post(
    "/{pessoa_id}/editar",
    dependencies=[Depends(papel_permitido("administrador", "colaborador")), Depends(recusar_pessoa_mesclada)],
)
async def post_editar(
    pessoa_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    dados = dict(form)
    try:
        _ret_page = int(dados.pop("ret_page", "0") or "0")
    except ValueError:
        _ret_page = 0
    _ret_q = dados.pop("ret_q", "")
    try:
        _ret_page_size = int(dados.pop("ret_page_size", "0") or "0")
    except ValueError:
        _ret_page_size = 0
    try:
        svc.atualizar_pessoa_standalone(pessoa_id, dados, conn, usuario_id=usuario_id)
    except ValueError as e:
        pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
        if not pessoa:
            raise ErroTela("Pessoa não encontrada", 404) from None
        pessoa_erro = dict(pessoa)
        optin_status = None
        if pessoa_erro.get("telefone"):
            optin_status = repo_msg.buscar_optin_status(pessoa_id, pessoa_erro["telefone"], conn)
        pessoa_erro.update({k: v for k, v in dados.items() if k in pessoa_erro and k != "id"})
        return _templates.TemplateResponse(
            request,
            "pessoas/form.html",
            {
                "pessoa": pessoa_erro,
                "erro": str(e),
                "dados": {},
                "ret_page": _ret_page,
                "ret_q": _ret_q,
                "ret_page_size": _ret_page_size,
                "optin_status": optin_status,
            },
            status_code=422,
        )
    if _ret_page:
        qs = f"page={_ret_page}&page_size={resolver_page_size(_ret_page_size)}"
        if _ret_q:
            qs += f"&q={quote(_ret_q)}"
        return RedirectResponse(url=f"/pessoas/?ok=1&{qs}&_anchor=pessoa-row-{pessoa_id}", status_code=303)
    return RedirectResponse(url=f"/pessoas/{pessoa_id}", status_code=303)


_SEM_CONFIRMACAO = "Marque a confirmação para mesclar."


@router.get("/{pessoa_id}/mesclar", response_class=HTMLResponse, dependencies=_SO_ADMINISTRADOR)
def get_mesclar(pessoa_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    destino = repo_mesclagem.buscar_destino_da_pessoa(pessoa_id, conn)
    if destino:
        return RedirectResponse(url=f"/pessoas/{destino}", status_code=303)
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ErroTela("Pessoa não encontrada", 404)
    sugestoes = svc_duplicidade.procurar_possiveis_duplicadas(dict(pessoa), conn, ignorar_pessoa_id=pessoa_id)
    return _templates.TemplateResponse(
        request, "pessoas/mesclar.html", {"pessoa": dict(pessoa), "sugestoes": sugestoes}
    )


# Item 3.46: o texto da busca pode ser um CPF e vai no corpo do pedido, como em /pessoas/buscar-pessoa.
@router.post(
    "/{pessoa_id}/mesclar/buscar",
    response_class=HTMLResponse,
    dependencies=[*_SO_ADMINISTRADOR, Depends(recusar_pessoa_mesclada)],
)
def post_mesclar_buscar(
    pessoa_id: int, request: Request, q: str = Form(default=""), conn: sqlite3.Connection = Depends(get_db)
):
    achadas = repo.buscar_pessoas_autocomplete(q, conn) if len(q) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/pessoas/mesclar_resultados.html",
        {"pessoa_id": pessoa_id, "q": q, "pessoas": [dict(p) for p in achadas if p["id"] != pessoa_id]},
    )


def _tela_comparacao(
    request: Request,
    mantida_id: int,
    absorvida_id: int,
    conn: sqlite3.Connection,
    escolhas: dict | None = None,
    erro: str = "",
    status_code: int = 200,
    retorno: dict | None = None,
):
    # Item 17.42: vindo da lista de possíveis duplicidades, Voltar e Cancelar voltam a ela.
    retorno = {"ret_page": 0, "ret_q": "", "ret_page_size": 0, **(retorno or {})}
    lados = {}
    for lado, pessoa_id in (("mantida", mantida_id), ("absorvida", absorvida_id)):
        pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
        if not pessoa:
            raise ErroTela("Cadastro não encontrado.", 404)
        usuario = repo_identity.buscar_usuario_por_pessoa_id(pessoa_id, conn)
        lados[lado] = {
            **dict(pessoa),
            "eh_paciente": bool(repo.buscar_paciente_por_pessoa_id(pessoa_id, conn)),
            "usuario_papel": usuario["papel"] if usuario else None,
        }
    previa = svc_mesclagem.prever_mesclagem(mantida_id, absorvida_id, conn)
    marcados = {
        campo: svc_mesclagem.lado_padrao(lados["mantida"], lados["absorvida"], campo)
        for campo in (*svc_mesclagem.CAMPOS_ESCOLHA, *svc_mesclagem.CAMPOS_SEM_ESCOLHA, "cpf")
    }
    marcados.update(escolhas or {})
    return _templates.TemplateResponse(
        request,
        "pessoas/mesclar_comparar.html",
        {
            **lados,
            "marcados": marcados,
            "bloqueios": previa["bloqueios"],
            "resumo": svc_mesclagem.resumir(previa["contagens"]),
            "erro": erro,
            "voltar_url": _url_duplicidades(**retorno) if retorno["ret_page"] else "",
            "ret_qs": urlencode(retorno) if retorno["ret_page"] else "",
            "ret_page": retorno["ret_page"],
            "ret_q": retorno["ret_q"],
            "ret_page_size": retorno["ret_page_size"],
        },
        status_code=status_code,
    )


def _retorno_do_form(form) -> dict:
    pagina = form.get("ret_page", "")
    tamanho = form.get("ret_page_size", "")
    return {
        "ret_page": int(pagina) if pagina.isdecimal() else 0,
        "ret_q": form.get("ret_q", ""),
        "ret_page_size": int(tamanho) if tamanho.isdecimal() else 0,
    }


@router.get("/{mantida_id}/mesclar/{absorvida_id}", response_class=HTMLResponse, dependencies=_SO_ADMINISTRADOR)
def get_mesclar_comparar(
    mantida_id: int,
    absorvida_id: int,
    request: Request,
    ret_page: int = 0,
    ret_q: str = "",
    ret_page_size: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
):
    retorno = {"ret_page": ret_page, "ret_q": ret_q, "ret_page_size": ret_page_size}
    return _tela_comparacao(request, mantida_id, absorvida_id, conn, retorno=retorno)


@router.post("/{mantida_id}/mesclar/{absorvida_id}", dependencies=_SO_ADMINISTRADOR)
async def post_mesclar(
    mantida_id: int,
    absorvida_id: int,
    request: Request,
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
):
    form = await request.form()
    escolhas = {k.removeprefix("escolha_"): v for k, v in form.items() if k.startswith("escolha_")}
    retorno = _retorno_do_form(form)
    if form.get("confirmar") != "1":
        return _tela_comparacao(
            request, mantida_id, absorvida_id, conn, escolhas, _SEM_CONFIRMACAO, 422, retorno=retorno
        )
    try:
        svc_mesclagem.mesclar_pessoas(mantida_id, absorvida_id, escolhas, usuario_id, conn)
    except ValueError as e:
        return _tela_comparacao(
            request, mantida_id, absorvida_id, conn, escolhas, str(e), status_da_recusa(e), retorno=retorno
        )
    return RedirectResponse(url=f"/pessoas/{mantida_id}?mesclagem={absorvida_id}", status_code=303)
