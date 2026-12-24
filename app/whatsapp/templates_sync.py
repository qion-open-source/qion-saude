import asyncio
import json
import logging
import sqlite3

from app.repositories import mensageria as repo_msg
from app.services import auditoria
from app.services import whatsapp_config as svc_wapp_config
from app.whatsapp import api_client as wapp_api
from app.whatsapp import audit_log
from app.whatsapp.finalidades import FINALIDADES_COM_TEMPLATE, finalidade_label, motivo_modelo_incompativel

_log = logging.getLogger(__name__)

_MSG_MUDOU_DURANTE_A_EXCLUSAO = (
    "O modelo '{nome}' foi apagado no WhatsApp, mas foi vinculado a uma finalidade ou entrou na fila enquanto "
    "a exclusão era feita. Ele continua na lista: desvincule a finalidade ou cancele as mensagens, e a "
    "sincronização diária o remove."
)
_MSG_EXCLUSAO_NAO_GRAVADA = (
    "O modelo '{nome}' foi apagado no WhatsApp, mas o sistema estava ocupado e ele continua na lista. "
    "A sincronização dos modelos (a diária ou o botão 'Sincronizar modelos') o remove."
)

# Template excluído na Meta fica PENDING_DELETION por até 30 dias e depois DELETED: conta como ausente (item 2.3).
_STATUS_EXCLUIDO_NA_META = frozenset({"PENDING_DELETION", "DELETED"})
# Status da Meta fora do CHECK de wapp_templates.status; nenhum deles permite envio (item 3.6).
_STATUS_META_PARA_LOCAL = {"IN_APPEAL": "REJECTED", "LIMIT_EXCEEDED": "REJECTED", "ARCHIVED": "PAUSED"}


async def sincronizar(conn: sqlite3.Connection, desvinculados: list[str] | None = None) -> int:
    config = svc_wapp_config.obter_ativa(conn)
    if config is None:
        return 0
    templates = await wapp_api.listar_templates(config)
    vigentes = [t for t in templates if t.get("status") not in _STATUS_EXCLUIDO_NA_META]
    waba_id = config.get("wapp_waba_id") or None
    sincronizados = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.36: a gravação e a remoção dos ausentes ficam numa transação só, aberta depois da Meta.
        for t in vigentes:
            status = t.get("status", "PENDING")
            try:
                repo_msg.gravar_template_sincronizado(
                    t["id"],
                    t["name"],
                    t.get("language", "pt_BR"),
                    t.get("category", "UTILITY"),
                    _STATUS_META_PARA_LOCAL.get(status, status),
                    json.dumps(t.get("components", []), ensure_ascii=False),
                    waba_id,
                    conn,
                )
                sincronizados += 1
            except Exception as exc:
                # Um template com estrutura inesperada não pode abortar a sincronização
                # dos demais nem descartar o que já foi processado neste ciclo.
                _log.warning("falha ao sincronizar template %s: %s", t.get("id"), type(exc).__name__)
                continue
        if templates:
            chaves_meta = {(t.get("name"), t.get("language", "pt_BR")) for t in vigentes}
            removidos = _remover_ausentes(conn, chaves_meta)
            if removidos:
                _log.info("%d template(s) ausente(s) da Meta removido(s)", removidos)
        _desvincular_incompativeis(conn, desvinculados if desvinculados is not None else [])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return sincronizados


# Só sai do QiON o que a Meta não lista mais e não tem finalidade (decisão D3).
def _remover_ausentes(conn: sqlite3.Connection, chaves_meta: set[tuple[str, str]]) -> int:
    removidos = 0
    for tpl in repo_msg.listar_templates_sem_finalidade(conn):
        if (tpl["nome"], tpl["idioma"]) in chaves_meta:
            continue
        auditoria.registrar(conn, None, "DELETE", "wapp_templates", tpl["id"], antes=dict(tpl), origem="sistema")
        repo_msg.excluir_template(tpl["id"], conn)
        removidos += 1
    return removidos


# Item 4.17: a vinculação só confere o modelo uma vez; o que a Meta mudou depois é conferido aqui, a cada sincronização.
def _desvincular_incompativeis(conn: sqlite3.Connection, desvinculados: list[str]) -> None:
    for tpl in repo_msg.listar_templates_com_finalidade(conn):
        finalidade = tpl["finalidade"]
        rotulo = finalidade_label(finalidade)
        try:
            if finalidade in FINALIDADES_COM_TEMPLATE:
                motivo = motivo_modelo_incompativel(tpl["nome"], tpl["componentes"], finalidade)
            else:
                motivo = f"A finalidade '{rotulo}' não se vincula a um modelo."
        except Exception as exc:
            # Componentes ilegíveis não podem derrubar a sincronização dos outros modelos.
            _log.warning(
                "falha ao conferir o modelo %s vinculado a %s: %s", tpl["nome"], finalidade, type(exc).__name__
            )
            continue
        if motivo is None:
            continue
        repo_msg.atualizar_finalidade_template(tpl["id"], None, conn)
        depois = dict(repo_msg.buscar_template_registro(tpl["id"], conn))
        auditoria.registrar(
            conn, None, "UPDATE", "wapp_templates", tpl["id"], antes=dict(tpl), depois=depois, origem="sistema"
        )
        _log.warning("modelo %s desvinculado da finalidade %s: %s", tpl["nome"], finalidade, motivo)
        canceladas = _cancelar_pendentes_do_modelo(conn, tpl["nome"], finalidade, rotulo)
        desvinculados.append(f"{tpl['nome']} ({rotulo}{_canceladas_no_aviso(canceladas)})")


