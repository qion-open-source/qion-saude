import json
import logging
import sqlite3

from app.repositories import identity as repo_identity
from app.repositories import pagamentos as repo_pag
from app.services import financeiro as svc_financeiro
from app.services import pagamentos_cadastro
from app.services.financeiro import _FORMAS_VALIDAS
from app.services.pagamentos import crypto, obter_gateway_da_credencial
from app.services.pagamentos.exceptions import CredencialAusenteError, GatewayIndisponivelError

_log = logging.getLogger(__name__)

# A única mutação de negócio deste fluxo é a baixa, que grava log_auditoria com
# origem='webhook'. gateway_status_bruto é campo de depuração (spec §4) — não precisa
# de trilha. Única leitura de negócio: financeiro.tem_cobranca_em_aberto (item 25.3).

_AVISO_CONFERIR = "CONFERIR: pagamento confirmado no gateway num lançamento que já não está pendente"
_AVISO_ESTORNO = "CONFERIR: estorno ou contestação no Asaas"
# D13: estorno e contestação só ficam registrados; a lista de status do Asaas não foi conferida, daí o começo do nome.
_COMECO_DE_ESTORNO = ("REFUND", "CHARGEBACK", "AWAITING_CHARGEBACK")
# Endereço que não existe, token errado e chave ilegível respondem igual: quem chama não descobre os endereços.
_RECUSA_DO_TOKEN = {"ok": False, "erro": "token_invalido", "status": 401}


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ""


async def handle_webhook_asaas(webhook_id_publico: str, body: bytes, token: str, conn: sqlite3.Connection) -> dict:
    credencial = repo_pag.buscar_credencial_por_webhook_id_publico(webhook_id_publico, conn)
    if not credencial:
        return _RECUSA_DO_TOKEN
    # A conta é a do endereço chamado, ativa ou não: cobrança emitida por ela ainda pode ser paga.
    try:
        gateway = obter_gateway_da_credencial(pagamentos_cadastro.credencial_decifrada(credencial))
    except CredencialAusenteError:
        _log.warning("Credencial %s com chave ou token ilegível: aviso do Asaas recusado.", credencial["id"])
        return _RECUSA_DO_TOKEN
    if not gateway.verificar_assinatura(body, token):
        return _RECUSA_DO_TOKEN

    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        payload = None
    if not isinstance(payload, dict):
        payload = {}
    evento_id = _texto(payload.get("id"))
    # Sem o id do evento não há como recusar a repetição (o índice da 095 ignora id vazio): não grava nem processa.
    if not evento_id:
        return {"ok": False, "erro": "evento_sem_id", "status": 400}
    pagamento = payload.get("payment")
    cobranca_id = _texto(pagamento.get("id")) if isinstance(pagamento, dict) else ""

    try:
        payload_cifrado = crypto.cifrar(body).decode()
    except Exception as exc:
        _log.warning("falha ao cifrar payload de webhook de pagamento: %s", type(exc).__name__)
        payload_cifrado = "(não gravado: falha ao cifrar)"

    registro = _registrar_evento_asaas(credencial["id"], evento_id, cobranca_id or "?", payload_cifrado, conn)
    if registro is None:
        # O Asaas entrega "pelo menos uma vez": só o evento que ficou sem tratamento (falha no meio) é tratado agora.
        pendente = repo_pag.buscar_evento_pendente_da_credencial(credencial["id"], evento_id, conn)
        if not pendente:
            return {"ok": True}
        registro = pendente["id"]
    if not cobranca_id:
        _marcar_evento(registro, "evento sem cobrança", conn)
        return {"ok": True}

    transacao = repo_pag.buscar_transacao_por_cobranca_da_credencial(credencial["id"], cobranca_id, conn)
    anterior = None if transacao else repo_pag.buscar_cobranca_anterior("asaas", cobranca_id, conn)
    if not transacao and not anterior:
        _marcar_evento(registro, "sem transacao correspondente", conn)
        return {"ok": True}

    try:
        status = await gateway.consultar_status(cobranca_id)
    except GatewayIndisponivelError as exc:
        # D17: responde 200 para o Asaas não pausar a fila; o lançamento se acerta em "Limpar cobrança".
        _marcar_evento(registro, f"consulta de status falhou: {exc}", conn)
        return {"ok": True}

    usuario_sistema = repo_identity.obter_usuario_sistema(conn) if status["status"] == "PAID" else None
    if transacao:
        erro_proc = _processar_cobranca_atual(transacao["id"], cobranca_id, status, usuario_sistema, conn, "asaas")
    else:
        erro_proc = _processar_cobranca_anterior(anterior["id"], status, usuario_sistema, conn)
    if not erro_proc and (status["gateway_status_bruto"] or "").startswith(_COMECO_DE_ESTORNO):
        _log.warning("Cobrança %s do Asaas voltou como %s: conferir.", cobranca_id, status["gateway_status_bruto"])
        erro_proc = f"{_AVISO_ESTORNO} ({status['gateway_status_bruto']})"
    _marcar_evento(registro, erro_proc, conn)
    return {"ok": True}


