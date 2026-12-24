import hashlib
import hmac
import json
import logging
import sqlite3
from datetime import UTC, datetime

from app.repositories import mensageria as repo_msg
from app.repositories import pessoas as repo_pessoas
from app.services import whatsapp_config as svc_wapp_config
from app.settings import settings
from app.utils import agora as _agora
from app.whatsapp import audit_log, lgpd
from app.whatsapp.phone_validator import numero_recebido_e164

_log = logging.getLogger(__name__)

_FINALIDADES_CONFIRMACAO_PRESENCA = frozenset({"lembrete_consulta", "confirmacao_agendamento"})

# Mesma lista do CHECK de tipo_mensagem (migration 009): outro tipo da Meta seria recusado no INSERT.
_TIPOS_RECEBIDOS = frozenset(
    "text image audio video document location contacts interactive button order system unknown".split()
)

# Item 19.114: vai para payload_raw quando a cifragem falha (mesmo texto do webhook de pagamentos).
_PAYLOAD_NAO_GRAVADO = "(não gravado: falha ao cifrar)"

# Itens 19.124 e 19.125: com este erro a rota responde 500 e a Meta reenvia o aviso; o que já foi tratado não se repete.
ERRO_PROCESSAMENTO = "processamento_incompleto"

# Item 19.126: fora da função para o teste das ações da auditoria (tests/whatsapp/test_audit_log_acoes.py).
ACAO_POR_STATUS = {
    "delivered": "mensagem_entregue",
    "read": "mensagem_lida",
    "failed": "mensagem_falhou_entrega",
}


def verificar_assinatura(body: bytes, signature: str, config: dict | None) -> bool:
    webhook_secret = (config or {}).get("wapp_webhook_secret")
    if not webhook_secret:
        # Sem segredo configurado: falha fechado (rejeita) em qualquer ambiente
        # real — o fallback permissivo só se aplica sob QUION_TESTING=true,
        # nunca em produção/desenvolvimento manual (W-01).
        return settings.testing
    esperado = (
        "sha256="
        + hmac.new(
            webhook_secret.encode(),
            body,
            hashlib.sha256,
        ).hexdigest()
    )
    return hmac.compare_digest(esperado, signature)


async def handle_get_webhook(mode: str, token: str, challenge: str, conn: sqlite3.Connection) -> str | None:
    config = svc_wapp_config.obter_ativa(conn)
    verify_token = (config or {}).get("wapp_verify_token") or ""
    if mode == "subscribe" and verify_token and hmac.compare_digest(token, verify_token):
        return challenge
    return None


async def handle_post_webhook(body: bytes, signature: str, conn: sqlite3.Connection) -> dict:
    config = svc_wapp_config.obter_ativa(conn)
    if not verificar_assinatura(body, signature, config):
        return {"ok": False, "erro": "assinatura_invalida"}

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"ok": False, "erro": "json_invalido"}
    if not isinstance(payload, dict):
        return {"ok": False, "erro": "payload_invalido"}

    try:
        payload_cifrado = lgpd.cifrar(body).decode()
    except Exception as exc:
        _log.warning("falha ao cifrar payload do webhook: corpo não gravado (%s)", type(exc).__name__)
        payload_cifrado = _PAYLOAD_NAO_GRAVADO

    incompleto = False
    for entry in payload.get("entry", []):
        if not isinstance(entry, dict):
            _log.warning("entry com formato inesperado ignorada: %r", entry)
            continue
        for change in entry.get("changes", []):
            if not isinstance(change, dict):
                _log.warning("change com formato inesperado ignorada: %r", change)
                continue
            value = change.get("value", {})
            if _de_outro_numero(value, config):
                _log.warning("evento do webhook para outro número ignorado (phone_number_id diferente do configurado)")
                continue
            if not await _processar_mensagens(value, payload_cifrado, conn):
                incompleto = True
            await _processar_status(value, conn)

    if incompleto:
        return {"ok": False, "erro": ERRO_PROCESSAMENTO}
    return {"ok": True}


# Item 4.10 do painel WhatsApp: com um App da Meta para vários números, cada instância só processa o seu.
def _de_outro_numero(value: dict, config: dict | None) -> bool:
    meu_numero = str((config or {}).get("wapp_phone_id") or "").strip()
    metadata = value.get("metadata") if isinstance(value, dict) else None
    destino = str(metadata.get("phone_number_id") or "").strip() if isinstance(metadata, dict) else ""
    return bool(meu_numero and destino and destino != meu_numero)