# Item 4.20: a pendente foi montada para o modelo antigo e a Meta a recusaria; a que já está em 'processando' segue.
def _cancelar_pendentes_do_modelo(conn: sqlite3.Connection, nome: str, finalidade: str, rotulo: str) -> int:
    motivo = (
        f"Cancelada na sincronização dos modelos: o modelo '{nome}' foi desvinculado da finalidade '{rotulo}' "
        "porque não atende mais ao que ela exige."
    )
    pendentes = repo_msg.listar_pendentes_da_finalidade_com_template(nome, finalidade, conn)
    for pendente in pendentes:
        antes = dict(repo_msg.buscar_mensagem_por_id(pendente["id"], conn))
        repo_msg.cancelar_mensagem_com_motivo(pendente["id"], motivo, conn)
        depois = dict(repo_msg.buscar_mensagem_por_id(pendente["id"], conn))
        auditoria.registrar(
            conn, None, "UPDATE", "mensagem_fila", pendente["id"], antes=antes, depois=depois, origem="sistema"
        )
        audit_log.registrar_na_transacao(
            "mensagem_cancelada",
            pessoa_id=antes["pessoa_id"],
            mensagem_fila_id=pendente["id"],
            detalhe={"motivo": "modelo_desvinculado", "modelo": nome},
            conn=conn,
        )
    if pendentes:
        _log.warning("%d mensagem(ns) pendente(s) com o modelo %s cancelada(s)", len(pendentes), nome)
    return len(pendentes)


def _canceladas_no_aviso(canceladas: int) -> str:
    if canceladas == 1:
        return "; 1 mensagem pendente cancelada"
    if canceladas:
        return f"; {canceladas} mensagens pendentes canceladas"
    return ""


# Apaga primeiro na Meta (só aquele idioma, pelo hsm_id) e só depois no QiON (decisão D4).
async def excluir_template(template_id: int, conn: sqlite3.Connection, usuario_id: int | None) -> dict:
    tpl = repo_msg.buscar_template_registro(template_id, conn)
    if tpl is None:
        raise ValueError("Modelo não encontrado.")
    if tpl["finalidade"]:
        raise ValueError(f"O modelo '{tpl['nome']}' está vinculado a uma finalidade. Desvincule antes de excluir.")
    if repo_msg.existe_mensagem_pendente_com_template(tpl["nome"], conn):
        raise ValueError(
            f"Há mensagens pendentes na fila com o modelo '{tpl['nome']}'. "
            "Aguarde o envio ou cancele essas mensagens antes de excluir."
        )
    config = svc_wapp_config.obter_ativa(conn)
    if config is None:
        raise ValueError("WhatsApp não configurado: cadastre as credenciais antes de excluir modelos.")
    await wapp_api.excluir_template(tpl["nome"], tpl["template_id_meta"], config)
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        # Item 22.13: com o banco ocupado nada é gravado. A exclusão feita na Meta vai para o log e a tela avisa;
        # a sincronização remove a linha (modelo sem finalidade que a Meta não lista mais).
        _log.error(
            "Excluir o modelo %s: %s foi apagado na Meta e a exclusão não foi gravada (%s).",
            template_id,
            tpl["nome"],
            type(exc).__name__,
        )
        raise ValueError(_MSG_EXCLUSAO_NAO_GRAVADA.format(nome=tpl["nome"])) from exc
    try:
        # Item 1.30: a Meta já apagou; a finalidade e a fila conferidas antes da chamada são conferidas de novo.
        atual = repo_msg.buscar_template_registro(template_id, conn)
        if atual is None:
            raise ValueError("Modelo não encontrado.")
        if atual["finalidade"] or repo_msg.existe_mensagem_pendente_com_template(atual["nome"], conn):
            raise ValueError(_MSG_MUDOU_DURANTE_A_EXCLUSAO.format(nome=atual["nome"]))
        antes = dict(atual)
        auditoria.registrar(conn, usuario_id, "DELETE", "wapp_templates", template_id, antes=antes)
        repo_msg.excluir_template(template_id, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return antes


async def iniciar_loop_sincronizacao() -> None:
    from app.database import get_connection
    from app.services.implantacao import gate

    while True:
        try:
            await gate.aguardar_gate_livre()
            conn = get_connection()
            try:
                n = await sincronizar(conn)
                _log.info("%d template(s) sincronizados", n)
            finally:
                conn.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("erro: %s", type(exc).__name__)
        await asyncio.sleep(86400)
