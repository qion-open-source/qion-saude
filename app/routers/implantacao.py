import asyncio
import json
import logging
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.database import _normalize_str
from app.dependencies import get_current_user, get_db, papel_permitido
from app.jinja_filters import make_templates
from app.marca import nome_sistema, nome_suporte
from app.repositories import implantacao as repo_impl
from app.repositories import pessoas as repo_pessoas
from app.services.implantacao import autoatendimento as svc_autoatendimento
from app.services.implantacao import descarte as svc_descarte
from app.services.implantacao import diagnostico as svc_diagnostico
from app.services.implantacao import mapeamento_usuarios, orquestrador, pacote, parser
from app.services.implantacao import upload as svc_upload

_log = logging.getLogger(__name__)


def _exigir_recurso_habilitado(conn: sqlite3.Connection = Depends(get_db)) -> None:
    if not svc_autoatendimento.habilitado(conn):
        raise HTTPException(status_code=404, detail="Recurso não disponível nesta instância.")


router = APIRouter(
    dependencies=[
        Depends(_exigir_recurso_habilitado),
        Depends(papel_permitido("administrador")),
    ]
)
_templates = make_templates()

# Referências das execuções de migração disparadas em segundo plano (fire-and-forget) por
# POST /executar — sem isso, o asyncio.Task pode ser coletado pelo GC no meio da execução
# (ver docs oficiais do asyncio sobre create_task). O done_callback remove a referência
# assim que a tarefa termina (sucesso ou falha).
_execucoes_em_segundo_plano: set[asyncio.Task] = set()
# Item 24.48: a confirmação espera o dry-run até este tempo e depois passa à tela de acompanhamento, bem antes dos
# 120 s do nginx (deploy/nginx.conf) e dos cerca de 125 s da Cloudflare.
_ESPERA_VALIDACAO_S = 20
# Item 24.143: extração de cada pacote em andamento; a rota de finalizar espera por ela só este tempo.
_extracoes: dict[str, asyncio.Task] = {}
_ESPERA_EXTRACAO_S = 20


@router.get("/pacotes", response_class=HTMLResponse)
def tela_envio(request: Request, usuario_id: int = Depends(get_current_user)):
    return _templates.TemplateResponse(
        request,
        "implantacao/envio.html",
        {
            "tamanho_parte": svc_upload.TAMANHO_MAXIMO_CHUNK,
            "tamanho_parte_mb": svc_upload.TAMANHO_MAXIMO_CHUNK // (1024 * 1024),
        },
    )


@router.post("/pacotes", status_code=201)
async def iniciar_pacote(usuario_id: int = Depends(get_current_user)):
    uuid = await run_in_threadpool(svc_upload.iniciar_pacote)
    return {"uuid": uuid}


@router.post("/pacotes/{uuid}/chunks/{numero}")
async def enviar_chunk(
    uuid: str,
    numero: int,
    arquivo: UploadFile,
    usuario_id: int = Depends(get_current_user),
):
    conteudo = await arquivo.read()
    try:
        await run_in_threadpool(svc_upload.salvar_chunk, uuid, numero, conteudo)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.ChunkForaDeOrdem as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except svc_upload.ChunkMuitoGrande as e:
        raise HTTPException(status_code=413, detail=str(e)) from e
    return {"numero": numero, "recebido": True}


@router.get("/pacotes/{uuid}/status")
async def status_pacote(uuid: str, usuario_id: int = Depends(get_current_user)):
    try:
        proximo = await run_in_threadpool(svc_upload.proximo_numero_esperado, uuid)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"uuid": uuid, "proximo_numero_esperado": proximo}


def _encerrar_extracao(uuid: str, tarefa: asyncio.Task) -> None:
    # A pasta extraída fica no disco e a próxima chamada a acha; a tarefa com erro fica até a rota ler o erro.
    if tarefa.cancelled() or tarefa.exception() is None:
        _extracoes.pop(uuid, None)
        return
    erro = tarefa.exception()
    if not isinstance(erro, svc_upload.ErroUploadPacote):
        _log.error("Falha ao descompactar o pacote em segundo plano: %s", type(erro).__name__)


