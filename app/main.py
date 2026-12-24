import asyncio
import html
import logging
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import csp, marca
from app.database import get_connection, otimizar_banco, run_migrations
from app.dependencies import exigir_cobranca_whatsapp, exigir_segredo_de_sessao, get_db, papel_permitido
from app.erros import ErroTela, pagina_erro, pedido_de_navegacao, resposta_erro
from app.routers import (
    agendamentos,
    api,
    atendimento,
    calendario,
    dashboard,
    documentos,
    editor_imagens,
    financeiro,
    identity,
    identity_usuarios,
    implantacao,
    mensageria,
    pacientes,
    pagamentos_cadastro,
    pagamentos_webhook,
    pessoas,
    pessoas_juridicas,
    pops,
    profissional,
    prontuarios,
    relatorio_csp,
    servicos,
    sobre,
    whatsapp,
)
from app.services import identidade_sistema
from app.services.implantacao import gate, orquestrador
from app.settings import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", force=True)

_ICP_LOG = logging.getLogger("app.icp")
_LOG = logging.getLogger("app.main")


def _verificar_icp_startup() -> None:
    """Informa o nível PAdES disponível no startup; nunca aborta a inicialização."""
    try:
        from app.services.icp_trust import carregar_certificados_pem
        from app.settings import settings

        tem_tsa = bool(settings.tsa_url)
        bundle_path = settings.icp_trust_bundle_path
        tem_bundle = bool(bundle_path and carregar_certificados_pem(bundle_path))

        if tem_tsa and tem_bundle:
            nivel = "PAdES B-LT (LTV)"
        elif tem_tsa:
            nivel = "PAdES B-T"
        else:
            nivel = "PAdES B-B"

        _ICP_LOG.info("ICP-Brasil: nível de assinatura → %s", nivel)
    except Exception as exc:
        _ICP_LOG.warning("Verificação ICP no startup falhou (não fatal): %s", type(exc).__name__)


def _carregar_identidade() -> None:
    conn = get_connection()
    try:
        identidade_sistema.carregar(conn)
    finally:
        conn.close()


def _aquecer_weasyprint() -> None:
    """Paga o custo de import do WeasyPrint (GTK/Pango/Cairo) em thread separada, para
    que o primeiro PDF gerado após o startup não pague esse custo (D2e)."""
    try:
        import weasyprint  # noqa: F401
    except Exception as exc:
        _ICP_LOG.warning("Warm-up do WeasyPrint falhou (não fatal): %s", type(exc).__name__)


_STATIC_DIR = Path(__file__).parent / "static"


def _registrar_erro_da_tarefa(tarefa: asyncio.Task) -> None:
    # Item 19.147: o laço de fundo que para com erro não tem quem leia o erro; ele vai ao log.
    if tarefa.cancelled() or tarefa.exception() is None:
        return
    _LOG.error("A tarefa %s parou com erro", tarefa.get_name(), exc_info=tarefa.exception())


