import sqlite3

from app.repositories import pops as repo
from app.services import importacao_lote as motor
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_NOME_CATEGORIA = 120
_MAX_DESCRICAO_CATEGORIA = 255
_MAX_CODIGO_POP = 40
_MAX_TITULO_POP = 200
_MAX_ORGAO_REGULADOR = 60
_MAX_VERSAO = 20
_FONTES_VALIDAS = ("auto", "pf", "pj")


# ----------------------------------------------------------------------------
# pop_categorias
# ----------------------------------------------------------------------------


def _buscar_existentes_categorias(
    chaves: list[tuple[str, ...]], conn: sqlite3.Connection
) -> dict[tuple[str, ...], dict]:
    nomes = [chave[0] for chave in chaves]
    existentes = repo.buscar_categorias_por_nomes_normalizados(nomes, conn)
    return {(nome,): dado for nome, dado in existentes.items()}


def _montar_descritor_categorias(usuario_id: int | None) -> DescritorImportacao:
    def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
        existente = repo.buscar_categoria_por_nome_normalizado(valores["nome"], conn)
        descricao = valores.get("descricao") or None
        if existente:
            # Item 1.108 (S1): célula vazia mantém a descrição gravada; para apagar, a tela.
            repo.atualizar_categoria(existente["id"], valores["nome"], descricao or existente["descricao"], conn)
        else:
            repo.criar_categoria(valores["nome"], descricao, conn)

    return DescritorImportacao(
        tabela="pop_categorias",
        cabecalho=["nome", "descricao"],
        campos={
            "nome": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_NOME_CATEGORIA),
            "descricao": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_DESCRICAO_CATEGORIA),
        },
        chave_natural=("nome",),
        rotulo_chave="Categoria de POP",
        buscar_existentes=_buscar_existentes_categorias,
        upsert=_upsert,
    )


def validar_arquivo_categorias(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_montar_descritor_categorias(None), nome, tamanho)


def analisar_para_preview_categorias(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_montar_descritor_categorias(None), conteudo, conn)


def executar_categorias(conteudo: bytes, usuario_id: int, conn: sqlite3.Connection) -> ResultadoImportacao:
    return motor.executar(_montar_descritor_categorias(usuario_id), conteudo, conn, usuario_id=usuario_id)


# ----------------------------------------------------------------------------
# pop_modelos
# ----------------------------------------------------------------------------


def _normalizar_linha_modelo(valores: dict[str, str]) -> tuple[dict[str, str], tuple[str, str] | None]:
    # Item 1.108 (S1): vazio fica vazio aqui; o _upsert escolhe entre o valor gravado e o padrão.
    versao = valores.get("versao", "").strip()
    fonte_cabecalho = valores.get("fonte_cabecalho", "").strip()
    if fonte_cabecalho and fonte_cabecalho not in _FONTES_VALIDAS:
        return valores, (
            "fonte_cabecalho",
            f"Valor inválido — use um de: {', '.join(_FONTES_VALIDAS)}",
        )
    valores["versao"] = versao
    valores["fonte_cabecalho"] = fonte_cabecalho
    return valores, None


def _validar_linha_modelo(valores: dict[str, str], conn: sqlite3.Connection) -> tuple[str, str] | None:
    nome_categoria = valores["categoria"]
    categoria = repo.buscar_categoria_por_nome_normalizado(nome_categoria, conn)
    if not categoria:
        return (
            "categoria",
            f"Categoria '{nome_categoria}' não encontrada — importe as categorias antes dos modelos",
        )
    if not categoria["ativo"]:
        return ("categoria", f"Categoria '{nome_categoria}' está inativa")
    valores["categoria_id"] = str(categoria["id"])
    return None


def _buscar_existentes_modelos(chaves: list[tuple[str, ...]], conn: sqlite3.Connection) -> dict[tuple[str, ...], dict]:
    codigos = [chave[0] for chave in chaves]
    existentes = repo.buscar_modelos_por_codigos(codigos, conn)
    return {(codigo,): dado for codigo, dado in existentes.items()}


def _montar_descritor_modelos(usuario_id: int | None) -> DescritorImportacao:
    def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
        dados = {
            "categoria_id": int(valores["categoria_id"]),
            "codigo_pop": valores["codigo_pop"],
            "titulo": valores["titulo"],
            "orgao_regulador": valores.get("orgao_regulador") or None,
            "conteudo": valores["conteudo"],
            "versao": valores.get("versao") or None,
            "fonte_cabecalho": valores.get("fonte_cabecalho") or None,
        }
        existente = repo.buscar_modelo_por_codigo(valores["codigo_pop"], conn)
        if existente:
            # Item 1.108 (S1): célula vazia mantém o valor gravado; para apagar, a tela.
            for campo in ("orgao_regulador", "versao", "fonte_cabecalho"):
                dados[campo] = dados[campo] or existente[campo]
            repo.atualizar_modelo(existente["id"], dados, conn)
        else:
            repo.criar_modelo({**dados, "criado_por": usuario_id}, conn)

    return DescritorImportacao(
        tabela="pop_modelos",
        cabecalho=["categoria", "codigo_pop", "titulo", "orgao_regulador", "versao", "fonte_cabecalho", "conteudo"],
        campos={
            "categoria": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_NOME_CATEGORIA),
            "codigo_pop": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_CODIGO_POP),
            "titulo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_TITULO_POP),
            "orgao_regulador": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_ORGAO_REGULADOR),
            "versao": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_VERSAO),
            "fonte_cabecalho": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_VERSAO),
            "conteudo": CampoDescritor(perfil="html_confiavel", obrigatorio=True, max_len=0),
        },
        chave_natural=("codigo_pop",),
        rotulo_chave="Código de POP",
        buscar_existentes=_buscar_existentes_modelos,
        upsert=_upsert,
        normalizar_linha=_normalizar_linha_modelo,
        validar_linha=_validar_linha_modelo,
    )


def validar_arquivo_modelos(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_montar_descritor_modelos(None), nome, tamanho)


def analisar_para_preview_modelos(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_montar_descritor_modelos(None), conteudo, conn)


def executar_modelos(conteudo: bytes, usuario_id: int, conn: sqlite3.Connection) -> ResultadoImportacao:
    return motor.executar(_montar_descritor_modelos(usuario_id), conteudo, conn, usuario_id=usuario_id)