# A Meta manda o nome do perfil em contacts[].profile.name; o wa_id costuma ser o "from" da mensagem, mas nem sempre.
def _nome_do_perfil(value: dict, numero: str, bsuid: str | None) -> str | None:
    perfis = []
    for contato in value.get("contacts") or []:
        if isinstance(contato, dict) and isinstance(contato.get("profile"), dict):
            nome = " ".join(str(contato["profile"].get("name") or "").split())[:100]
            if nome:
                wa_id = numero_recebido_e164(str(contato.get("wa_id") or ""))
                perfis.append((wa_id, str(contato.get("user_id") or ""), nome))
    for wa_id, user_id, nome in perfis:
        if (numero and wa_id == numero) or (bsuid and user_id == bsuid):
            return nome
    return perfis[0][2] if len(perfis) == 1 else None


# Item 3.25: BSUID de quem usa nome de usuário no WhatsApp; contacts[].user_id é a reserva quando falta from_user_id.
def _bsuid(msg: dict, value: dict, numero: str) -> str | None:
    bsuid = str(msg.get("from_user_id") or "").strip()
    if bsuid:
        return bsuid
    ids = [
        (numero_recebido_e164(str(c.get("wa_id") or "")), str(c.get("user_id") or "").strip())
        for c in value.get("contacts") or []
        if isinstance(c, dict) and str(c.get("user_id") or "").strip()
    ]
    for wa_id, user_id in ids:
        if numero and wa_id == numero:
            return user_id
    return ids[0][1] if len(ids) == 1 else None


# Item 3.28: número que a pessoa compartilhou pelo botão de pedido (origin contact_request), não um cartão qualquer.
def _numero_compartilhado(msg: dict) -> str | None:
    for contato in msg.get("contacts") or []:
        if not isinstance(contato, dict) or contato.get("origin") != "contact_request":
            continue
        for telefone in contato.get("phones") or []:
            if isinstance(telefone, dict):
                numero = numero_recebido_e164(str(telefone.get("wa_id") or telefone.get("phone") or ""))
                if numero:
                    return numero
    return None