def _fechar_importacoes_interrompidas() -> None:
    # Item 24.141: na subida nenhuma importação roda neste processo; o lote que ficou em andamento parou no meio.
    try:
        orquestrador.fechar_lotes_interrompidos()
    except Exception:
        _LOG.exception("Falha ao fechar as importações interrompidas na subida (o serviço sobe assim mesmo)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.settings import settings

    if settings.testing:
        yield
        return

    exigir_segredo_de_sessao()
    run_migrations()
    _fechar_importacoes_interrompidas()
    _carregar_identidade()
    _verificar_icp_startup()
    threading.Thread(target=_aquecer_weasyprint, daemon=True).start()

    from app.whatsapp.dispatcher import iniciar_dispatcher
    from app.whatsapp.lgpd import iniciar_purge_loop
    from app.whatsapp.midias import iniciar_loop_midias
    from app.whatsapp.scheduler import iniciar_scheduler
    from app.whatsapp.templates_sync import iniciar_loop_sincronizacao

    # A credencial WhatsApp agora vive em usuario_whatsapp_config (banco), não
    # em .env — cada loop resolve a configuração vigente por ciclo e não faz
    # nada se ainda não houver administrador configurado. Por isso os loops
    # sempre iniciam: configurar o WhatsApp pela UI passa a valer no próximo
    # ciclo, sem precisar reiniciar o servidor.
    tarefas = [
        asyncio.create_task(iniciar_dispatcher(), name="dispatcher"),
        asyncio.create_task(iniciar_loop_sincronizacao(), name="sincronizacao_de_modelos"),
        asyncio.create_task(iniciar_scheduler(), name="agendador"),
        asyncio.create_task(iniciar_purge_loop(), name="purga_lgpd"),
        asyncio.create_task(iniciar_loop_midias(), name="midias"),
    ]
    for tarefa in tarefas:
        tarefa.add_done_callback(_registrar_erro_da_tarefa)

    yield

    for tarefa in tarefas:
        tarefa.cancel()
    # Item 19.147: o erro de um laço já foi ao log; o encerramento segue para os fechamentos e o otimizar_banco().
    await asyncio.gather(*tarefas, return_exceptions=True)

    from app.services.email.brevo import fechar as fechar_brevo
    from app.services.pagamentos.asaas import fechar as fechar_asaas
    from app.whatsapp.api_client import fechar

    await fechar()
    await fechar_brevo()
    await fechar_asaas()

    otimizar_banco()


# Sem /docs, /redoc e /openapi.json: a lista de rotas e campos não fica aberta a quem não tem login.
app = FastAPI(
    title=marca.nome_sistema(),
    version="1.4.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_ORIGENS_VALIDAR_ITI = r"^https://(validar\.iti\.gov\.br|h-validar\.iti\.gov\.br|validar\.teste\.iti\.br)$"

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_ORIGENS_VALIDAR_ITI,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

_METODOS_MUTANTES = {"POST", "PUT", "PATCH", "DELETE"}


def _conexao_para_gate() -> tuple[sqlite3.Connection, bool]:
    # Reaproveita app.dependency_overrides[get_db] quando presente (testes: client/
    # client_autenticado já isolam get_db do banco real por essa mesma chave, ver
    # tests/conftest.py) — nunca abre uma conexão real durante a suíte de testes (T1).
    # Fora de teste, dependency_overrides está vazio e a conexão real é aberta e fechada
    # normalmente aqui.
    override = app.dependency_overrides.get(get_db)
    if override is not None:
        return next(override()), False
    return get_connection(), True


@app.middleware("http")
async def gate_manutencao_implantacao(request: Request, call_next):
    # Gate de manutenção (D2, Fase 2 do Autoatendimento de Implantação) — bloqueia toda
    # rota de escrita enquanto um lote de implantação em modo --executar estiver em
    # andamento. Não há exceção de rota codificada aqui: a rota de acompanhamento do lote
    # (§4.3 da especificação, routers/implantacao.py) é GET e não passa por este gate.
    if request.method in _METODOS_MUTANTES:
        conn, deve_fechar = _conexao_para_gate()
        try:
            ativo = gate.gate_ativo(conn)
        finally:
            if deve_fechar:
                conn.close()
        if ativo:
            return resposta_erro(
                request,
                "Manutenção em andamento: uma migração de dados está sendo executada. "
                "Tente novamente em alguns minutos.",
                503,
            )
    return await call_next(request)


@app.middleware("http")
async def politica_csp(request: Request, call_next):
    # Item 24.120: a política vale (Content-Security-Policy); o que ela bloqueia é avisado em /csp-relatorio
    return _com_politica_csp(await call_next(request))


@app.middleware("http")
async def cabecalhos_seguranca(request: Request, call_next):
    # Item 24.121: em toda resposta do app; o que a rota já manda (anexos) não é trocado
    return _com_cabecalhos_seguranca(await call_next(request))


def _montar_marca(aplicacao: FastAPI, diretorio: str) -> None:
    if not diretorio:
        return
    faltando = [nome for nome in marca.ARQUIVOS_MARCA if not (Path(diretorio) / nome).is_file()]
    if faltando:
        _LOG.warning("QUION_MARCA_DIR sem os arquivos de marca: %s", ", ".join(faltando))
    aplicacao.mount("/static/img/marca", StaticFiles(directory=diretorio), name="marca")


def _avisar_nomes_invalidos() -> None:
    pares = (("QUION_MARCA_NOME", settings.marca_nome), ("QUION_SUPORTE_NOME", settings.suporte_nome))
    for variavel, valor in pares:
        if valor.strip() and marca.normalizar_nome(valor) is None:
            _LOG.warning("%s inválido; usando o nome padrão", variavel)


def _servir_marca(arquivo: str):
    def servir():
        caminho = identidade_sistema.caminho_imagem(arquivo)
        if not caminho.is_file():
            raise ErroTela("Imagem não encontrada", 404)
        return FileResponse(caminho, media_type="image/png")

    return servir


def _rotas_da_marca(aplicacao: FastAPI) -> None:
    # Item 18.33: antes da pasta da instalação e de /static, valem as imagens aplicadas no card
    for arquivo in marca.ARQUIVOS_MARCA:
        aplicacao.add_api_route(
            f"/static/img/marca/{arquivo}", _servir_marca(arquivo), methods=["GET"], include_in_schema=False
        )


_rotas_da_marca(app)
_montar_marca(app, settings.marca_dir)
_avisar_nomes_invalidos()
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


_CABECALHOS_SEGURANCA = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), payment=(), usb=()",
    "X-Frame-Options": "SAMEORIGIN",
}


