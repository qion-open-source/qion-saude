import sqlite3
from functools import partial

from app.repositories import documentos as repo
from app.services import importacao_lote as motor
from app.services._importacao_utils import buscar_existentes_por_titulo
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_TITULO = 255
_MAX_DESCRICAO = 500
_MAX_TIPOS_COMPATIVEIS = 255

_buscar_existentes = partial(
    buscar_existentes_por_titulo, buscar_por_titulos=repo.buscar_modelos_por_titulos_normalizados
)


def _montar_descritor(usuario_id: int | None) -> DescritorImportacao:
    def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
        repo.upsert_modelo({**valores, "criado_por": usuario_id}, conn)

    return DescritorImportacao(
        tabela="documento_modelos",
        cabecalho=["titulo", "descricao", "tipos_compativeis", "conteudo"],
        campos={
            "titulo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_TITULO),
            "descricao": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_DESCRICAO),
            "tipos_compativeis": CampoDescritor(
                perfil="texto_simples", obrigatorio=True, max_len=_MAX_TIPOS_COMPATIVEIS
            ),
            "conteudo": CampoDescritor(perfil="html_confiavel", obrigatorio=True, max_len=0),
        },
        chave_natural=("titulo",),
        rotulo_chave="Título",
        buscar_existentes=_buscar_existentes,
        upsert=_upsert,
    )


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_montar_descritor(None), nome, tamanho)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_montar_descritor(None), conteudo, conn)


def executar(conteudo: bytes, usuario_id: int, conn: sqlite3.Connection) -> ResultadoImportacao:
    return motor.executar(_montar_descritor(usuario_id), conteudo, conn, usuario_id=usuario_id)
