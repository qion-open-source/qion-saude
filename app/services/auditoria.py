import json
import sqlite3

from app.repositories import auditoria as repo
from app.utils import PAGE_SIZE_PADRAO, paginar

CAMPOS_MASCARADOS = {
    "senha_hash",
    "token",
    "wapp_token_cifrado",
    "wapp_webhook_secret",
    "wapp_verify_token",
    "pfx_cifrado",
    "api_key_cifrada",
    "webhook_segredo_cifrado",
    "payload_cifrado",
    "webhook_token_cifrado",
}

_ACOES = frozenset({"CREATE", "UPDATE", "DELETE", "SOFT_DELETE"})


def _serializavel(valor):
    if valor is None or isinstance(valor, (str, int, float, bool)):
        return valor
    # Item 1.111: lista e dicionário vão como JSON (o json_extract abre); o que o JSON não grava vira texto.
    if isinstance(valor, (list, tuple)):
        return [_serializavel(item) for item in valor]
    if isinstance(valor, dict):
        return {str(chave): _serializavel(item) for chave, item in valor.items()}
    return str(valor)


def _mascarar(dados: dict | None) -> dict | None:
    if dados is None:
        return None
    return {chave: ("***" if chave in CAMPOS_MASCARADOS else _serializavel(valor)) for chave, valor in dados.items()}


def _diff(antes: dict, depois: dict) -> tuple[dict, dict]:
    antes_alterado = {}
    depois_alterado = {}
    for chave, valor_depois in depois.items():
        valor_antes = antes.get(chave)
        if valor_antes != valor_depois:
            antes_alterado[chave] = valor_antes
            depois_alterado[chave] = valor_depois
    return antes_alterado, depois_alterado


def registrar(
    conn: sqlite3.Connection,
    usuario_id: int | None,
    acao: str,
    entidade: str,
    entidade_id: int,
    antes: dict | None = None,
    depois: dict | None = None,
    origem: str = "ui",
) -> None:
    if acao not in _ACOES:
        raise ValueError(f"Ação de auditoria inválida: {acao}")

    if acao == "UPDATE" and antes is not None and depois is not None:
        antes, depois = _diff(antes, depois)
        if not depois:
            return

    dados_antes = _mascarar(antes)
    dados_depois = _mascarar(depois)

    repo.inserir(
        {
            "usuario_id": usuario_id,
            "acao": acao,
            "entidade": entidade,
            "entidade_id": entidade_id,
            "dados_antes": json.dumps(dados_antes, ensure_ascii=False) if dados_antes is not None else None,
            "dados_depois": json.dumps(dados_depois, ensure_ascii=False) if dados_depois is not None else None,
            "origem": origem,
        },
        conn,
    )


def listar_auditoria(
    filtros: dict,
    conn: sqlite3.Connection,
    pagina: int,
    por_pagina: int = PAGE_SIZE_PADRAO,
    primeiro_registro: int | None = None,
) -> dict:
    total = repo.contar(filtros, conn)
    paginacao = paginar(total, pagina, por_pagina, primeiro_registro=primeiro_registro)
    registros = [dict(r) for r in repo.listar(filtros, conn, offset=paginacao["offset"], limit=por_pagina)]
    for r in registros:
        r["dados_antes"] = json.loads(r["dados_antes"]) if r["dados_antes"] else None
        r["dados_depois"] = json.loads(r["dados_depois"]) if r["dados_depois"] else None
    return {"registros": registros, "paginacao": paginacao}
