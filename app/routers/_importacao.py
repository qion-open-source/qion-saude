import sqlite3
from collections.abc import Callable

from fastapi import UploadFile


async def analisar_upload(
    arquivo: UploadFile,
    conn: sqlite3.Connection,
    validar_arquivo: Callable[[str, int], str | None],
    analisar_para_preview: Callable[[bytes, sqlite3.Connection], dict],
) -> dict:
    # Forma compartilhada dos handlers POST .../importar/analisar dos routers de
    # importação (CR14): valida o upload e devolve {"erro_arquivo": ...} ou o
    # contexto de preview. As funções de serviço variam por domínio (genérica,
    # _modelos, _categorias) e entram como Callable -- precedente:
    # app/services/_importacao_utils.py::buscar_existentes_por_titulo.
    conteudo = await arquivo.read()
    erro = validar_arquivo(arquivo.filename or "", len(conteudo))
    if erro:
        return {"erro_arquivo": erro}
    return analisar_para_preview(conteudo, conn)
