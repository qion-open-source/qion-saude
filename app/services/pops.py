import re
import sqlite3

from pydantic import ValidationError

from app.database import _normalize_str
from app.repositories import pops as repo
from app.schemas.pops import CategoriaCreate, CategoriaUpdate, ModeloCreate, ModeloUpdate
from app.services import auditoria
from app.services._validacao_utils import mensagem_validacao
from app.services.html_seguro import limpar_html_rico
from app.services.recusas import AcaoNaoPermitidaError, RegistroNaoEncontradoError

ORGAOS_REGULADORES_CANONICOS = [
    "ANVISA",
    "CRM",
    "COFEN",
    "CRF",
    "CRO",
    "CREFITO",
    "CRP",
    "CRN",
]


def _conteudo_tem_texto(html: str) -> bool:
    return bool(re.sub(r"<[^>]+>", "", html or "").strip())


def _normalizar_conteudo(html: str) -> str:
    html = (html or "").strip()
    html = re.sub(r"(<p[^>]*><br\s*/?></p>\s*)+$", "", html).strip()
    return html


# ----------------------------------------------------------------------------
# Categorias
# ----------------------------------------------------------------------------


def listar_categorias(conn: sqlite3.Connection, busca: str | None = None, offset: int = 0, limit: int = 10):
    return repo.listar_categorias(conn, busca=busca, offset=offset, limit=limit)


def contar_categorias(conn: sqlite3.Connection, busca: str | None = None) -> int:
    return repo.contar_categorias(conn, busca=busca)


def listar_categorias_ativas(conn: sqlite3.Connection, busca: str | None = None):
    return repo.listar_categorias_ativas(conn, busca=busca)


def buscar_categoria(categoria_id: int, conn: sqlite3.Connection):
    return repo.buscar_categoria_por_id(categoria_id, conn)