def _com_cabecalhos_seguranca(resposta):
    for nome, valor in _CABECALHOS_SEGURANCA.items():
        resposta.headers.setdefault(nome, valor)
    return resposta


def _com_politica_csp(resposta):
    if resposta.headers.get("content-type", "").startswith("text/html"):
        resposta.headers.setdefault(csp.CABECALHO, csp.politica_com_nonce(csp.novo_nonce()))
    return resposta


_MENSAGENS_HTTP = {
    404: "A página que você procurou não existe ou foi removida.",
    405: "Este endereço não pode ser aberto diretamente. Volte à tela anterior e use o botão da própria tela.",
}


def _aviso_de_sessao_no_voltar(destino: str) -> HTMLResponse:
    # No Voltar o htmx 1.9 troca a página pela resposta sem ler o HX-Redirect: htmx.js leva a aba ao destino.
    corpo = (
        '<main><p class="alert alert-warning">Sua sessão terminou. '
        f'<a href="{html.escape(destino)}">Entrar novamente</a></p></main>'
    )
    return HTMLResponse(corpo, headers={"HX-Redirect": destino})


@app.exception_handler(ErroTela)
async def erro_tela_handler(request: Request, exc: ErroTela):
    return resposta_erro(request, exc.mensagem, exc.status_code)


@app.exception_handler(StarletteHTTPException)
async def http_erro_handler(request: Request, exc: StarletteHTTPException):
    # Item 19.171: o htmx segue o 302 por baixo e põe a tela de login dentro do trecho da tela.
    destino = (exc.headers or {}).get("Location")
    if exc.status_code < 400 and destino and request.headers.get("hx-request"):
        if request.headers.get("hx-history-restore-request"):
            return _aviso_de_sessao_no_voltar(destino)
        return Response(status_code=204, headers={"HX-Redirect": destino})
    if exc.status_code < 400 or not pedido_de_navegacao(request):
        return await http_exception_handler(request, exc)
    mensagem = _MENSAGENS_HTTP.get(exc.status_code)
    if not mensagem:
        mensagem = exc.detail if isinstance(exc.detail, str) and exc.detail else "Não foi possível concluir o pedido."
    return pagina_erro(request, mensagem, exc.status_code)