@router.post("/pacotes/{uuid}/finalizar")
async def finalizar_pacote(uuid: str, response: Response, usuario_id: int = Depends(get_current_user)):
    # Item 24.143: o pacote grande passa dos 120 s do nginx para descompactar; a extração segue em segundo plano
    # e o navegador chama de novo enquanto a resposta for "extraindo".
    tarefa = _extracoes.get(uuid)
    if tarefa is None:
        tarefa = asyncio.create_task(run_in_threadpool(svc_upload.concatenar_e_extrair, uuid))
        _extracoes[uuid] = tarefa
        _execucoes_em_segundo_plano.add(tarefa)
        tarefa.add_done_callback(_execucoes_em_segundo_plano.discard)
        tarefa.add_done_callback(lambda t: _encerrar_extracao(uuid, t))
    await asyncio.wait({tarefa}, timeout=_ESPERA_EXTRACAO_S)
    if not tarefa.done():
        response.status_code = 202
        return {"uuid": uuid, "status": "extraindo"}
    if _extracoes.get(uuid) is tarefa:
        del _extracoes[uuid]
    try:
        pasta_extraida = tarefa.result()
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.PacoteVazio as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (svc_upload.PacoteInseguro, svc_upload.PacoteInvalido) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except svc_upload.EspacoInsuficiente as e:
        raise HTTPException(status_code=507, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Falha inesperada ao descompactar o pacote — contate o suporte {nome_suporte()}.",
        ) from e
    return {"uuid": uuid, "status": "extraido", "pasta": str(pasta_extraida)}


