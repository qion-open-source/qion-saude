import sqlite3

from pydantic import ValidationError

from app.repositories import servicos as repo
from app.schemas.servicos import ServicoCreate, ServicoUpdate
from app.services import auditoria
from app.services._validacao_utils import mensagem_validacao


def criar(
    codigo: str,
    descricao: str,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
    valor_unitario: float = 0,
) -> int:
    try:
        servico_v = ServicoCreate(codigo=codigo, descricao=descricao, valor_unitario=valor_unitario)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    codigo, descricao, valor_unitario = servico_v.codigo, servico_v.descricao, servico_v.valor_unitario
    existente = repo.buscar_servico_por_codigo(codigo, conn)
    if existente:  # noqa: BR14 — código UNIQUE, IntegrityError traduzido
        raise ValueError(f"Código '{codigo}' já existe")
    conn.execute("BEGIN IMMEDIATE")
    try:
        servico_id = repo.criar_servico(codigo, descricao, valor_unitario, conn)
        depois = dict(repo.buscar_servico_por_id(servico_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "servicos", servico_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Código '{codigo}' já existe") from None
    except Exception:
        conn.rollback()
        raise
    return servico_id


def atualizar(
    servico_id: int,
    codigo: str,
    descricao: str,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
    valor_unitario: float = 0,
) -> None:
    try:
        servico_v = ServicoUpdate(codigo=codigo, descricao=descricao, valor_unitario=valor_unitario)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    codigo, descricao, valor_unitario = servico_v.codigo, servico_v.descricao, servico_v.valor_unitario
    servico = repo.buscar_servico_por_id(servico_id, conn)
    if not servico:  # noqa: BR14 — serviço nunca apagado; código UNIQUE, IntegrityError traduzido
        raise ValueError("Serviço não encontrado")
    existente = repo.buscar_servico_por_codigo(codigo, conn)
    if existente and existente["id"] != servico_id:
        raise ValueError(f"Código '{codigo}' já existe em outro serviço")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(servico)
        repo.atualizar_servico(servico_id, codigo, descricao, valor_unitario, conn)
        depois = dict(repo.buscar_servico_por_id(servico_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "servicos", servico_id, antes=antes, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Código '{codigo}' já existe em outro serviço") from None
    except Exception:
        conn.rollback()
        raise


def definir_ativo(servico_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        servico = repo.buscar_servico_por_id(servico_id, conn)
        if not servico:
            raise ValueError("Serviço não encontrado")
        if bool(servico["ativo"]) == ativo:
            conn.commit()
            return
        antes = dict(servico)
        repo.definir_ativo(servico_id, ativo, conn)
        depois = dict(repo.buscar_servico_por_id(servico_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "servicos", servico_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def definir_exibir_agendamento(
    servico_id: int, exibir: bool, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        servico = repo.buscar_servico_por_id(servico_id, conn)
        if not servico:
            raise ValueError("Serviço não encontrado")
        if bool(servico["exibir_agendamento"]) == exibir:
            conn.commit()
            return
        # O limite é contado dentro da transação: dois pedidos ao mesmo tempo não passam de 10.
        if exibir and repo.contar_servicos_exibir_agendamento(conn) >= 10:
            raise ValueError("Limite de 10 serviços na agenda atingido")
        antes = dict(servico)
        repo.set_exibir_agendamento(servico_id, 1 if exibir else 0, conn)
        depois = dict(repo.buscar_servico_por_id(servico_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "servicos", servico_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
