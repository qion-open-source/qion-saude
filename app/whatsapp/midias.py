import asyncio
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path

import httpx
from cryptography.fernet import InvalidToken

from app.repositories import mensageria as repo
from app.services import whatsapp_config as svc_wapp_config
from app.services.implantacao import gate
from app.sync.paths_frozen import pasta_quion
from app.utils import agora
from app.whatsapp import api_client, lgpd
from app.whatsapp.exceptions import WappError, WappTokenExpired

_TIPOS_COM_MIDIA = ("image", "audio", "video", "document")
_LIMITE_BYTES = 100 * 1024 * 1024
_INTERVALO_S = 30
_LOTE = 5
_LOTE_RECUPERACAO = 50
_PASTA = "uploads_wapp"
_EXTENSOES = {
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/3gpp": ".3gp",
    "application/pdf": ".pdf",
}
_PREFIXO_POR_TIPO = {"audio": "audio/", "image": "image/", "video": "video/"}
_EXIBICAO_POR_TIPO = {"audio": "audio", "image": "imagem", "video": "video"}


class _DownloadInvalido(Exception):
    pass


def mime_base(mime: str | None) -> str:
    return (mime or "").split(";")[0].replace(" ", "").lower()


def abre_na_pagina(mime: str | None) -> bool:
    return mime_base(mime) in _EXTENSOES


def exibicao(tipo: str, mime: str | None) -> str:
    base = mime_base(mime)
    prefixo = _PREFIXO_POR_TIPO.get(tipo)
    if prefixo and abre_na_pagina(base) and base.startswith(prefixo):
        return _EXIBICAO_POR_TIPO[tipo]
    return "arquivo"


def extensao(mime: str | None, nome: str | None) -> str:
    base = mime_base(mime)
    if base in _EXTENSOES:
        return _EXTENSOES[base]
    sufixo = Path(nome or "").suffix[1:].lower()
    return f".{sufixo}" if sufixo and len(sufixo) <= 10 and sufixo.isalnum() else ".bin"


def caminho_absoluto(relativo: str) -> Path | None:
    raiz = (pasta_quion() / _PASTA).resolve()
    alvo = (pasta_quion() / relativo).resolve()
    return alvo if raiz in alvo.parents and alvo.is_file() else None


def _abrir_payload(bruto: str | None) -> dict | None:
    texto = (bruto or "").lstrip()
    if not texto.startswith("{"):
        try:
            texto = lgpd.decifrar(texto.encode()).decode()
        except (InvalidToken, ValueError):
            return None
    try:
        dados = json.loads(texto)
    except ValueError:
        return None
    return dados if isinstance(dados, dict) else None


def _achar_mensagem(dados: dict, wamid: str) -> dict | None:
    for entry in dados.get("entry") or []:
        for change in (entry.get("changes") or []) if isinstance(entry, dict) else []:
            valor = change.get("value") if isinstance(change, dict) else None
            for msg in (valor.get("messages") or []) if isinstance(valor, dict) else []:
                if isinstance(msg, dict) and msg.get("id") == wamid:
                    return msg
    return None


def _preencher(linha: sqlite3.Row, conn: sqlite3.Connection) -> bool:
    dados = _abrir_payload(linha["payload_raw"])
    msg = _achar_mensagem(dados, linha["wamid"]) if dados else None
    objeto = (msg or {}).get(linha["tipo_mensagem"])
    objeto = objeto if isinstance(objeto, dict) else {}
    midia_id = str(objeto.get("id") or "").strip()
    if not midia_id:
        repo.marcar_midia_falhou(linha["id"], "id da mídia não encontrado no payload", conn)
        return False
    mime = str(objeto.get("mime_type") or "").strip() or None
    nome = None
    if linha["tipo_mensagem"] == "document":
        nome = str(objeto.get("filename") or "").strip()[:200] or None
    repo.gravar_midia_pendente(linha["id"], midia_id, mime, nome, conn)
    return True


