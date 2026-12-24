import sqlite3
from functools import partial

from app.repositories import prontuarios as repo
from app.services import importacao_lote as motor
from app.services._importacao_utils import buscar_existentes_por_titulo
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_TITULO = 255
_MAX_DESCRICAO = 500

_buscar_existentes = partial(
    buscar_existentes_por_titulo, buscar_por_titulos=repo.buscar_modelos_por_titulos_normalizados
)


def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
    repo.upsert_modelo(valores, conn)


_DESCRITOR = DescritorImportacao(
    tabela="prontuario_modelos",
    cabecalho=["titulo", "descricao", "conteudo"],
    campos={
        "titulo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_TITULO),
        "descricao": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_DESCRICAO),
        "conteudo": CampoDescritor(perfil="html_confiavel", obrigatorio=True, max_len=0),
    },
    chave_natural=("titulo",),
    rotulo_chave="Título",
    buscar_existentes=_buscar_existentes,
    upsert=_upsert,
)


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_DESCRITOR, nome, tamanho)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_DESCRITOR, conteudo, conn)


def executar(conteudo: bytes, conn: sqlite3.Connection, usuario_id: int | None = None) -> ResultadoImportacao:
    return motor.executar(_DESCRITOR, conteudo, conn, usuario_id=usuario_id)
