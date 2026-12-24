import sqlite3

from app.repositories import servicos as repo
from app.services import importacao_lote as motor
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_CODIGO = 20
_MAX_DESCRICAO = 255


def _buscar_existentes(chaves: list[tuple[str, ...]], conn: sqlite3.Connection) -> dict[tuple[str, ...], dict]:
    codigos = [chave[0] for chave in chaves]
    existentes = repo.buscar_servicos_por_codigos(codigos, conn)
    return {(codigo,): dado for codigo, dado in existentes.items()}


def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
    repo.upsert_servico(valores["codigo"], valores["descricao"], conn)


_DESCRITOR = DescritorImportacao(
    tabela="servicos",
    cabecalho=["codigo", "descricao"],
    campos={
        "codigo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_CODIGO),
        "descricao": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_DESCRICAO),
    },
    chave_natural=("codigo",),
    rotulo_chave="Código",
    buscar_existentes=_buscar_existentes,
    upsert=_upsert,
)


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_DESCRITOR, nome, tamanho)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_DESCRITOR, conteudo, conn)


def executar(conteudo: bytes, conn: sqlite3.Connection, usuario_id: int | None = None) -> ResultadoImportacao:
    return motor.executar(_DESCRITOR, conteudo, conn, usuario_id=usuario_id)