@router.get("/usuarios/buscar", response_class=HTMLResponse)
def buscar_usuarios(
    request: Request,
    q: str = Query(default=""),
    idx: str = Query(default="0"),
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    usuarios = repo_impl.buscar_usuarios_ativos(q, conn) if len(q.strip()) >= 2 else []
    return _templates.TemplateResponse(
        request,
        "partials/implantacao/usuarios_resultados.html",
        {"usuarios": [dict(u) for u in usuarios], "idx": idx},
    )


def _contexto_origem(uuid: str, origem: str | None, conn) -> dict:
    return {
        "origem": origem if origem is not None else svc_upload.ler_origem(uuid) or "",
        "origens": repo_impl.listar_origens(conn),
        "tamanho_maximo_origem": svc_upload.TAMANHO_MAXIMO_ORIGEM,
    }


@router.get("/pacotes/{uuid}/mapeamento", response_class=HTMLResponse)
async def tela_mapeamento(
    request: Request,
    uuid: str,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    try:
        pasta_extraida = await run_in_threadpool(svc_upload.concatenar_e_extrair, uuid)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.PacoteVazio as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (svc_upload.PacoteInseguro, svc_upload.PacoteInvalido) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except svc_upload.EspacoInsuficiente as e:
        raise HTTPException(status_code=507, detail=str(e)) from e
    try:
        legados = await run_in_threadpool(mapeamento_usuarios.resumir_usuarios_legados, pasta_extraida)
    except parser.ErroArquivoPacote as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _templates.TemplateResponse(
        request,
        "implantacao/mapeamento.html",
        {"uuid": uuid, "legados": legados, **_contexto_origem(uuid, None, conn)},
    )


# Item 1.114: usuário faltando volta à tela com as escolhas e os nomes digitados, não à página de erro.
async def _mapeamento_com_erro(
    request: Request,
    uuid: str,
    pasta_extraida: Path,
    legado: list[str],
    usuario_id_qion: list[str],
    nomes: list[str],
    erro: str,
    origem: str,
    conn,
) -> HTMLResponse:
    try:
        legados = await run_in_threadpool(mapeamento_usuarios.resumir_usuarios_legados, pasta_extraida)
    except parser.ErroArquivoPacote as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    escolhas = {}
    for i, leg in enumerate(legado):
        uid = usuario_id_qion[i].strip() if i < len(usuario_id_qion) else ""
        escolhas[leg] = {"usuario_id": uid if uid.isdigit() else "", "nome": nomes[i] if i < len(nomes) else ""}
    return _templates.TemplateResponse(
        request,
        "implantacao/mapeamento.html",
        {"uuid": uuid, "legados": legados, "erro": erro, "escolhas": escolhas, **_contexto_origem(uuid, origem, conn)},
        status_code=422,
    )


@router.post("/pacotes/{uuid}/mapeamento", response_class=HTMLResponse)
async def confirmar_mapeamento(
    request: Request,
    uuid: str,
    legado: list[str] = Form(default_factory=list),
    usuario_id_qion: list[str] = Form(default_factory=list),
    q: list[str] = Form(default_factory=list),
    origem: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    try:
        pasta_extraida = await run_in_threadpool(svc_upload.concatenar_e_extrair, uuid)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.PacoteVazio as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (svc_upload.PacoteInseguro, svc_upload.PacoteInvalido) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except svc_upload.EspacoInsuficiente as e:
        raise HTTPException(status_code=507, detail=str(e)) from e

    origem = " ".join(origem.split())
    if not origem or len(origem) > svc_upload.TAMANHO_MAXIMO_ORIGEM:
        erro = f"Informe a origem dos dados, com até {svc_upload.TAMANHO_MAXIMO_ORIGEM} caracteres."
        return await _mapeamento_com_erro(request, uuid, pasta_extraida, legado, usuario_id_qion, q, erro, origem, conn)
    pares: list[tuple[str, str]] = []
    for leg, uid in zip(legado, usuario_id_qion, strict=True):
        if not uid.strip() or not uid.strip().isdigit():
            erro = f"Selecione um usuário {nome_sistema()} válido para o usuário legado '{leg}'."
            return await _mapeamento_com_erro(
                request, uuid, pasta_extraida, legado, usuario_id_qion, q, erro, origem, conn
            )
        pares.append((leg, uid.strip()))

    await run_in_threadpool(mapeamento_usuarios.gerar_csv_profissionais, pasta_extraida, pares)
    await run_in_threadpool(svc_upload.gravar_origem, uuid, origem)
    return await _validar_e_redirecionar(uuid, pasta_extraida, origem)


def _plano_descarte(uuid: str, lote: dict, ocorrencias: list[dict]) -> svc_descarte.Plano | None:
    # Só a validação mais recente do pacote, como ele está agora, pode ter linhas descartadas.
    if lote["modo"] != "dry_run" or lote["status"] != "concluido":
        return None
    try:
        pasta_extraida = svc_upload.concatenar_e_extrair(uuid)
        pacote_hash = pacote.calcular_hash(pasta_extraida)
    except (svc_upload.ErroUploadPacote, OSError):
        return None
    if pacote_hash != lote["pacote_hash"]:
        return None
    return svc_descarte.planejar(pasta_extraida, ocorrencias)


@router.get("/pacotes/{uuid}/diagnostico/{lote_id}", response_class=HTMLResponse)
async def tela_diagnostico(
    request: Request,
    uuid: str,
    lote_id: int,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    lote = repo_impl.buscar_lote_por_id(lote_id, conn)
    if lote is None:
        raise HTTPException(status_code=404, detail="Lote de validação não encontrado.")

    ocorrencias = repo_impl.listar_ocorrencias_por_lote(lote_id, conn)
    erros = repo_impl.contar_ocorrencias_por_severidade(lote_id, "erro", conn)
    avisos = repo_impl.contar_ocorrencias_por_severidade(lote_id, "aviso", conn)
    total_pacientes = repo_pessoas.contar_pacientes(None, conn)
    ocorrencias = [dict(o) for o in ocorrencias]
    resumo = json.loads(lote["resumo_json"]) if lote["resumo_json"] else {}
    contagens = resumo.get("contagens", {})
    plano = await run_in_threadpool(_plano_descarte, uuid, lote, ocorrencias) if erros > 0 else None

    return _templates.TemplateResponse(
        request,
        "implantacao/diagnostico.html",
        {
            "uuid": uuid,
            "lote": lote,
            "ocorrencias": ocorrencias,
            "erros": erros,
            "avisos": avisos,
            "exige_confirmacao_reforcada": total_pacientes > 5,
            "resumo": resumo,
            "contagens": svc_diagnostico.linhas_contagens(contagens),
            "comunicacao": svc_diagnostico.totais_comunicacao(contagens),
            "grupos": svc_diagnostico.agrupar_ocorrencias(ocorrencias),
            "descarte_bloqueios": plano.bloqueios if plano else [],
            "descarte_resumo": svc_descarte.resumir(plano) if plano else [],
            "descarte_total": len(plano.linhas) if plano else 0,
            "frase_descarte": svc_descarte.FRASE_CONFIRMACAO,
            "tamanho_maximo_nome": svc_descarte.TAMANHO_MAXIMO_NOME,
            "descartes": repo_impl.listar_descartes_do_pacote(lote["pacote_hash"], conn),
        },
    )


@router.post("/pacotes/{uuid}/diagnostico/{lote_id}/descartar", response_class=HTMLResponse)
async def descartar_linhas_com_erro(
    uuid: str,
    lote_id: int,
    autorizado_por: str = Form(default=""),
    frase_confirmacao: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    autorizado_por = " ".join(autorizado_por.split())
    if not 3 <= len(autorizado_por) <= svc_descarte.TAMANHO_MAXIMO_NOME:
        raise HTTPException(status_code=400, detail="Informe o nome de quem autorizou o descarte na clínica.")
    if _normalize_str(frase_confirmacao) != _normalize_str(svc_descarte.FRASE_CONFIRMACAO):
        raise HTTPException(
            status_code=400, detail=f'Digite exatamente "{svc_descarte.FRASE_CONFIRMACAO}" para confirmar.'
        )
    lote = repo_impl.buscar_lote_por_id(lote_id, conn)
    if lote is None:
        raise HTTPException(status_code=404, detail="Lote de validação não encontrado.")
    if lote["modo"] != "dry_run" or lote["status"] != "concluido":
        raise HTTPException(status_code=409, detail="Só uma validação (dry-run) concluída permite descartar linhas.")

    try:
        pasta_extraida = await run_in_threadpool(svc_upload.concatenar_e_extrair, uuid)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.PacoteVazio as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (svc_upload.PacoteInseguro, svc_upload.PacoteInvalido) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except svc_upload.EspacoInsuficiente as e:
        raise HTTPException(status_code=507, detail=str(e)) from e

    hash_antes = await run_in_threadpool(pacote.calcular_hash, pasta_extraida)
    if hash_antes != lote["pacote_hash"]:
        raise HTTPException(
            status_code=409, detail="O pacote mudou desde esta validação. Abra o diagnóstico mais recente."
        )
    ocorrencias = [dict(o) for o in repo_impl.listar_ocorrencias_por_lote(lote_id, conn)]
    plano = await run_in_threadpool(svc_descarte.planejar, pasta_extraida, ocorrencias)
    if plano.bloqueios:
        raise HTTPException(status_code=409, detail=plano.bloqueios[0])
    if not plano.linhas:
        raise HTTPException(status_code=409, detail="Esta validação não tem linhas com erro para descartar.")

    # Item 1.30: a transação abre antes de reescrever o pacote, e o hash conferido acima é conferido de novo.
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        raise HTTPException(
            status_code=409, detail="Outro pedido está mexendo neste pacote. Aguarde e abra o diagnóstico mais recente."
        ) from e
    originais = None
    try:
        if await run_in_threadpool(pacote.calcular_hash, pasta_extraida) != lote["pacote_hash"]:
            raise HTTPException(
                status_code=409, detail="O pacote mudou desde esta validação. Abra o diagnóstico mais recente."
            )
        originais = await run_in_threadpool(svc_descarte.aplicar, pasta_extraida, plano)
        hash_depois = await run_in_threadpool(pacote.calcular_hash, pasta_extraida)
        svc_descarte.registrar(lote_id, (hash_antes, hash_depois), autorizado_por, usuario_id, plano, conn)
        conn.commit()
    except Exception:
        # Sem o registro, a linha não pode sair do pacote: os arquivos voltam como estavam.
        conn.rollback()
        if originais is not None:
            await run_in_threadpool(svc_descarte.gravar, pasta_extraida, originais)
        raise

    origem = await run_in_threadpool(svc_upload.ler_origem, uuid)
    return await _validar_e_redirecionar(uuid, pasta_extraida, origem)


@router.get("/descartes/{descarte_id}/linhas.zip")
def baixar_linhas_descartadas(
    descarte_id: int,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    linhas = repo_impl.listar_linhas_descartadas(descarte_id, conn)
    if not linhas:
        raise HTTPException(status_code=404, detail="Descarte não encontrado.")
    return Response(
        content=svc_descarte.arquivo_linhas(linhas),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="linhas_descartadas_{descarte_id}.zip"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/pacotes/{uuid}/diagnostico/{lote_id}/ocorrencias.csv")
def exportar_ocorrencias(
    uuid: str,
    lote_id: int,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    lote = repo_impl.buscar_lote_por_id(lote_id, conn)
    if lote is None:
        raise HTTPException(status_code=404, detail="Lote de validação não encontrado.")
    ocorrencias = [dict(o) for o in repo_impl.listar_ocorrencias_por_lote(lote_id, conn)]
    return Response(
        content=svc_diagnostico.ocorrencias_csv(ocorrencias),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="ocorrencias_lote_{lote_id}.csv"',
            "Cache-Control": "private, no-store",
        },
    )


def _registrar_erro_da_tarefa(tarefa: asyncio.Task) -> None:
    # Item 24.48: a validação ou o executar que falha depois da resposta não tem quem leia o erro; ele vai ao log.
    if tarefa.cancelled() or tarefa.exception() is None:
        return
    _log.error("Falha na importação em segundo plano", exc_info=tarefa.exception())


async def _validar_e_redirecionar(uuid: str, pasta_extraida: Path, origem: str | None) -> RedirectResponse:
    loop = asyncio.get_running_loop()
    lote_id_future: asyncio.Future[int] = loop.create_future()

    def _ao_criar_lote(lote_id: int) -> None:
        loop.call_soon_threadsafe(lote_id_future.set_result, lote_id)

    tarefa = asyncio.create_task(
        orquestrador.executar_pipeline_async(
            pasta_extraida, executar=False, ao_criar_lote=_ao_criar_lote, origem=origem
        )
    )
    _execucoes_em_segundo_plano.add(tarefa)
    tarefa.add_done_callback(_execucoes_em_segundo_plano.discard)
    tarefa.add_done_callback(_registrar_erro_da_tarefa)

    done, _ = await asyncio.wait({lote_id_future, tarefa}, return_when=asyncio.FIRST_COMPLETED)
    if lote_id_future in done:
        await asyncio.wait({tarefa}, timeout=_ESPERA_VALIDACAO_S)
    # Item 24.48: tarefa que terminou com erro não vai ao diagnóstico, que sairia limpo com o lote em andamento.
    if lote_id_future not in done or (tarefa.done() and not tarefa.cancelled() and tarefa.exception() is not None):
        raise HTTPException(
            status_code=500,
            detail=f"Falha inesperada ao validar o pacote montado — contate o suporte {nome_suporte()}.",
        )
    lote_id = lote_id_future.result()
    destino = "diagnostico" if tarefa.done() else "painel"
    return RedirectResponse(url=f"/implantacao/pacotes/{uuid}/{destino}/{lote_id}", status_code=303)


async def _executar_e_limpar_pacote(pasta_extraida: Path, uuid: str, ao_criar_lote, origem: str) -> int:
    """Encadeia a limpeza da pasta temporária do pacote ao término da migração em segundo
    plano -- só em caso de sucesso (resultado == 0), e dentro da MESMA Task já rastreada em
    _execucoes_em_segundo_plano (nunca uma Task solta nova -- ver comentário sobre GC no
    bloco de criação da tarefa)."""
    resultado = await orquestrador.executar_pipeline_async(
        pasta_extraida, executar=True, ao_criar_lote=ao_criar_lote, origem=origem
    )
    if resultado == 0:
        await run_in_threadpool(svc_upload.remover_pacote, uuid)
    return resultado


@router.post("/pacotes/{uuid}/executar", response_class=HTMLResponse)
async def executar_migracao(
    request: Request,
    uuid: str,
    confirma_avisos: str | None = Form(default=None),
    frase_confirmacao: str = Form(default=""),
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    try:
        pasta_extraida = await run_in_threadpool(svc_upload.concatenar_e_extrair, uuid)
    except svc_upload.PacoteDesconhecido as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except svc_upload.PacoteVazio as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except (svc_upload.PacoteInseguro, svc_upload.PacoteInvalido) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except svc_upload.EspacoInsuficiente as e:
        raise HTTPException(status_code=507, detail=str(e)) from e

    try:
        await run_in_threadpool(pacote.validar_estrutura, pasta_extraida)
    except parser.ErroArquivoPacote as e:
        # Pacote ainda incompleto (ex.: 00_profissionais.csv só existe após o mapeamento de
        # usuários) — não há como ter passado por um dry-run com hash correspondente.
        raise HTTPException(status_code=409, detail="Rode a validação (dry-run) antes de iniciar a migração.") from e
    pacote_hash = await run_in_threadpool(pacote.calcular_hash, pasta_extraida)
    lote_dry_run = repo_impl.buscar_ultimo_lote_por_hash(pacote_hash, "dry_run", conn)
    if lote_dry_run is None or lote_dry_run["status"] != "concluido":
        raise HTTPException(status_code=409, detail="Rode a validação (dry-run) antes de iniciar a migração.")
    origem = await run_in_threadpool(svc_upload.ler_origem, uuid)
    if not origem or _normalize_str(lote_dry_run["origem"]) != _normalize_str(origem):
        raise HTTPException(
            status_code=409, detail="Informe a origem dos dados no mapeamento e valide o pacote de novo."
        )

    erros = repo_impl.contar_ocorrencias_por_severidade(lote_dry_run["id"], "erro", conn)
    if erros > 0:
        raise HTTPException(status_code=409, detail="O pacote tem erros pendentes — corrija-os antes de executar.")

    avisos = repo_impl.contar_ocorrencias_por_severidade(lote_dry_run["id"], "aviso", conn)
    if avisos > 0 and not confirma_avisos:
        raise HTTPException(status_code=400, detail="Confirme que revisou os avisos antes de prosseguir.")

    total_pacientes = repo_pessoas.contar_pacientes(None, conn)
    if total_pacientes > 5 and _normalize_str(frase_confirmacao) != _normalize_str("EXECUTAR MIGRAÇÃO"):
        raise HTTPException(status_code=400, detail='Digite exatamente "EXECUTAR MIGRAÇÃO" para confirmar.')

    # A migração roda em segundo plano (Task própria, não starlette.BackgroundTasks — esta
    # precisa continuar executando depois da resposta ser enviada, e BackgroundTasks só roda
    # *dentro* do ciclo de vida da própria resposta). O lote_id só existe depois que
    # executar_pipeline cria e commita a linha em implantacao_lotes (dentro da worker thread
    # de anyio.to_thread.run_sync) — ao_criar_lote roda naquela thread, então a sincronização
    # de volta para o event loop usa loop.call_soon_threadsafe (asyncio.Future não é
    # thread-safe por si só).
    loop = asyncio.get_running_loop()
    lote_id_future: asyncio.Future[int] = loop.create_future()

    def _ao_criar_lote(lote_id: int) -> None:
        loop.call_soon_threadsafe(lote_id_future.set_result, lote_id)

    tarefa = asyncio.create_task(_executar_e_limpar_pacote(pasta_extraida, uuid, _ao_criar_lote, origem))
    _execucoes_em_segundo_plano.add(tarefa)
    tarefa.add_done_callback(_execucoes_em_segundo_plano.discard)
    tarefa.add_done_callback(_registrar_erro_da_tarefa)

    done, _ = await asyncio.wait({lote_id_future, tarefa}, return_when=asyncio.FIRST_COMPLETED)
    if lote_id_future in done:
        return RedirectResponse(url=f"/implantacao/pacotes/{uuid}/painel/{lote_id_future.result()}", status_code=303)

    # A tarefa terminou sem chegar a criar o lote — ex.: outra execução --executar já em
    # andamento nesta instância (checagem atômica dentro de executar_pipeline). Não há
    # painel para redirecionar.
    try:
        tarefa.result()
    except Exception:
        _log.exception("Falha inesperada ao iniciar a migração (lote nunca chegou a ser criado)")
    raise HTTPException(
        status_code=409,
        detail="Não foi possível iniciar a migração — outra execução pode estar em andamento nesta "
        "instância, ou o pacote mudou desde o dry-run. Tente novamente em instantes.",
    )


def _contexto_painel_progresso(uuid: str, lote_id: int, conn) -> tuple[dict, int]:
    lote = repo_impl.buscar_lote_por_id(lote_id, conn)
    if lote is None:
        raise HTTPException(status_code=404, detail="Lote de migração não encontrado.")

    contexto: dict = {"uuid": uuid, "lote_id": lote_id, "status": lote["status"], "modo": lote["modo"]}
    if lote["status"] == "em_andamento":
        progresso = orquestrador.ler_progresso_arquivo(lote_id) or {}
        contexto["etapa_nome"] = progresso.get("etapa_nome") or lote["etapa_nome"]
        contexto["etapa_indice"] = progresso.get("etapa_indice") or lote["etapa_indice"]
        contexto["etapa_total"] = progresso.get("etapa_total") or lote["etapa_total"]
        return contexto, 200
    if lote["modo"] == "dry_run":
        return contexto, 286

    # Concluído ou falhou: status HTTP 286 sinaliza para parar o polling (sondagem do
    # app/static/js/modules/acoes.js), que o acoes.js para ao ver o 286, como o código do
    # próprio htmx fazia com o "every Ns" — sem precedente de "parar polling
    # condicionalmente" em nenhum outro painel do QiON (mensageria/fila, optin e chat_painel
    # fazem polling indefinido, nunca precisam parar). 286 continua na faixa 2xx que o htmx
    # trata como sucesso normal de swap.
    if lote["status"] == "concluido":
        contexto["resumo"] = json.loads(lote["resumo_json"]) if lote["resumo_json"] else {}
        contexto["contagens"] = svc_diagnostico.linhas_contagens(contexto["resumo"].get("contagens", {}))
        contexto["ocorrencias"] = [dict(o) for o in repo_impl.listar_ocorrencias_por_lote(lote_id, conn)]
        contexto["descartes"] = repo_impl.listar_descartes_do_pacote(lote["pacote_hash"], conn)
    else:
        resumo = json.loads(lote["resumo_json"]) if lote["resumo_json"] else {}
        contexto["mensagem_falha"] = resumo.get("erro", "Falha desconhecida.")
    return contexto, 286


@router.get("/pacotes/{uuid}/painel/{lote_id}", response_class=HTMLResponse)
def tela_painel(
    request: Request,
    uuid: str,
    lote_id: int,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    contexto, status_code = _contexto_painel_progresso(uuid, lote_id, conn)
    if contexto["modo"] == "dry_run" and status_code == 286:
        return RedirectResponse(url=f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}", status_code=303)
    return _templates.TemplateResponse(request, "implantacao/painel.html", contexto)


@router.get("/pacotes/{uuid}/painel/{lote_id}/progresso", response_class=HTMLResponse)
def painel_progresso(
    request: Request,
    uuid: str,
    lote_id: int,
    usuario_id: int = Depends(get_current_user),
    conn=Depends(get_db),
):
    contexto, status_code = _contexto_painel_progresso(uuid, lote_id, conn)
    if contexto["modo"] == "dry_run" and status_code == 286:
        return HTMLResponse(
            "", status_code=286, headers={"HX-Redirect": f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}"}
        )
    return _templates.TemplateResponse(
        request, "partials/implantacao/painel_progresso.html", contexto, status_code=status_code
    )