@app.exception_handler(RequestValidationError)
async def validacao_erro_handler(request: Request, exc: RequestValidationError):
    if not pedido_de_navegacao(request):
        return await request_validation_exception_handler(request, exc)
    return pagina_erro(request, "O endereço ou os dados enviados não são válidos. Volte e tente de novo.", 422)


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    _LOG.exception("Erro não tratado em %s %s", request.method, request.url.path)
    # Item 24.121: esta resposta sai por fora dos middlewares http, então os cabeçalhos entram aqui
    if pedido_de_navegacao(request):
        resposta = pagina_erro(request, "Erro interno do servidor. Tente de novo; se continuar, avise o suporte.", 500)
    else:
        resposta = JSONResponse({"erro": "Erro interno do servidor"}, status_code=500)
    return _com_cabecalhos_seguranca(_com_politica_csp(resposta))


def _com_versao_da_marca(texto: str) -> str:
    # Item 18.33: imagem nova da marca muda o sw.js e a página offline, e o navegador busca as imagens de novo
    for arquivo in ("favicon.png", "icone.png"):
        endereco = f"/static/img/marca/{arquivo}"
        texto = texto.replace(endereco, f"{endereco}?v=m{marca.versao_imagens()}")
    return texto


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return Response(
        _com_versao_da_marca((_STATIC_DIR / "js" / "sw.js").read_text(encoding="utf-8")),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache, no-store"},
    )


def _manifesto() -> dict:
    nome = marca.nome_sistema()
    return {
        "name": f"{nome} Gestão de Atendimentos",
        "short_name": nome,
        "description": "Gestão de atendimentos para profissionais autônomos",
        "start_url": "/atendimento",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#0f172a",
        "lang": "pt-BR",
        "icons": [
            {
                "src": f"/static/img/marca/icon-{lado}.png?v=m{marca.versao_imagens()}",
                "sizes": f"{lado}x{lado}",
                "type": "image/png",
                "purpose": "any maskable",
            }
            for lado in (192, 512)
        ],
    }


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return JSONResponse(_manifesto(), media_type="application/manifest+json")


@app.get("/offline", include_in_schema=False)
def offline_page():
    return HTMLResponse(_com_versao_da_marca((_STATIC_DIR / "offline.html").read_text(encoding="utf-8")))


app.include_router(api.router, prefix="/api")
app.include_router(editor_imagens.router, prefix="/api/editor")
app.include_router(dashboard.router, prefix="/dashboard")
app.include_router(agendamentos.router, prefix="/agendamentos")
app.include_router(identity.router, prefix="/identity")
app.include_router(identity_usuarios.router, prefix="/identity/usuarios")
app.include_router(implantacao.router, prefix="/implantacao")
app.include_router(pessoas.router, prefix="/pessoas")
app.include_router(
    pessoas_juridicas.router,
    prefix="/pessoas-juridicas",
    dependencies=[Depends(papel_permitido("administrador"))],
)
app.include_router(pacientes.router, prefix="/pacientes")
app.include_router(
    servicos.router,
    prefix="/servicos",
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
app.include_router(atendimento.router, prefix="/atendimento")
app.include_router(prontuarios.router, prefix="/prontuarios")
app.include_router(documentos.router, prefix="/documentos")
app.include_router(pops.router, prefix="/pops")
app.include_router(profissional.router, prefix="/profissional")
app.include_router(financeiro.router, prefix="/financeiro")
app.include_router(
    calendario.router,
    prefix="/calendario",
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
app.include_router(
    mensageria.router,
    prefix="/mensageria",
    dependencies=[Depends(papel_permitido("administrador", "colaborador"))],
)
app.include_router(whatsapp.router, prefix="/whatsapp")
app.include_router(pagamentos_webhook.router)
app.include_router(
    pagamentos_cadastro.router,
    prefix="/identity/pagamentos",
    dependencies=[Depends(exigir_cobranca_whatsapp), Depends(papel_permitido("administrador"))],
)
app.include_router(sobre.router, prefix="/sobre")
app.include_router(relatorio_csp.router)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/atendimento")
