import asyncio
import logging
from pathlib import Path

from cryptography.fernet import Fernet

from app.services._credencial_cifrada_utils import gravar_chave_fernet_env
from app.settings import settings

_log = logging.getLogger(__name__)
_ENV_PATH = Path(__file__).parent.parent.parent / ".env"
_ENV_VAR = "QUION_WAPP_FERNET_KEY"


def get_fernet() -> Fernet:
    chave = settings.wapp_fernet_key
    if not chave:
        chave = Fernet.generate_key().decode()
        gravar_chave_fernet_env(_ENV_PATH, _ENV_VAR, chave)
        settings.wapp_fernet_key = chave
    return Fernet(chave.encode() if isinstance(chave, str) else chave)


def cifrar(payload: bytes) -> bytes:
    return get_fernet().encrypt(payload)


def decifrar(token: bytes) -> bytes:
    return get_fernet().decrypt(token)


async def executar_purge_lgpd(conn) -> int:
    from app.whatsapp import audit_log

    conn.execute("BEGIN IMMEDIATE")
    try:
        caminhos = [
            linha[0]
            for linha in conn.execute(
                "SELECT midia_caminho FROM wapp_mensagens_recebidas "
                "WHERE criado_em < datetime('now', '-90 days') AND midia_caminho IS NOT NULL"
            )
        ]
        cursor = conn.execute("DELETE FROM wapp_mensagens_recebidas WHERE criado_em < datetime('now', '-90 days')")
        removidas = cursor.rowcount
        # Item 1.27: o registro da exclusão vai na mesma transação da exclusão.
        if removidas:
            audit_log.registrar_na_transacao(
                "dados_excluidos_lgpd",
                detalhe={"registros_removidos": removidas},
                conn=conn,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if caminhos:
        from app.whatsapp import midias

        midias.remover_arquivos(caminhos)
    return removidas


async def iniciar_purge_loop() -> None:
    from app.services.implantacao import gate

    while True:
        try:
            await asyncio.sleep(86400)
            await gate.aguardar_gate_livre()
            await _tarefas_do_dia()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("erro no purge: %s", type(exc).__name__)


# Item 14.11: cada tarefa do dia tem o próprio try; a falha de uma não impede as outras no mesmo dia.
async def _tarefas_do_dia() -> None:
    from app.database import get_connection
    from app.services import pagamentos_webhook
    from app.services.implantacao.upload import limpar_temporarios_expirados

    try:
        conn = get_connection()
    except Exception as exc:
        _log.warning("erro no purge: sem conexão com o banco (%s)", type(exc).__name__)
        conn = None
    if conn is not None:
        try:
            try:
                n = await executar_purge_lgpd(conn)
                if n:
                    _log.info("purge: %d registro(s) removidos", n)
            except Exception as exc:
                _log.warning("erro no purge LGPD: %s", type(exc).__name__)
            try:
                n_eventos = pagamentos_webhook.expurgar_eventos_tratados(conn)
                if n_eventos:
                    _log.info("purge: %d evento(s) de pagamento já tratados removidos", n_eventos)
            except Exception as exc:
                _log.warning("erro no expurgo dos eventos de pagamento: %s", type(exc).__name__)
        finally:
            conn.close()
    try:
        n_pacotes = limpar_temporarios_expirados()
        if n_pacotes:
            _log.info("purge: %d pacote(s) temporário(s) de implantação removidos", n_pacotes)
    except Exception as exc:
        _log.warning("erro na limpeza dos pacotes temporários de implantação: %s", type(exc).__name__)
