import sqlite3

from app.repositories import mensageria as repo_msg
from app.services.implantacao import common
from app.whatsapp import optin_manager
from app.whatsapp.phone_validator import normalizar_e164


# Sem consentimento o dispatcher cancela a mensagem da clínica; revogado nunca é reativado (D3a e item 3.34).
def registrar(
    entidade: str,
    pessoa_id: int,
    telefone: str | None,
    numero_linha: int,
    conn: sqlite3.Connection,
    ocorrencias: list[common.Ocorrencia],
    *,
    avisar_telefone_invalido: bool = True,
) -> bool:
    telefone = (telefone or "").strip()
    if not telefone:
        ocorrencias.append(common.aviso(entidade, numero_linha, "Telefone ausente — opt-in de WhatsApp não registrado"))
        return False
    try:
        numero_e164 = normalizar_e164(telefone)
    except ValueError:
        if avisar_telefone_invalido:
            ocorrencias.append(
                common.aviso(
                    entidade,
                    numero_linha,
                    "Telefone inválido — opt-in de WhatsApp não registrado",
                    tipo="Telefone inválido — opt-in de WhatsApp não registrado",
                )
            )
        return False

    existente = repo_msg.buscar_optin_status(pessoa_id, numero_e164, conn)
    if existente:
        if existente["optin"] == 0:
            ocorrencias.append(
                common.aviso(
                    entidade,
                    numero_linha,
                    "Opt-in de WhatsApp já revogado anteriormente por esta pessoa — não reativado pela importação",
                )
            )
        return False

    optin_manager.registrar_optin_sync(pessoa_id, numero_e164, "importacao", None, conn)
    return True