def _registrar_evento_asaas(
    credencial_id: int, evento_id: str, cobranca_id: str, payload_cifrado: str, conn: sqlite3.Connection
) -> int | None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        registro = repo_pag.registrar_webhook_evento_credencial(
            credencial_id, evento_id, cobranca_id, payload_cifrado, conn
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return registro


def _marcar_evento(evento_id: int, erro: str | None, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        repo_pag.marcar_webhook_processado(evento_id, conn, erro=erro)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _forma(status: dict) -> str:
    # Item 1.108 (S3): forma fora da lista não vira PIX no relatório por forma.
    return status["forma_pagamento"] if status["forma_pagamento"] in _FORMAS_VALIDAS else "outros"


def _avisar(transacao_id: int, checkout_id: str) -> str:
    _log.warning(
        "Pagamento confirmado na cobrança %s do lançamento %s, que já não está pendente: conferir.",
        checkout_id,
        transacao_id,
    )
    return f"{_AVISO_CONFERIR} (lançamento {transacao_id}, cobrança {checkout_id})"


def _processar_cobranca_atual(
    transacao_id: int,
    checkout_id: str,
    status: dict,
    usuario_sistema: int | None,
    conn: sqlite3.Connection,
    gateway_nome: str,
) -> str | None:
    erro = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        atual = repo_pag.buscar_gateway_transacao(transacao_id, conn)
        trocada = not atual or atual["gateway_cobranca_id"] != checkout_id
        if not trocada:
            if status["status"] == "PAID":
                erro = _baixa_na_cobranca_atual(atual, checkout_id, status, usuario_sistema, conn)
            # FAILED / EXPIRED / PENDING / desconhecido: nenhuma ação de status de negócio.
            repo_pag.atualizar_gateway_status_bruto(transacao_id, status["gateway_status_bruto"], conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if not trocada:
        return erro
    # Item 1.32: o lançamento limpou a cobrança depois da busca de cima; agora ela é uma cobrança anterior.
    anterior = repo_pag.buscar_cobranca_anterior(gateway_nome, checkout_id, conn)
    if not anterior:
        return "sem transacao correspondente"
    return _processar_cobranca_anterior(anterior["id"], status, usuario_sistema, conn)


def _baixa_na_cobranca_atual(
    atual: sqlite3.Row, checkout_id: str, status: dict, usuario_sistema: int, conn: sqlite3.Connection
) -> str | None:
    if atual["status"] == "pendente":
        svc_financeiro.dar_baixa_na_transacao(
            atual["id"], None, _forma(status), conn, usuario_id=usuario_sistema, origem="webhook"
        )
        return None
    if atual["status"] == "pago" and not repo_pag.existe_baixa_por_cobranca_anterior(atual["id"], conn):
        # Idempotente por construção: o reenvio do mesmo pagamento acha o lançamento já pago (guarda FIN-01).
        return "baixa ignorada (idempotente): lançamento já pago"
    return _avisar(atual["id"], checkout_id)


def _processar_cobranca_anterior(
    cobranca_id: int, status: dict, usuario_sistema: int | None, conn: sqlite3.Connection
) -> str | None:
    erro = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        anterior = repo_pag.buscar_cobranca_anterior_por_id(cobranca_id, conn)
        if status["status"] != "PAID":
            repo_pag.registrar_status_cobranca_anterior(cobranca_id, status["gateway_status_bruto"], conn)
        elif anterior["resultado"]:
            erro = "baixa ignorada (idempotente): cobrança anterior já processada"
        else:
            lancamento = repo_pag.buscar_gateway_transacao(anterior["transacao_id"], conn)
            resultado = "baixa_aplicada"
            if lancamento and lancamento["status"] == "pendente":
                svc_financeiro.dar_baixa_na_transacao(
                    anterior["transacao_id"], None, _forma(status), conn, usuario_id=usuario_sistema, origem="webhook"
                )
            else:
                resultado = "conferir"
                erro = _avisar(anterior["transacao_id"], anterior["gateway_cobranca_id"])
            repo_pag.registrar_pagamento_cobranca_anterior(cobranca_id, status["gateway_status_bruto"], resultado, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return erro


def expurgar_eventos_tratados(conn: sqlite3.Connection) -> int:
    conn.execute("BEGIN IMMEDIATE")
    try:
        removidos = repo_pag.apagar_eventos_webhook_tratados_antigos(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return removidos
