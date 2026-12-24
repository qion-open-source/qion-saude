import asyncio
import json
import logging
import sqlite3
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime

from app.database import get_connection
from app.repositories import documentos_arquivos as repo_arq
from app.services import whatsapp_config as svc_wapp_config
from app.services.implantacao import gate
from app.sync.paths_frozen import pasta_quion
from app.utils import agora
from app.whatsapp import api_client, audit_log, optin_manager, retry_policy
from app.whatsapp.exceptions import WappError, WappTokenExpired
from app.whatsapp.phone_validator import normalizar_numero_whatsapp

_log = logging.getLogger(__name__)

_LOTE = 10
_INTERVALO_S = 30
# Itens 19.119 e 19.120: a espera pelo banco para o laço do servidor e a espera entre as tentativas não. Com 10
# tentativas de até 0,1 s e 2 s entre elas, a gravação tolera cerca de 19 s e o servidor para no máximo 1 s.
_TENTATIVAS_GRAVACAO = 10
_ESPERA_BANCO_MS = 100
_ESPERA_GRAVACAO_S = 2
_token_bloqueado = False
_FINALIDADES_DO_ATENDIMENTO = ("confirmacao_agendamento", "lembrete_consulta")
_SELECT_MENSAGEM = """
    SELECT mf.id, mf.pessoa_id, mf.corpo, mf.tipo,
           mf.template_nome, mf.template_params,
           mf.numero_destino, mf.tentativas, mf.max_tentativas,
           mf.doc_arquivo_id, mf.bsuid_destino, mf.pede_numero, mf.finalidade, p.telefone
    FROM mensagem_fila mf
    LEFT JOIN pessoas p ON p.id = mf.pessoa_id
"""


def recuperar_travadas(conn: sqlite3.Connection) -> int:
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Recupera mensagens travadas em 'processando' por restart anterior
        n = conn.execute("UPDATE mensagem_fila SET status = 'pendente' WHERE status = 'processando'").rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return n


def _recuperar_travadas_na_subida() -> None:
    conn = get_connection()
    try:
        # Item 19.144: roda no laço do servidor a cada 30 s até dar certo; espera curta, como as gravações do envio.
        conn.execute(f"PRAGMA busy_timeout = {_ESPERA_BANCO_MS}")
        recuperar_travadas(conn)
    finally:
        conn.close()


async def iniciar_dispatcher() -> None:
    print("[dispatcher] iniciando")
    recuperadas = False
    while True:
        try:
            if not recuperadas:
                # Item 19.141: com o banco ocupado na subida, a volta das travadas é tentada de novo no ciclo seguinte.
                _recuperar_travadas_na_subida()
                recuperadas = True
            await gate.aguardar_gate_livre(_INTERVALO_S)
            await _ciclo()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.error("[dispatcher] erro inesperado: %s", type(exc).__name__)
        await asyncio.sleep(_INTERVALO_S)


async def _ciclo() -> None:
    global _token_bloqueado
    if _token_bloqueado:
        return

    conn = get_connection()
    try:
        config = svc_wapp_config.obter_ativa(conn)
        if config is None:
            return
        # agendado_para vem com "T" ou espaço; datetime() normaliza os dois antes de comparar com a hora local.
        rows = conn.execute(
            f"""
            {_SELECT_MENSAGEM}
            WHERE mf.status = 'pendente'
              AND datetime(mf.agendado_para) <= datetime(?)
            ORDER BY mf.criado_em ASC
            LIMIT ?
            """,
            (agora().strftime("%Y-%m-%d %H:%M:%S"), _LOTE),
        ).fetchall()
    finally:
        conn.close()

    for row in rows:
        if _token_bloqueado:
            break
        await _processar(row, config)

    # Pausa uma única vez por ciclo (não por mensagem) quando o token expirou —
    # _processar() apenas sinaliza a flag, quem pausa e reseta é o próprio _ciclo().
    if _token_bloqueado:
        print("[dispatcher] token expirado — pausado por 5 min", file=sys.stderr)
        await asyncio.sleep(300)
        _token_bloqueado = False


