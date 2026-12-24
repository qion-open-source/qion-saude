import contextlib
import json
import logging
import re
import shutil
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

import anyio.to_thread

from app.database import _normalize_str, get_connection
from app.marca import nome_suporte
from app.repositories import implantacao as repo_impl
from app.services import auditoria
from app.services.implantacao import (
    common,
    compensacao,
    loader_agendamento_anexos,
    loader_agendamento_servicos,
    loader_agendamentos,
    loader_documentos,
    loader_operadoras,
    loader_paciente_anexos,
    loader_pacientes,
    loader_pessoas,
    loader_profissionais,
    loader_prontuarios,
    loader_servicos,
    notificacao,
    pacote,
)
from app.services.implantacao.parser import ErroArquivoPacote
from app.sync.paths_frozen import caminho_banco, pasta_quion
from app.utils import agora

_log = logging.getLogger(__name__)
_RE_ARQUIVO_DO_LOTE = re.compile(
    r"^implantacao_(\d+)\.(?:progresso\.json|compensacao\.json|vivo|validacao\.db(?:-wal|-shm|-journal)?)$"
)
_MSG_LOTE_INTERROMPIDO = "processo interrompido antes do fim (lote fechado na retomada)"


def _fazer_backup_fisico(conn: sqlite3.Connection) -> Path:
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    origem = caminho_banco()
    timestamp = agora().strftime("%Y%m%d%H%M%S")
    destino = origem.parent / f"{origem.name}.pre-implantacao-{timestamp}"
    shutil.copy2(origem, destino)
    return destino


def _reanalisar_banco(conn: sqlite3.Connection) -> None:
    # Item 24.93: a importação muda o tamanho das tabelas e PRAGMA optimize não reanalisa no SQLite 3.37.
    try:
        conn.execute("ANALYZE")
        conn.commit()
    except sqlite3.Error:
        _log.warning("ANALYZE depois da importação falhou; o ANALYZE semanal refaz as estatísticas", exc_info=True)


def _tipo_falha_inesperada() -> str:
    return f"Falha inesperada na validação — contate o suporte {nome_suporte()}"


_TIPO_PACOTE_INVALIDO = "Pacote inválido — veja o detalhe na tela de diagnóstico do lote"


_MSG_EXECUTAR_EM_ANDAMENTO = (
    "Outra implantação (modo --executar) já está em andamento nesta instância — "
    "aguarde a conclusão antes de iniciar uma nova."
)


class ErroPipeline(Exception):
    """Condição que impede o início do pipeline (gate de --executar, setup ausente)."""


class ErroCopiaValidacao(Exception):
    pass


