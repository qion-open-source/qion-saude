import sqlite3

from app.repositories import mensageria as repo_msg
from app.services import auditoria
from app.whatsapp import audit_log
from app.whatsapp.phone_validator import chave_telefone

MSG_TELEFONE_APAGADO = "Cancelada: o telefone do cadastro foi apagado."


# Item 25.2: roda na transação que troca o telefone; a resposta na janela de 24 h fica com o número que escreveu.
def levar_pendentes_ao_telefone_novo(
    pessoa_id: int,
    telefone_antes: str | None,
    telefone: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> int:
    chave_antes = chave_telefone(telefone_antes or "")
    if not chave_antes or chave_antes == chave_telefone(telefone or ""):
        return 0
    levadas = 0
    for pendente in repo_msg.listar_pendentes_com_numero_da_pessoa(pessoa_id, conn):
        if chave_telefone(pendente["numero_destino"]) != chave_antes:
            continue
        antes = dict(repo_msg.buscar_mensagem_por_id(pendente["id"], conn))
        if telefone:
            repo_msg.trocar_numero_da_pendente(pendente["id"], telefone, conn)
        else:
            repo_msg.cancelar_mensagem_com_motivo(pendente["id"], MSG_TELEFONE_APAGADO, conn)
            audit_log.registrar_na_transacao(
                "mensagem_cancelada",
                pessoa_id=pessoa_id,
                mensagem_fila_id=pendente["id"],
                detalhe={"motivo": "telefone_apagado"},
                conn=conn,
            )
        depois = dict(repo_msg.buscar_mensagem_por_id(pendente["id"], conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "mensagem_fila", pendente["id"], antes=antes, depois=depois)
        levadas += 1
    return levadas