async def _processar(row, config: dict) -> None:
    global _token_bloqueado
    msg_id = row["id"]

    arq_row = None

    # Fase 1: validações e escrita inicial — conexão fechada antes do I/O de rede
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        tomada = conn.execute(
            "UPDATE mensagem_fila SET status = 'processando' WHERE id = ? AND status = 'pendente'", (msg_id,)
        ).rowcount
        # Item 25.2: relida junto com a tomada; o telefone pode ter mudado depois da leitura do ciclo.
        row = conn.execute(f"{_SELECT_MENSAGEM} WHERE mf.id = ?", (msg_id,)).fetchone()
        conn.commit()
        if not tomada:
            # Item 4.20: cancelada (na tela ou na sincronização dos modelos) depois da leitura do ciclo; não sai.
            return

        pessoa_id = row["pessoa_id"]
        numero_raw = row["numero_destino"] or row["telefone"] or ""
        # Item 3.28: sem número, a mensagem vai pelo BSUID de quem escreveu (só a resposta na janela de 24 h).
        bsuid = row["bsuid_destino"] if not numero_raw else None
        try:
            numero = normalizar_numero_whatsapp(numero_raw) if not bsuid else ""
        except ValueError as exc:
            texto = str(exc)
            erro = await _gravar_com_novas_tentativas(conn, lambda: _gravar_situacao(conn, msg_id, "falhou", texto))
            if erro is not None:
                _avisar_mensagem_presa(msg_id, "número inválido", erro)
            return

        try:
            motivo = _motivo_do_atendimento(row, conn)
            if motivo:
                erro = await _gravar_com_novas_tentativas(
                    conn, lambda: _cancelar_do_atendimento(conn, msg_id, pessoa_id, motivo)
                )
                if erro is not None:
                    _avisar_mensagem_presa(msg_id, "atendimento que não vale mais", erro)
                return

            if pessoa_id is not None:
                tem_optin = await optin_manager.verificar_optin(pessoa_id, numero, conn)
                if not tem_optin:
                    erro = await _gravar_com_novas_tentativas(
                        conn, lambda: _cancelar_sem_optin(conn, msg_id, pessoa_id, numero)
                    )
                    if erro is not None:
                        _avisar_mensagem_presa(msg_id, "sem opt-in", erro)
                    return

            if row["doc_arquivo_id"]:
                arq_row = repo_arq.buscar_por_id(row["doc_arquivo_id"], conn)
        except Exception as exc:
            # Falha inesperada na validação pré-envio (não na Fase 2/rede) não pode
            # deixar a mensagem presa em 'processando' até o próximo restart.
            # Item 19.156: só o tipo do erro, no log e na situação (que aparece na tela da fila); warning,
            # porque o único error deste caminho é o aviso de mensagem presa.
            _log.warning("[dispatcher] falha na validação pré-envio da mensagem %s: %s", msg_id, type(exc).__name__)
            texto = f"Falha antes do envio ({type(exc).__name__}); nova tentativa no próximo ciclo"
            erro = await _gravar_com_novas_tentativas(conn, lambda: _gravar_situacao(conn, msg_id, "pendente", texto))
            if erro is not None:
                _avisar_mensagem_presa(msg_id, "falha antes do envio", erro)
            return
    finally:
        conn.close()

    # Fase 2: I/O de rede — sem conexão aberta ao banco
    api_exc = None
    wamid = None
    try:
        if row["tipo"] == "template" and row["template_nome"]:
            params = json.loads(row["template_params"] or "{}")
            if arq_row is not None:
                media_id = await api_client.fazer_upload_midia(
                    str(pasta_quion() / arq_row["caminho"]), "application/pdf", config
                )
                for comp in params.get("componentes", []):
                    if comp.get("type") == "header":
                        for param_item in comp.get("parameters", []):
                            if param_item.get("type") == "document":
                                param_item["document"]["id"] = media_id
                        break
            wamid = await api_client.enviar_template(numero, row["template_nome"], params, config, bsuid=bsuid)
        elif row["pede_numero"]:
            wamid = await api_client.enviar_pedido_numero(numero, row["corpo"], config, bsuid=bsuid)
        else:
            wamid = await api_client.enviar_mensagem_texto(numero, row["corpo"], config, bsuid=bsuid)
    except (WappTokenExpired, WappError) as exc:
        api_exc = exc
    except Exception as exc:
        # Item 19.161: este texto vai à tela da fila e à auditoria; da exceção qualquer, só o tipo.
        api_exc = WappError(f"Falha no envio ({type(exc).__name__})")

    # Fase 3: escreve resultado — nova conexão aberta somente aqui
    conn = get_connection()
    try:
        if api_exc is None:
            # Grava status='enviado'/wamid em transação própria, comitada
            # imediatamente — reduz a janela de duplicidade de envio (W-03) de
            # "UPDATE + registro de auditoria" para uma única escrita SQL: se o
            # processo cair logo em seguida, iniciar_dispatcher() já encontra a
            # linha como 'enviado' (não reenvia), mesmo que o registro de
            # auditoria da linha abaixo não chegue a ser gravado.
            try:
                erro = await _gravar_com_novas_tentativas(conn, lambda: _marcar_enviado(conn, msg_id, wamid))
            except Exception as exc:
                # Item 19.146: o erro que não é trava sobe, mas antes o wamid da mensagem que já saiu vai ao log.
                _log.error(
                    "Mensagem %s saiu pela Meta (wamid %s) e a gravação falhou com um erro que não é trava (%s): "
                    "segue como 'processando' e será enviada de novo na próxima subida do serviço.",
                    msg_id,
                    wamid,
                    type(exc).__name__,
                )
                raise
            if erro is not None:
                # Item 19.117: a mensagem já saiu; com o banco ocupado em todas as tentativas, vai para o log.
                _log.error(
                    "Mensagem %s saiu pela Meta (wamid %s) e o resultado não foi gravado (%s): segue como "
                    "'processando' e será enviada de novo na próxima subida do serviço.",
                    msg_id,
                    wamid,
                    erro,
                )
                return

            try:
                erro = await _gravar_com_novas_tentativas(
                    conn,
                    lambda: audit_log.registrar(
                        "mensagem_enviada",
                        pessoa_id=pessoa_id,
                        mensagem_fila_id=msg_id,
                        wamid=wamid,
                        detalhe={"numero": numero} if numero else {"bsuid": bsuid},
                        conn=conn,
                    ),
                )
            except Exception as exc:
                # Item 19.146: a mensagem saiu e está gravada como enviada; o erro sobe depois do log com o wamid.
                _log.error(
                    "Mensagem %s enviada e gravada (wamid %s), mas o registro de auditoria falhou com um erro que "
                    "não é trava (%s).",
                    msg_id,
                    wamid,
                    type(exc).__name__,
                )
                raise
            if erro is not None:
                # Item 19.120: a mensagem saiu e está gravada como enviada; sem o registro de auditoria, o lote segue.
                _log.error(
                    "Mensagem %s enviada e gravada (wamid %s), mas o registro de auditoria não foi gravado (%s).",
                    msg_id,
                    wamid,
                    erro,
                )

        elif isinstance(api_exc, WappTokenExpired):
            _token_bloqueado = True
            erro = await _gravar_com_novas_tentativas(
                conn, lambda: _gravar_situacao(conn, msg_id, "pendente", str(api_exc))
            )
            if erro is not None:
                _avisar_mensagem_presa(msg_id, "token expirado", erro)

        else:  # WappError
            erro = await _gravar_com_novas_tentativas(conn, lambda: _gravar_falha_de_envio(conn, row, api_exc))
            if erro is not None:
                _avisar_mensagem_presa(msg_id, "erro da Meta", erro)
    finally:
        conn.close()


