import sqlite3

from app.repositories import financeiro as repo
from app.services import importacao_lote as motor
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_NOME = 120
_TIPOS_VALIDOS = ("receita", "despesa", "ambos")


def _validar_tipo(valor: str) -> str | None:
    if valor not in _TIPOS_VALIDOS:
        return f"Tipo inválido — valores aceitos: {', '.join(_TIPOS_VALIDOS)}"
    return None


def _buscar_existentes(chaves: list[tuple[str, ...]], conn: sqlite3.Connection) -> dict[tuple[str, ...], dict]:
    nomes = [chave[0] for chave in chaves]
    existentes = repo.buscar_categorias_por_nomes_normalizados(nomes, conn)
    resultado: dict[tuple[str, ...], dict] = {}
    for nome, dado in existentes.items():
        if dado["sistema"]:
            dado = {
                **dado,
                "bloqueado_mensagem": (
                    f"Categoria '{nome}' é categoria de sistema — não pode ser criada/atualizada pela importação"
                ),
            }
        resultado[(nome,)] = dado
    return resultado


def _montar_descritor(usuario_id: int | None) -> DescritorImportacao:
    def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
        existente = repo.buscar_categoria_por_nome(valores["nome"], conn)
        if not existente:
            existentes_norm = repo.buscar_categorias_por_nomes_normalizados([valores["nome"]], conn)
            existente = existentes_norm.get(valores["nome"])
        if existente:
            repo.atualizar_categoria(existente["id"], valores["nome"], valores["tipo"], conn)
        else:
            repo.criar_categoria(valores["nome"], valores["tipo"], conn)

    return DescritorImportacao(
        tabela="categorias_financeiras",
        cabecalho=["nome", "tipo"],
        campos={
            "nome": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_NOME),
            "tipo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=10, validador=_validar_tipo),
        },
        chave_natural=("nome",),
        rotulo_chave="Categoria",
        buscar_existentes=_buscar_existentes,
        upsert=_upsert,
    )


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_montar_descritor(None), nome, tamanho)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_montar_descritor(None), conteudo, conn)


def executar(conteudo: bytes, usuario_id: int, conn: sqlite3.Connection) -> ResultadoImportacao:
    return motor.executar(_montar_descritor(usuario_id), conteudo, conn, usuario_id=usuario_id)