def _executar_etapas(
    pasta_pacote: Path,
    lote_id: int,
    manifesto_path: Path,
    conn: sqlite3.Connection,
    executar: bool,
    progress_callback: Callable[[str, int, int], None] | None = None,
) -> tuple[dict, list[common.Ocorrencia]]:
    contagens: dict[str, dict] = {}
    ocorrencias: list[common.Ocorrencia] = []

    etapas = [
        (
            "profissionais",
            "00_profissionais.csv",
            lambda caminho: loader_profissionais.carregar(caminho, lote_id, conn),
        ),
        ("pessoas", "01_pessoas.csv", lambda caminho: loader_pessoas.carregar(caminho, lote_id, conn)),
        ("pacientes", "02_pacientes.csv", lambda caminho: loader_pacientes.carregar(caminho, lote_id, conn)),
        ("servicos", "03_servicos.csv", lambda caminho: loader_servicos.carregar(caminho, lote_id, conn)),
        ("operadoras", "09_operadoras.csv", lambda caminho: loader_operadoras.carregar(caminho, lote_id, conn)),
        ("agendamentos", "04_agendamentos.csv", lambda caminho: loader_agendamentos.carregar(caminho, lote_id, conn)),
        (
            "agendamento_servicos",
            "05_agendamento_servicos.csv",
            lambda caminho: loader_agendamento_servicos.carregar(caminho, lote_id, conn),
        ),
        (
            "agendamento_anexos",
            "06_agendamento_anexos.csv",
            lambda caminho: loader_agendamento_anexos.carregar(
                caminho,
                pasta_pacote / "anexos",
                lote_id,
                manifesto_path,
                conn,
                executar,
            ),
        ),
        ("prontuarios", "07_prontuarios.csv", lambda caminho: loader_prontuarios.carregar(caminho, lote_id, conn)),
        ("documentos", "08_documentos.csv", lambda caminho: loader_documentos.carregar(caminho, lote_id, conn)),
        (
            "paciente_anexos",
            "10_paciente_anexos.csv",
            lambda caminho: loader_paciente_anexos.carregar(
                caminho,
                pasta_pacote / "anexos",
                lote_id,
                manifesto_path,
                conn,
                executar,
            ),
        ),
    ]

    for indice, (nome, arquivo, fn) in enumerate(etapas, start=1):
        conn.execute(f"SAVEPOINT etapa_{nome}")
        resultado, ocorrencias_etapa = fn(pasta_pacote / arquivo)
        contagens[nome] = resultado
        ocorrencias.extend(ocorrencias_etapa)
        conn.execute(f"RELEASE etapa_{nome}")
        if progress_callback is not None:
            try:
                progress_callback(nome, indice, len(etapas))
            except Exception:
                _log.warning("progress_callback falhou na etapa %s (ignorado)", nome, exc_info=True)

    return contagens, ocorrencias


def _compensar(manifesto_path: Path, manteve_dados: bool) -> None:
    if not manteve_dados:
        compensacao.limpar_arquivos(compensacao.ler(manifesto_path))
    manifesto_path.unlink(missing_ok=True)


def _caminho_progresso(lote_id: int) -> Path:
    return pasta_quion() / f"implantacao_{lote_id}.progresso.json"


def _escrever_progresso_arquivo(lote_id: int, etapa_nome: str, etapa_indice: int, etapa_total: int) -> None:
    # Canal "ao vivo" do progresso, lido pelo painel via polling -- não pode ser a
    # transação principal do pipeline (conn), que só libera o lock de escritor no
    # commit final. Um arquivo evita também o limite de "um escritor por vez" do
    # SQLite, que bloquearia uma segunda conexão enquanto a transação principal
    # estiver aberta. As colunas etapa_* de implantacao_lotes continuam existindo,
    # mas só como registro final/histórico (ver _persistir_relatorio/_registrar_falha).
    caminho = _caminho_progresso(lote_id)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"etapa_nome": etapa_nome, "etapa_indice": etapa_indice, "etapa_total": etapa_total}),
        encoding="utf-8",
    )
    tmp.replace(caminho)


def _remover_progresso_arquivo(lote_id: int) -> None:
    _caminho_progresso(lote_id).unlink(missing_ok=True)


def ler_progresso_arquivo(lote_id: int) -> dict | None:
    """Lê o progresso "ao vivo" da migração em andamento (ver _escrever_progresso_arquivo).
    Usado pelo painel (app/routers/implantacao.py) via polling; None quando o lote já
    terminou (arquivo removido) ou nenhuma etapa rodou ainda."""
    caminho = _caminho_progresso(lote_id)
    if not caminho.is_file():
        return None
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _caminho_marca_viva(lote_id: int) -> Path:
    return pasta_quion() / f"implantacao_{lote_id}.vivo"


def _segurar_marca_viva(lote_id: int) -> sqlite3.Connection:
    # Item 24.141: o pipeline segura esta trava do começo ao fim; o sistema operacional a solta se o processo morre.
    caminho = _caminho_marca_viva(lote_id)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    marca = sqlite3.connect(str(caminho), check_same_thread=False)
    marca.execute("PRAGMA journal_mode = MEMORY")
    marca.execute("BEGIN EXCLUSIVE")
    return marca