async def _gravar_com_novas_tentativas(
    conn: sqlite3.Connection, gravar: Callable[[], Awaitable[None]]
) -> sqlite3.OperationalError | None:
    conn.execute(f"PRAGMA busy_timeout = {_ESPERA_BANCO_MS}")
    for tentativa in range(1, _TENTATIVAS_GRAVACAO + 1):
        try:
            conn.execute("BEGIN IMMEDIATE")
            await gravar()
            conn.commit()
            return None
        except sqlite3.OperationalError as exc:
            if conn.in_transaction:
                conn.rollback()
            if not _banco_ocupado(exc):
                raise
            if tentativa == _TENTATIVAS_GRAVACAO:
                return exc
            await asyncio.sleep(_ESPERA_GRAVACAO_S)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
    return None


def _banco_ocupado(exc: sqlite3.OperationalError) -> bool:
    # Item 19.143: só a trava (SQLITE_BUSY ou SQLITE_LOCKED) pede nova tentativa; o texto do erro não decide (1.129).
    # Item 19.145: o erro criado à mão não tem sqlite_errorcode e não é trava.
    return ((getattr(exc, "sqlite_errorcode", None) or 0) & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


async def _marcar_enviado(conn: sqlite3.Connection, msg_id: int, wamid: str | None) -> None:
    conn.execute(
        """
        UPDATE mensagem_fila
        SET status = 'enviado', wamid = ?, enviado_em = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (wamid, msg_id),
    )


async def _gravar_situacao(conn: sqlite3.Connection, msg_id: int, status: str, erro: str) -> None:
    conn.execute("UPDATE mensagem_fila SET status = ?, erro_mensagem = ? WHERE id = ?", (status, erro, msg_id))


# Item 25.2: com a fila parada, a mensagem pode sair dias depois; o atendimento é conferido na hora do envio.
def _motivo_do_atendimento(row, conn: sqlite3.Connection) -> str | None:
    if row["finalidade"] not in _FINALIDADES_DO_ATENDIMENTO:
        return None
    agendamento_id = json.loads(row["template_params"] or "{}").get("agendamento_id")
    if agendamento_id is None:
        return None
    ag = conn.execute(
        "SELECT tipo, status, data_hora_inicio FROM agendamentos WHERE id = ?", (agendamento_id,)
    ).fetchone()
    if not ag or ag["tipo"] != "atendimento" or ag["status"] not in ("agendado", "confirmado"):
        return "Cancelada: o atendimento não está mais agendado."
    if datetime.fromisoformat(ag["data_hora_inicio"]).replace(tzinfo=None) <= agora():
        return "Cancelada: o atendimento já começou ou já passou."
    return None


async def _cancelar_do_atendimento(conn: sqlite3.Connection, msg_id: int, pessoa_id: int | None, motivo: str) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP, erro_mensagem = ? "
        "WHERE id = ?",
        (motivo, msg_id),
    )
    await audit_log.registrar(
        "mensagem_cancelada",
        pessoa_id=pessoa_id,
        mensagem_fila_id=msg_id,
        detalhe={"motivo": motivo},
        conn=conn,
    )


async def _cancelar_sem_optin(conn: sqlite3.Connection, msg_id: int, pessoa_id: int, numero: str) -> None:
    conn.execute(
        "UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP, erro_mensagem = ? "
        "WHERE id = ?",
        ("sem_optin", msg_id),
    )
    await audit_log.registrar(
        "mensagem_cancelada",
        pessoa_id=pessoa_id,
        mensagem_fila_id=msg_id,
        detalhe={"motivo": "sem_optin", "numero": numero},
        conn=conn,
    )


async def _gravar_falha_de_envio(conn: sqlite3.Connection, row, api_exc: WappError) -> None:
    novas_tentativas = row["tentativas"] + 1
    if novas_tentativas < row["max_tentativas"] and retry_policy.deve_tentar_novamente(novas_tentativas, api_exc):
        prox = retry_policy.proximo_agendamento(novas_tentativas, api_exc)
        conn.execute(
            """
            UPDATE mensagem_fila
            SET status = 'pendente', tentativas = ?,
                agendado_para = ?, erro_mensagem = ?
            WHERE id = ?
            """,
            (novas_tentativas, prox.strftime("%Y-%m-%d %H:%M:%S"), str(api_exc), row["id"]),
        )
    else:
        status = retry_policy.status_final(api_exc)
        # Item 19.192: o cancelamento por número fora do WhatsApp grava a hora, como os outros cancelamentos.
        conn.execute(
            """
            UPDATE mensagem_fila
            SET status = ?, tentativas = ?, erro_mensagem = ?,
                cancelado_em = CASE WHEN ? = 'cancelado' THEN CURRENT_TIMESTAMP ELSE cancelado_em END
            WHERE id = ?
            """,
            (status, novas_tentativas, str(api_exc), status, row["id"]),
        )
    await audit_log.registrar(
        "mensagem_falhou",
        pessoa_id=row["pessoa_id"],
        mensagem_fila_id=row["id"],
        detalhe={"erro": str(api_exc), "tentativas": novas_tentativas},
        conn=conn,
    )


def _avisar_mensagem_presa(msg_id: int, motivo: str, erro: sqlite3.OperationalError) -> None:
    # Item 19.141: sem a gravação, iniciar_dispatcher devolve a mensagem à fila na próxima subida do serviço.
    _log.error(
        "Mensagem %s (%s): o banco ficou ocupado em todas as tentativas (%s); segue como 'processando' até a "
        "próxima subida do serviço.",
        msg_id,
        motivo,
        type(erro).__name__,
    )