async def _processar_mensagens(value: dict, payload_cifrado: str, conn: sqlite3.Connection) -> bool:
    tudo_tratado = True
    for msg in value.get("messages", []):
        wamid = msg.get("id", "")
        de_numero = msg.get("from", "")
        tipo = tipo_meta = msg.get("type", "unknown")
        if tipo not in _TIPOS_RECEBIDOS:
            _log.info("mensagem %s com tipo %r fora do CHECK: gravada como unknown", wamid, tipo)
            tipo = "unknown"
        timestamp = msg.get("timestamp", "")
        conteudo = numero_compartilhado = None
        midia_id = midia_mime = midia_nome = midia_situacao = None
        sistema = msg.get("system") if tipo == "system" and isinstance(msg.get("system"), dict) else {}

        if tipo == "text":
            conteudo = (msg.get("text") or {}).get("body")
        elif tipo in ("image", "audio", "video", "document"):
            objeto = msg.get(tipo) or {}
            conteudo = objeto.get("caption")
            midia_id = str(objeto.get("id") or "").strip() or None
            if midia_id:
                midia_mime = str(objeto.get("mime_type") or "").strip() or None
                if tipo == "document":
                    midia_nome = str(objeto.get("filename") or "").strip()[:200] or None
                midia_situacao = "pendente"
        elif tipo == "button":
            botao = msg.get("button") or {}
            conteudo = botao.get("text") or botao.get("payload")
        elif tipo == "interactive":
            interativo = msg.get("interactive") or {}
            conteudo = (interativo.get("button_reply") or interativo.get("list_reply") or {}).get("title")
        elif tipo_meta == "reaction":
            conteudo = (msg.get("reaction") or {}).get("emoji")
        elif tipo == "contacts":
            numero_compartilhado = _numero_compartilhado(msg)
            if numero_compartilhado:
                conteudo = f"Número compartilhado: {numero_compartilhado}"
        elif sistema:
            conteudo = str(sistema.get("body") or "").strip()[:500] or None

        numero = numero_recebido_e164(de_numero)
        # Item 3.28: no aviso do WhatsApp o BSUID atual vem em system.user_id (sem contacts no aviso).
        bsuid = str(sistema.get("user_id") or "").strip() or _bsuid(msg, value, numero)
        perfil_nome = _nome_do_perfil(value, numero, bsuid)

        try:
            conn.execute("BEGIN IMMEDIATE")
            # Item 1.36: a pessoa do número é lida dentro da trava, junto da gravação da mensagem.
            pessoa_id = repo_pessoas.buscar_id_por_numero(numero, conn)
            inserida = conn.execute(
                """
                INSERT INTO wapp_mensagens_recebidas
                    (wamid, de_numero, pessoa_id, tipo_mensagem,
                     conteudo, payload_raw, timestamp_wapp, processado, perfil_nome, bsuid,
                     midia_id, midia_mime, midia_nome, midia_situacao, numero_compartilhado)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(wamid) DO NOTHING
                """,
                (
                    wamid,
                    numero,
                    pessoa_id,
                    tipo,
                    conteudo,
                    payload_cifrado,
                    timestamp,
                    0 if tipo == "button" else 1,
                    perfil_nome,
                    bsuid,
                    midia_id,
                    midia_mime,
                    midia_nome,
                    midia_situacao,
                    numero_compartilhado,
                ),
            ).rowcount
            if inserida and sistema.get("type") == "user_changed_user_id":
                _trocar_bsuid(sistema, wamid, conn)
            ja_tratada = conn.execute(
                "SELECT processado FROM wapp_mensagens_recebidas WHERE wamid = ?", (wamid,)
            ).fetchone()["processado"]
            # Fecha a transação implícita desta INSERT antes de qualquer
            # processamento de botão — services como atendimento.transicionar_status
            # abrem sua própria transação (BEGIN IMMEDIATE) e não podem ser chamados
            # com uma já em andamento na mesma conexão.
            conn.commit()
        except Exception as exc:
            if conn.in_transaction:
                conn.rollback()
            _log.warning("erro ao salvar mensagem %s: %s", wamid, type(exc).__name__)
            tudo_tratado = False
            continue

        if tipo != "button" or ja_tratada:
            continue
        # Tolerância por item (padrão v1.32.2): falha num botão não impede as demais mensagens do aviso.
        try:
            await _processar_botao(msg, de_numero, conn, bsuid)
        except Exception as exc:
            if conn.in_transaction:
                conn.rollback()
            _log.warning("erro ao processar botão da mensagem %s: %s", wamid, type(exc).__name__)
            tudo_tratado = False
            continue
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE wapp_mensagens_recebidas SET processado = 1 WHERE wamid = ?", (wamid,))
            conn.commit()
        except Exception as exc:
            if conn.in_transaction:
                conn.rollback()
            _log.warning("botão da mensagem %s tratado e não marcado (%s)", wamid, type(exc).__name__)
            tudo_tratado = False
    return tudo_tratado


# Item 3.28: a troca vale para as recebidas e para as pendentes da fila; o aviso repetido não troca de novo.
# Item 3.63: e para as respostas já enviadas pelo BSUID, contadas à parte na auditoria.
def _trocar_bsuid(sistema: dict, wamid: str, conn: sqlite3.Connection) -> None:
    antigo = str(sistema.get("previous_user_id") or "").strip()
    novo = str(sistema.get("user_id") or "").strip()
    if not antigo or not novo or antigo == novo:
        return
    recebidas, pendentes, respostas = repo_msg.trocar_bsuid(antigo, novo, conn)
    audit_log.registrar_na_transacao(
        "bsuid_trocado",
        wamid=wamid,
        detalhe={
            "bsuid_anterior": antigo,
            "bsuid_novo": novo,
            "recebidas": recebidas,
            "pendentes": pendentes,
            "respostas_sem_numero": respostas,
        },
        conn=conn,
    )


async def _processar_botao(msg: dict, de_numero: str, conn: sqlite3.Connection, bsuid: str | None = None) -> None:
    context_id = (msg.get("context") or {}).get("id")
    if not context_id:
        return
    original = conn.execute(
        """
        SELECT id, pessoa_id, finalidade, template_params, doc_arquivo_id
        FROM mensagem_fila WHERE wamid = ?
        """,
        (context_id,),
    ).fetchone()
    if original is None:
        return

    finalidade = original["finalidade"]
    if finalidade in _FINALIDADES_CONFIRMACAO_PRESENCA:
        await _processar_confirmacao_presenca(original, context_id, conn)
    elif finalidade == "envio_documento_aceite":
        await _processar_aceite_documento(original, context_id, de_numero, conn, bsuid)