def _soltar_marca_viva(lote_id: int, marca: sqlite3.Connection) -> None:
    marca.close()
    _caminho_marca_viva(lote_id).unlink(missing_ok=True)


def _esta_vivo(lote_id: int) -> bool:
    caminho = _caminho_marca_viva(lote_id)
    if not caminho.is_file():
        return False
    sonda = sqlite3.connect(str(caminho), timeout=0)
    try:
        sonda.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        return True
    finally:
        sonda.close()
    return False


def _caminho_copia_validacao(lote_id: int) -> Path:
    return pasta_quion() / f"implantacao_{lote_id}.validacao.db"


def _remover_copia_validacao(lote_id: int) -> None:
    copia = _caminho_copia_validacao(lote_id)
    for caminho in (copia, Path(f"{copia}-wal"), Path(f"{copia}-shm"), Path(f"{copia}-journal")):
        caminho.unlink(missing_ok=True)


def _abrir_copia_para_validacao(conn: sqlite3.Connection, lote_id: int) -> sqlite3.Connection:
    # Item 24.142 (a): o dry-run grava e desfaz nesta cópia; o banco real não fica com a reserva de gravação.
    origem = caminho_banco()
    tamanho = sum(p.stat().st_size for p in (origem, Path(f"{origem}-wal")) if p.is_file())
    destino = _caminho_copia_validacao(lote_id)
    destino.parent.mkdir(parents=True, exist_ok=True)
    livre = shutil.disk_usage(destino.parent).free
    if livre < tamanho * 2:
        raise ErroCopiaValidacao(
            "Espaço em disco insuficiente para a cópia de validação do banco "
            f"({tamanho} bytes; livre {livre} bytes, mínimo exigido {tamanho * 2} bytes)."
        )
    _remover_copia_validacao(lote_id)
    copia = sqlite3.connect(str(destino), check_same_thread=False)
    try:
        conn.backup(copia)
        copia.execute("PRAGMA journal_mode = MEMORY")
        copia.execute("PRAGMA synchronous = OFF")
        copia.execute("PRAGMA foreign_keys = ON")
        copia.row_factory = sqlite3.Row
        copia.create_function("normalize", 1, _normalize_str)
    except Exception:
        copia.close()
        _remover_copia_validacao(lote_id)
        raise
    return copia


def _limpar_arquivos_de_lotes_terminados(conn: sqlite3.Connection) -> None:
    pasta = pasta_quion()
    if not pasta.is_dir():
        return
    for arquivo in pasta.glob("implantacao_*"):
        m = _RE_ARQUIVO_DO_LOTE.match(arquivo.name)
        if not m:
            continue
        lote_id = int(m.group(1))
        lote = repo_impl.buscar_lote_por_id(lote_id, conn)
        if lote and lote["status"] == "em_andamento":
            continue
        # Item 24.150: entre gravar o status final e soltar a trava, o pipeline ainda segura o .vivo.
        if arquivo.suffix == ".vivo" and _esta_vivo(lote_id):
            continue
        arquivo.unlink(missing_ok=True)


def _interrompido(lote: dict | None) -> bool:
    return lote is not None and lote["status"] == "em_andamento" and not _esta_vivo(lote["id"])


def _fechar_lotes_interrompidos(conn: sqlite3.Connection) -> None:
    for lote_id in repo_impl.listar_ids_lotes_em_andamento(conn):
        if _interrompido(repo_impl.buscar_lote_por_id(lote_id, conn)):
            _fechar_lote_interrompido(lote_id, conn)