def preencher_ids_recentes(conn: sqlite3.Connection) -> int:
    preenchidas = 0
    while True:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Item 1.36: o lote é lido dentro da trava, para a situação não mudar entre a leitura e a gravação.
            linhas = repo.listar_recebidas_midia_sem_situacao(_LOTE_RECUPERACAO, conn)
            for linha in linhas:
                preenchidas += _preencher(linha, conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        if not linhas:
            return preenchidas


def marcar_expiradas(conn: sqlite3.Connection) -> int:
    conn.execute("BEGIN IMMEDIATE")
    try:
        expiradas = repo.marcar_midias_expiradas(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return expiradas


def _gravar_arquivo(destino: Path, conteudo: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    try:
        parcial.write_bytes(conteudo)
        os.replace(parcial, destino)
    finally:
        parcial.unlink(missing_ok=True)


def _erro_curto(exc: Exception) -> str:
    if isinstance(exc, (WappError, _DownloadInvalido)):
        return f"{type(exc).__name__}: {exc}"[:200]
    return type(exc).__name__


async def _baixar_uma(conn: sqlite3.Connection, linha: sqlite3.Row, config: dict) -> bool:
    info = await api_client.obter_midia(linha["midia_id"], config)
    tamanho = int(info.get("file_size") or 0)
    if tamanho > _LIMITE_BYTES:
        conn.execute("BEGIN IMMEDIATE")
        try:
            repo.marcar_midia_falhou(linha["id"], "arquivo acima de 100 MB", conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return False
    conteudo = await api_client.baixar_midia(str(info.get("url") or ""), config)
    esperado = str(info.get("sha256") or "").lower()
    if not esperado or hashlib.sha256(conteudo).hexdigest() != esperado:
        raise _DownloadInvalido("sha256 diferente do informado pela Meta")
    if len(conteudo) > _LIMITE_BYTES or (tamanho and len(conteudo) != tamanho):
        raise _DownloadInvalido("tamanho diferente do informado pela Meta")
    mime = mime_base(info.get("mime_type")) or mime_base(linha["midia_mime"])
    mes = agora().strftime("%Y-%m")
    relativo = f"{_PASTA}/{mes}/{uuid.uuid4().hex}{extensao(mime, linha['midia_nome'])}"
    destino = pasta_quion() / relativo
    await asyncio.to_thread(_gravar_arquivo, destino, conteudo)
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.22: a mensagem pode ter expirado ou saído da fila durante o download.
        registrada = repo.registrar_midia_baixada(linha["id"], relativo, mime, len(conteudo), conn)
        conn.commit()
    except Exception:
        conn.rollback()
        destino.unlink(missing_ok=True)
        raise
    if not registrada:
        destino.unlink(missing_ok=True)
    return registrada


def _registrar_falha(conn: sqlite3.Connection, linha: sqlite3.Row, exc: Exception) -> None:
    tentativas = linha["midia_tentativas"] + 1
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.36: a falha só conta se a mensagem segue pendente e com as tentativas lidas antes.
        repo.registrar_falha_de_midia(linha["id"], tentativas, min(2**tentativas, 360), _erro_curto(exc), conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def baixar_pendentes(conn: sqlite3.Connection, config: dict | None) -> int:
    if not config:
        return 0
    baixadas = 0
    for linha in repo.listar_midias_pendentes(_LOTE, conn):
        try:
            baixadas += await _baixar_uma(conn, linha, config)
        except WappTokenExpired as exc:
            _registrar_falha(conn, linha, exc)
            break
        except (WappError, httpx.HTTPError, _DownloadInvalido, OSError) as exc:
            _registrar_falha(conn, linha, exc)
    return baixadas


async def executar_ciclo(conn: sqlite3.Connection) -> None:
    preencher_ids_recentes(conn)
    marcar_expiradas(conn)
    await baixar_pendentes(conn, svc_wapp_config.obter_ativa(conn))


async def iniciar_loop_midias() -> None:
    from app.database import get_connection

    print("[midias] iniciando")
    while True:
        try:
            await gate.aguardar_gate_livre(_INTERVALO_S)
            conn = get_connection()
            try:
                await executar_ciclo(conn)
            finally:
                conn.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[midias] erro inesperado: {type(exc).__name__}", file=sys.stderr)
        await asyncio.sleep(_INTERVALO_S)


def remover_arquivos(caminhos: list[str]) -> int:
    removidos = 0
    for caminho in caminhos:
        alvo = caminho_absoluto(caminho)
        if alvo:
            alvo.unlink(missing_ok=True)
            removidos += 1
    return removidos