async def _processar_confirmacao_presenca(original: sqlite3.Row, wamid: str, conn: sqlite3.Connection) -> None:
    from app.repositories import atendimento as repo_atendimento

    try:
        params = json.loads(original["template_params"] or "{}")
    except (json.JSONDecodeError, TypeError):
        params = {}
    agendamento_id = params.get("agendamento_id")
    if not agendamento_id:
        return

    ag = repo_atendimento.buscar_agendamento_por_id(agendamento_id, conn)
    if ag is None:
        return

    try:
        inicio = datetime.fromisoformat(ag["data_hora_inicio"])
    except (ValueError, TypeError):
        inicio = None

    if ag["status"] == "agendado" and inicio is not None and _agora() <= inicio:
        from app.services import atendimento as svc_atendimento

        try:
            svc_atendimento.transicionar_status(agendamento_id, "confirmado", conn)
        except ValueError as exc:
            _log.warning(
                "confirmação de presença: transição inválida para agendamento %s: %s",
                agendamento_id,
                type(exc).__name__,
            )
    else:
        # D6: clique após o horário do atendimento (ou agendamento já mudou de
        # status) — ignorado, sem página web de expiração nesta fase.
        conn.execute("BEGIN IMMEDIATE")
        try:
            audit_log.registrar_na_transacao(
                "confirmacao_presenca_ignorada",
                pessoa_id=ag["pessoa_id"],
                mensagem_fila_id=original["id"],
                wamid=wamid,
                detalhe={"agendamento_id": agendamento_id, "status": ag["status"]},
                conn=conn,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


async def _processar_aceite_documento(
    original: sqlite3.Row, wamid: str, de_numero: str, conn: sqlite3.Connection, bsuid: str | None = None
) -> None:
    from app.repositories import documento_aceites as repo_aceites
    from app.repositories import documentos_arquivos as repo_arq

    doc_arquivo_id = original["doc_arquivo_id"]
    if not doc_arquivo_id:
        return

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.36: o aceite e o registro dele vão na mesma transação (regra do item 1.27).
        arq = repo_arq.buscar_por_id(doc_arquivo_id, conn)
        if arq is not None and repo_aceites.registrar(
            arq["documento_id"], original["id"], wamid, de_numero, conn, bsuid=bsuid
        ):
            audit_log.registrar_na_transacao(
                "aceite_documento_registrado",
                pessoa_id=original["pessoa_id"],
                mensagem_fila_id=original["id"],
                wamid=wamid,
                detalhe={"documento_id": arq["documento_id"]},
                conn=conn,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def _processar_status(value: dict, conn: sqlite3.Connection) -> None:
    for status_obj in value.get("statuses", []):
        if not isinstance(status_obj, dict):
            continue
        wamid = status_obj.get("id", "")
        status = status_obj.get("status", "")
        acao = ACAO_POR_STATUS.get(status)
        if not acao:
            continue

        conn.execute("BEGIN IMMEDIATE")
        try:
            # Item 1.36: a mensagem é lida e o aviso é gravado, com o registro, dentro da mesma trava.
            row = conn.execute("SELECT id, pessoa_id FROM mensagem_fila WHERE wamid = ?", (wamid,)).fetchone()
            if row:
                # Item 3.28: o BSUID de quem recebeu vem em recipient_user_id (omitido no failed de envio por número).
                bsuid = str(status_obj.get("recipient_user_id") or "").strip()
                if bsuid:
                    repo_msg.gravar_bsuid_destino(row["id"], bsuid, conn)
                mudou = repo_msg.registrar_status_entrega(
                    row["id"], status, _momento_status(status_obj), _erro_status(status_obj), conn
                )
                # Item 19.125: aviso repetido, ou que não muda a mensagem, não grava auditoria de novo.
                if mudou:
                    audit_log.registrar_na_transacao(
                        acao,
                        pessoa_id=row["pessoa_id"],
                        mensagem_fila_id=row["id"],
                        wamid=wamid,
                        conn=conn,
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


# Horário do aviso da Meta (segundos Unix, UTC), no formato de CURRENT_TIMESTAMP usado em enviado_em.
def _momento_status(status_obj: dict) -> str:
    try:
        momento = datetime.fromtimestamp(int(status_obj.get("timestamp")), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        momento = datetime.now(UTC)
    return momento.strftime("%Y-%m-%d %H:%M:%S")


def _erro_status(status_obj: dict) -> str:
    erros = status_obj.get("errors")
    primeiro = erros[0] if isinstance(erros, list) and erros and isinstance(erros[0], dict) else {}
    titulo = primeiro.get("title") or primeiro.get("message") or "sem detalhe"
    codigo = primeiro.get("code")
    return f"Falha de entrega na Meta: {codigo} — {titulo}" if codigo else f"Falha de entrega na Meta: {titulo}"