def _fechar_lote_interrompido(lote_id: int, conn: sqlite3.Connection) -> None:
    # Item 1.30: um pipeline vivo segura a transação; o lote só é órfão se seguir igual com o lock na mão.
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        _log.info("Lote %s em andamento em outro processo; mantido.", lote_id)
        return
    manifesto = compensacao.caminho_manifesto(lote_id, pasta_quion())
    try:
        if not _interrompido(repo_impl.buscar_lote_por_id(lote_id, conn)):
            conn.rollback()
            return
        pendentes = compensacao.ler(manifesto)
        repo_impl.finalizar_lote(lote_id, "falhou", json.dumps({"erro": _MSG_LOTE_INTERROMPIDO}), conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    _log.warning("Lote %s em andamento sem execução viva: o processo parou no meio; marcado como falhou.", lote_id)
    compensacao.limpar_arquivos(pendentes)
    manifesto.unlink(missing_ok=True)
    _remover_progresso_arquivo(lote_id)
    _remover_copia_validacao(lote_id)
    _caminho_marca_viva(lote_id).unlink(missing_ok=True)


def fechar_lotes_interrompidos() -> None:
    conn = get_connection()
    try:
        _fechar_lotes_interrompidos(conn)
        _limpar_arquivos_de_lotes_terminados(conn)
    finally:
        conn.close()


def _persistir_relatorio(
    lote_id: int,
    modo: str,
    contagens: dict,
    ocorrencias: list[common.Ocorrencia],
    duracao_s: float,
    conn: sqlite3.Connection,
    etapa_final: dict | None = None,
) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    for oc in ocorrencias:
        repo_impl.registrar_ocorrencia(
            lote_id, oc.entidade, oc.severidade, oc.mensagem, conn, linha=oc.linha, campo=oc.campo, tipo=oc.tipo
        )
    resumo = {
        "contagens": contagens,
        "erros": sum(1 for oc in ocorrencias if oc.severidade == "erro"),
        "avisos": sum(1 for oc in ocorrencias if oc.severidade == "aviso"),
        "duracao_s": round(duracao_s, 2),
    }
    if etapa_final is not None and etapa_final["nome"] is not None:
        repo_impl.atualizar_progresso(lote_id, etapa_final["nome"], etapa_final["indice"], etapa_final["total"], conn)
    repo_impl.finalizar_lote(lote_id, "concluido", json.dumps(resumo), conn)
    if modo == "executar" and resumo["erros"] == 0:
        # Entrada agregada na trilha de auditoria geral (visível em
        # /identity/usuarios/auditoria) — o detalhe linha a linha já fica em
        # implantacao_ocorrencias; aqui registramos só o resumo do lote que de
        # fato gravou dados.
        auditoria.registrar(
            conn,
            None,
            "CREATE",
            "implantacao_lotes",
            lote_id,
            depois=resumo,
            origem="importacao",
        )
    conn.commit()
    _remover_progresso_arquivo(lote_id)
    return resumo


def _escrever_log_arquivo(
    lote_id: int,
    modo: str,
    resumo: dict,
    ocorrencias: list[common.Ocorrencia],
) -> Path:
    pasta_logs = pasta_quion() / "logs"
    pasta_logs.mkdir(parents=True, exist_ok=True)
    caminho = pasta_logs / f"implantacao_{lote_id}.log"

    linhas = [
        f"Implantação — lote {lote_id} (modo={modo})",
        f"Duração: {resumo.get('duracao_s', 0):.2f}s",
        f"Erros: {resumo.get('erros', 0)} | Avisos: {resumo.get('avisos', 0)}",
        "",
        "Contagens por entidade:",
    ]
    for entidade, dados in resumo.get("contagens", {}).items():
        linhas.append(f"  {entidade}: {dados}")

    if ocorrencias:
        linhas.append("")
        linhas.append("Ocorrências:")
        for oc in ocorrencias:
            ref = f" linha {oc.linha}" if oc.linha else ""
            campo = f" campo={oc.campo}" if oc.campo else ""
            linhas.append(f"  [{oc.severidade}] {oc.entidade}{ref}{campo}: {oc.mensagem}")

    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return caminho


def _recusa_do_executar(pacote_hash: str, origem: str | None, conn: sqlite3.Connection) -> str | None:
    ja_executado = repo_impl.buscar_ultimo_lote_por_hash(pacote_hash, "executar", conn)
    if ja_executado and ja_executado["status"] == "concluido":
        return (
            f"Este pacote (hash={pacote_hash}) já foi implantado com sucesso no lote {ja_executado['id']} — "
            "reexecução bloqueada para evitar duplicar dados. Gere um novo pacote "
            "se pretende implantar dados adicionais."
        )
    ultimo = repo_impl.buscar_ultimo_lote_por_hash(pacote_hash, "dry_run", conn)
    if not ultimo or ultimo["status"] != "concluido":
        return (
            f"Nenhum dry-run concluído encontrado para este pacote (hash={pacote_hash}). Rode com --dry-run primeiro."
        )
    if _normalize_str(ultimo["origem"]) != _normalize_str(origem):
        return "A última validação deste pacote foi feita com outra origem dos dados — valide de novo com esta origem."
    erros_dry_run = repo_impl.contar_ocorrencias_por_severidade(ultimo["id"], "erro", conn)
    if erros_dry_run > 0:
        return (
            f"O último dry-run deste pacote encontrou {erros_dry_run} erro(s) — corrija o pacote e "
            "rode --dry-run novamente antes de --executar."
        )
    return None


def executar_pipeline(
    pasta_pacote: Path,
    executar: bool,
    progress_callback: Callable[[str, int, int], None] | None = None,
    ao_criar_lote: Callable[[int], None] | None = None,
    origem: str | None = None,
) -> int:
    modo = "executar" if executar else "dry_run"
    inicio = time.monotonic()
    conn = get_connection()
    try:
        _fechar_lotes_interrompidos(conn)
        _limpar_arquivos_de_lotes_terminados(conn)

        try:
            pacote.validar_estrutura(pasta_pacote)
            pacote_hash = pacote.calcular_hash(pasta_pacote)
        except ErroArquivoPacote as exc:
            _log.error("Pacote inválido: %s", exc)
            return 1

        if executar:
            recusa = _recusa_do_executar(pacote_hash, origem, conn)
            if recusa:
                _log.error(recusa)
                return 1
            # Item 24.6: recusado por outra execução em andamento, o executar não deixa cópia do banco para trás.
            if repo_impl.existe_lote_executar_em_andamento(conn):
                _log.error(_MSG_EXECUTAR_EM_ANDAMENTO)
                return 1

            backup_path = _fazer_backup_fisico(conn)
            _log.info("Backup físico do banco criado em: %s", backup_path)

        conn.execute("BEGIN IMMEDIATE")
        if executar and repo_impl.existe_lote_executar_em_andamento(conn):
            conn.rollback()
            _log.error(_MSG_EXECUTAR_EM_ANDAMENTO)
            return 1
        # Item 1.16: outra execução do mesmo pacote pode ter terminado depois da conferência de cima.
        recusa = _recusa_do_executar(pacote_hash, origem, conn) if executar else None
        if recusa:
            conn.rollback()
            _log.error(recusa)
            return 1
        # Item 24.45: sem origem, o lote não usa nem grava a chave permanente (importação avulsa pela linha de comando).
        origem_id = repo_impl.buscar_ou_criar_origem(origem, conn) if origem else None
        lote_id = repo_impl.criar_lote(modo, pacote_hash, conn, origem_id=origem_id)
        marca = _segurar_marca_viva(lote_id)
        try:
            conn.commit()
            return _processar_lote(pasta_pacote, executar, lote_id, inicio, conn, progress_callback, ao_criar_lote)
        except Exception as exc:
            _falhar_lote_que_escapou(lote_id, exc, conn, time.monotonic() - inicio)
            raise
        finally:
            _soltar_marca_viva(lote_id, marca)
    finally:
        conn.close()


def _falhar_lote_que_escapou(lote_id: int, exc: Exception, conn: sqlite3.Connection, duracao_s: float) -> None:
    # Item 24.141: o erro que sobe depois do lote criado não pode deixá-lo em andamento com o processo vivo.
    try:
        conn.rollback()
        lote = repo_impl.buscar_lote_por_id(lote_id, conn)
        if lote is not None and lote["status"] == "em_andamento":
            # Item 19.161: o resumo do lote aparece na tela da importação; o texto do erro fica de fora.
            mensagem = f"Falha inesperada ({type(exc).__name__})"
            _registrar_falha(lote_id, mensagem, conn, duracao_s, tipo=_tipo_falha_inesperada())
    except Exception:
        with contextlib.suppress(sqlite3.Error):
            conn.rollback()
        _log.error(
            "Não foi possível marcar o lote %s como falhou; a próxima importação ou a subida do serviço o fecha.",
            lote_id,
            exc_info=True,
        )


def _processar_lote(
    pasta_pacote: Path,
    executar: bool,
    lote_id: int,
    inicio: float,
    conn: sqlite3.Connection,
    progress_callback: Callable[[str, int, int], None] | None,
    ao_criar_lote: Callable[[int], None] | None,
) -> int:
    modo = "executar" if executar else "dry_run"
    if ao_criar_lote is not None:
        try:
            ao_criar_lote(lote_id)
        except Exception:
            _log.warning("ao_criar_lote falhou para o lote %s (ignorado)", lote_id, exc_info=True)

    # D7: notifica o suporte QiON por e-mail apenas em modo --executar (dry-run nunca
    # notifica). notificacao.* já é não-fatal internamente (nunca propaga).
    if executar:
        notificacao.notificar_inicio(lote_id, conn)

    manifesto_path = compensacao.caminho_manifesto(lote_id, pasta_quion())
    estado_progresso: dict = {"nome": None, "indice": 0, "total": None}

    def _progresso_combinado(nome: str, indice: int, total: int) -> None:
        estado_progresso["nome"] = nome
        estado_progresso["indice"] = indice
        estado_progresso["total"] = total
        _escrever_progresso_arquivo(lote_id, nome, indice, total)
        if progress_callback is not None:
            progress_callback(nome, indice, total)

    copia = None
    try:
        if executar:
            conn_etapas = conn
        else:
            copia = _abrir_copia_para_validacao(conn, lote_id)
            conn_etapas = copia
        conn_etapas.execute("BEGIN IMMEDIATE")
        contagens, ocorrencias = _executar_etapas(
            pasta_pacote, lote_id, manifesto_path, conn_etapas, executar, _progresso_combinado
        )
        tem_erro = any(oc.severidade == "erro" for oc in ocorrencias)
        # Mesmo em modo --executar (gate já exigiu dry-run limpo do mesmo hash),
        # nunca commitar se esta execução encontrou erro — defesa em profundidade
        # contra o pacote ter mudado entre o dry-run e o --executar.
        manteve_dados = executar and not tem_erro
        # Item 1.30: o manifesto sai antes de soltar a transação, para outro pipeline não o tomar por órfão.
        pendentes = compensacao.ler(manifesto_path)
        manifesto_path.unlink(missing_ok=True)
        if manteve_dados:
            try:
                conn.commit()
            except Exception:
                compensacao.limpar_arquivos(pendentes)
                raise
        else:
            conn_etapas.rollback()
            compensacao.limpar_arquivos(pendentes)
    except ErroCopiaValidacao as exc:
        _log.error("Validação sem a cópia do banco (lote %s): %s", lote_id, exc)
        _registrar_falha(lote_id, str(exc), conn, time.monotonic() - inicio, estado_progresso)
        return 1
    except (ErroArquivoPacote, ErroPipeline) as exc:
        conn.rollback()
        _compensar(manifesto_path, manteve_dados=False)
        _log.error("Pacote inválido (lote %s): %s", lote_id, exc)
        _registrar_falha(lote_id, str(exc), conn, time.monotonic() - inicio, estado_progresso)
        if executar:
            notificacao.notificar_falha(lote_id, _TIPO_PACOTE_INVALIDO, conn)
        return 1
    except Exception as exc:
        conn.rollback()
        _compensar(manifesto_path, manteve_dados=False)
        _log.error("Falha inesperada no pipeline (lote %s): %s", lote_id, type(exc).__name__, exc_info=True)
        # Item 19.161: a ocorrência e o resumo aparecem na tela da importação; o detalhe fica no traceback acima.
        _registrar_falha(
            lote_id,
            f"Falha inesperada ({type(exc).__name__})",
            conn,
            time.monotonic() - inicio,
            estado_progresso,
            tipo=_tipo_falha_inesperada(),
        )
        if executar:
            notificacao.notificar_falha(lote_id, _tipo_falha_inesperada(), conn)
        return 1
    finally:
        if copia is not None:
            copia.close()
            _remover_copia_validacao(lote_id)

    duracao_s = time.monotonic() - inicio
    resumo = _persistir_relatorio(lote_id, modo, contagens, ocorrencias, duracao_s, conn, estado_progresso)
    if executar and resumo["erros"] == 0:
        _reanalisar_banco(conn)
    caminho_log = _escrever_log_arquivo(lote_id, modo, resumo, ocorrencias)
    if executar:
        notificacao.notificar_sucesso(lote_id, resumo, conn)

    if resumo["erros"] > 0:
        _log.warning(
            "Pipeline (modo=%s) concluído com %d erro(s), %d aviso(s) — nada foi gravado. Relatório: %s. Contagens: %s",
            modo,
            resumo["erros"],
            resumo["avisos"],
            caminho_log,
            contagens,
        )
        return 1

    _log.info(
        "Pipeline concluído (modo=%s): %d erro(s), %d aviso(s). Relatório: %s. Contagens: %s",
        modo,
        resumo["erros"],
        resumo["avisos"],
        caminho_log,
        contagens,
    )
    return 0


async def executar_pipeline_async(
    pasta_pacote: Path,
    executar: bool,
    progress_callback: Callable[[str, int, int], None] | None = None,
    ao_criar_lote: Callable[[int], None] | None = None,
    origem: str | None = None,
) -> int:
    # Offload fora do event loop (mesmo padrão de app/services/documentos_icp.py) — preserva
    # integralmente o comportamento síncrono de executar_pipeline().
    return await anyio.to_thread.run_sync(
        executar_pipeline, pasta_pacote, executar, progress_callback, ao_criar_lote, origem
    )


def _registrar_falha(
    lote_id: int,
    mensagem: str,
    conn: sqlite3.Connection,
    duracao_s: float,
    etapa_final: dict | None = None,
    tipo: str | None = None,
) -> None:
    tipo = tipo or mensagem
    conn.execute("BEGIN IMMEDIATE")
    repo_impl.registrar_ocorrencia(lote_id, "pipeline", "erro", mensagem, conn, tipo=tipo)
    if etapa_final is not None and etapa_final["nome"] is not None:
        repo_impl.atualizar_progresso(lote_id, etapa_final["nome"], etapa_final["indice"], etapa_final["total"], conn)
    resumo = {"erro": mensagem, "duracao_s": round(duracao_s, 2)}
    repo_impl.finalizar_lote(lote_id, "falhou", json.dumps(resumo), conn)
    conn.commit()
    _remover_progresso_arquivo(lote_id)
    _escrever_log_arquivo(
        lote_id,
        "falhou",
        {"duracao_s": duracao_s, "erros": 1, "avisos": 0, "contagens": {}},
        [common.erro("pipeline", None, None, mensagem, tipo=tipo)],
    )