def criar_categoria(nome: str, descricao: str | None, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    try:
        categoria_v = CategoriaCreate(nome=nome, descricao=descricao)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    if repo.buscar_categoria_por_nome(categoria_v.nome, conn):  # noqa: BR14 — nome UNIQUE, IntegrityError traduzido
        raise AcaoNaoPermitidaError(f"Categoria '{categoria_v.nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        categoria_id = repo.criar_categoria(categoria_v.nome, categoria_v.descricao, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "pop_categorias", categoria_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise AcaoNaoPermitidaError(f"Categoria '{categoria_v.nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise
    return categoria_id


def atualizar_categoria(
    categoria_id: int,
    nome: str,
    descricao: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    try:
        categoria_v = CategoriaUpdate(nome=nome, descricao=descricao)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    existente = repo.buscar_categoria_por_id(categoria_id, conn)
    if not existente:  # noqa: BR14 — categoria nunca apagada; nome UNIQUE, IntegrityError traduzido
        raise RegistroNaoEncontradoError("Categoria não encontrada.")
    duplicada = repo.buscar_categoria_por_nome(categoria_v.nome, conn)
    if duplicada and duplicada["id"] != categoria_id:
        raise AcaoNaoPermitidaError(f"Categoria '{categoria_v.nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.atualizar_categoria(categoria_id, categoria_v.nome, categoria_v.descricao, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_categorias", categoria_id, antes=antes, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise AcaoNaoPermitidaError(f"Categoria '{categoria_v.nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise


def inativar_categoria(categoria_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    existente = repo.buscar_categoria_por_id(categoria_id, conn)
    if not existente:  # noqa: BR14 — categoria nunca apagada, só inativada
        raise ValueError("Categoria não encontrada.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.desativar_categoria(categoria_id, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_categorias", categoria_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reativar_categoria(categoria_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    existente = repo.buscar_categoria_por_id(categoria_id, conn)
    if not existente:  # noqa: BR14 — categoria nunca apagada, só inativada
        raise ValueError("Categoria não encontrada.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.ativar_categoria(categoria_id, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_categorias", categoria_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Modelos de POP
# ----------------------------------------------------------------------------


def listar_modelos(
    conn: sqlite3.Connection,
    busca: str | None = None,
    categoria_id: int | None = None,
    orgao_regulador: str | None = None,
    offset: int = 0,
    limit: int = 10,
):
    return repo.listar_modelos(
        conn,
        busca=busca,
        categoria_id=categoria_id,
        orgao_regulador=orgao_regulador,
        offset=offset,
        limit=limit,
    )


def contar_modelos(
    conn: sqlite3.Connection,
    busca: str | None = None,
    categoria_id: int | None = None,
    orgao_regulador: str | None = None,
) -> int:
    return repo.contar_modelos(conn, busca=busca, categoria_id=categoria_id, orgao_regulador=orgao_regulador)


def buscar_modelo(modelo_id: int, conn: sqlite3.Connection):
    return repo.buscar_modelo_por_id(modelo_id, conn)


def buscar_modelos_para_caderno(ids: list[int], conn: sqlite3.Connection):
    return repo.buscar_modelos_por_ids(ids, conn)


def listar_orgaos_para_form(conn: sqlite3.Connection, manter: str | None = None) -> list[str]:
    em_uso = repo.listar_orgaos_reguladores_em_uso(conn)
    por_chave: dict[str, str] = {}
    # Item 1.105: o valor gravado no modelo entra primeiro, para a grafia dele ser a da opção.
    # Item 24.123: a chave ignora maiúsculas e acentos, como o filtro da lista (normalize no banco).
    for valor in [*([manter] if manter else []), *ORGAOS_REGULADORES_CANONICOS, *em_uso]:
        chave = _normalize_str(valor)
        por_chave.setdefault(chave, valor)
    return sorted(por_chave.values())


def _validar_categoria_ativa(categoria_id: int, conn: sqlite3.Connection) -> None:
    categoria = repo.buscar_categoria_por_id(categoria_id, conn)
    if not categoria:
        raise RegistroNaoEncontradoError("Categoria não encontrada.")
    if not categoria["ativo"]:
        raise ValueError("Categoria inativa não pode ser selecionada.")


def criar_modelo(dados: dict, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    try:
        modelo_v = ModeloCreate(
            codigo_pop=dados.get("codigo_pop", ""),
            titulo=dados.get("titulo", ""),
            categoria_id=dados.get("categoria_id") or 0,
            orgao_regulador=dados.get("orgao_regulador"),
            versao=dados.get("versao") or "1.0",
            fonte_cabecalho=dados.get("fonte_cabecalho") or "auto",
        )
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    _validar_categoria_ativa(modelo_v.categoria_id, conn)
    conteudo = _normalizar_conteudo(limpar_html_rico(dados.get("conteudo", "")))
    if not _conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    if repo.buscar_modelo_por_codigo(modelo_v.codigo_pop, conn):
        raise AcaoNaoPermitidaError(f"Código '{modelo_v.codigo_pop}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter inativado a categoria depois da conferência de cima.
        _validar_categoria_ativa(modelo_v.categoria_id, conn)
        modelo_id = repo.criar_modelo(
            {
                "categoria_id": modelo_v.categoria_id,
                "codigo_pop": modelo_v.codigo_pop,
                "titulo": modelo_v.titulo,
                "orgao_regulador": modelo_v.orgao_regulador,
                "conteudo": conteudo,
                "versao": modelo_v.versao,
                "fonte_cabecalho": modelo_v.fonte_cabecalho,
                "criado_por": usuario_id,
            },
            conn,
        )
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "pop_modelos", modelo_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise AcaoNaoPermitidaError(f"Código '{modelo_v.codigo_pop}' já existe.") from None
    except Exception:
        conn.rollback()
        raise
    return modelo_id


def atualizar_modelo(modelo_id: int, dados: dict, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    try:
        modelo_v = ModeloUpdate(
            codigo_pop=dados.get("codigo_pop", ""),
            titulo=dados.get("titulo", ""),
            categoria_id=dados.get("categoria_id") or 0,
            orgao_regulador=dados.get("orgao_regulador"),
            versao=dados.get("versao") or "1.0",
            fonte_cabecalho=dados.get("fonte_cabecalho") or "auto",
        )
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    existente = repo.buscar_modelo_por_id(modelo_id, conn)
    if not existente:
        raise RegistroNaoEncontradoError("Modelo de POP não encontrado.")
    _validar_categoria_ativa(modelo_v.categoria_id, conn)
    conteudo = _normalizar_conteudo(limpar_html_rico(dados.get("conteudo", "")))
    if not _conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    duplicado = repo.buscar_modelo_por_codigo(modelo_v.codigo_pop, conn)
    if duplicado and duplicado["id"] != modelo_id:
        raise AcaoNaoPermitidaError(f"Código '{modelo_v.codigo_pop}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _validar_categoria_ativa(modelo_v.categoria_id, conn)
        antes = dict(existente)
        repo.atualizar_modelo(
            modelo_id,
            {
                "categoria_id": modelo_v.categoria_id,
                "codigo_pop": modelo_v.codigo_pop,
                "titulo": modelo_v.titulo,
                "orgao_regulador": modelo_v.orgao_regulador,
                "conteudo": conteudo,
                "versao": modelo_v.versao,
                "fonte_cabecalho": modelo_v.fonte_cabecalho,
            },
            conn,
        )
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise AcaoNaoPermitidaError(f"Código '{modelo_v.codigo_pop}' já existe.") from None
    except Exception:
        conn.rollback()
        raise


def inativar_modelo(modelo_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    existente = repo.buscar_modelo_por_id(modelo_id, conn)
    if not existente:  # noqa: BR14 — modelo nunca apagado, só inativado
        raise ValueError("Modelo de POP não encontrado.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.desativar_modelo(modelo_id, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reativar_modelo(modelo_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    existente = repo.buscar_modelo_por_id(modelo_id, conn)
    if not existente:  # noqa: BR14 — modelo nunca apagado, só inativado
        raise ValueError("Modelo de POP não encontrado.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.ativar_modelo(modelo_id, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pop_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
