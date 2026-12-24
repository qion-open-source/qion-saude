import hashlib
import sqlite3
from datetime import UTC, datetime

from pydantic import ValidationError

from app.repositories import atendimento as ag_repo
from app.repositories import prontuarios as repo
from app.schemas.prontuarios import ModeloCreate, ModeloUpdate
from app.services import auditoria
from app.services._texto_utils import conteudo_tem_texto, normalizar_conteudo
from app.services._validacao_utils import mensagem_validacao
from app.services.html_seguro import limpar_html_rico
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.utils import eh_dono_ou_gestor


def criar(
    agendamento_id: int,
    usuario_id: int,
    conteudo: str,
    conn: sqlite3.Connection,
) -> int:
    ag = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado")
    if ag["usuario_id"] != usuario_id:
        raise AcessoNegadoError("Agendamento pertence a outro profissional")
    if ag["status"] != "em_atendimento":
        raise AcaoNaoPermitidaError("Prontuário só pode ser criado durante o atendimento")
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo do prontuário é obrigatório.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o agendamento depois da conferência de cima.
        ag_atual = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag_atual:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if ag_atual["status"] != "em_atendimento":
            raise AcaoNaoPermitidaError("Prontuário só pode ser criado durante o atendimento")
        prontuario_id = repo.criar_prontuario(
            {
                "agendamento_id": agendamento_id,
                "paciente_id": ag["paciente_id"],
                "usuario_id": usuario_id,
                "conteudo": conteudo,
                "data_atendimento": ag["data_hora_inicio"][:10],
            },
            conn,
        )
        depois = dict(repo.buscar_por_id(prontuario_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "prontuarios", prontuario_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return prontuario_id


def atualizar_conteudo(
    prontuario_id: int,
    usuario_id: int,
    conteudo: str,
    conn: sqlite3.Connection,
) -> None:
    # Item 1.127: o tipo da recusa diz o código na rota (404, 403, 409); conteúdo vazio segue 422.
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise RegistroNaoEncontradoError("Prontuário não encontrado")
    if pr["usuario_id"] != usuario_id:
        raise AcessoNegadoError("Prontuário pertence a outro profissional")
    if pr["assinado"]:
        raise AcaoNaoPermitidaError("Prontuário assinado não pode ser editado")
    ag = ag_repo.buscar_agendamento_por_id(pr["agendamento_id"], conn)
    if not ag or ag["status"] != "em_atendimento":
        raise AcaoNaoPermitidaError("Edição só é permitida durante o atendimento")
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo do prontuário é obrigatório.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o prontuário depois da conferência de cima.
        atual = repo.buscar_por_id(prontuario_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Prontuário não encontrado")
        if atual["assinado"]:
            raise AcaoNaoPermitidaError("Prontuário assinado não pode ser editado")
        ag_atual = ag_repo.buscar_agendamento_por_id(atual["agendamento_id"], conn)
        if not ag_atual or ag_atual["status"] != "em_atendimento":
            raise AcaoNaoPermitidaError("Edição só é permitida durante o atendimento")
        antes = dict(pr)
        repo.atualizar_conteudo(prontuario_id, conteudo, conn)
        depois = dict(repo.buscar_por_id(prontuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "prontuarios", prontuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def remover(prontuario_id: int, usuario_id: int, conn: sqlite3.Connection) -> int:
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise RegistroNaoEncontradoError("Prontuário não encontrado")
    if pr["usuario_id"] != usuario_id:
        raise AcessoNegadoError("Prontuário pertence a outro profissional")
    if pr["assinado"]:
        raise AcaoNaoPermitidaError("Prontuário assinado não pode ser removido")
    ag = ag_repo.buscar_agendamento_por_id(pr["agendamento_id"], conn)
    if not ag or ag["status"] != "em_atendimento":
        raise AcaoNaoPermitidaError("Remoção só permitida durante o atendimento")
    agendamento_id = pr["agendamento_id"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o prontuário depois da conferência de cima.
        atual = repo.buscar_por_id(prontuario_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Prontuário não encontrado")
        if atual["assinado"]:
            raise AcaoNaoPermitidaError("Prontuário assinado não pode ser removido")
        ag_atual = ag_repo.buscar_agendamento_por_id(atual["agendamento_id"], conn)
        if not ag_atual or ag_atual["status"] != "em_atendimento":
            raise AcaoNaoPermitidaError("Remoção só permitida durante o atendimento")
        repo.remover_prontuario(prontuario_id, conn)
        auditoria.registrar(conn, usuario_id, "DELETE", "prontuarios", prontuario_id, antes=dict(pr))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return agendamento_id


def assinar(prontuario_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        pr = repo.buscar_por_id(prontuario_id, conn)
        if not pr:
            raise RegistroNaoEncontradoError("Prontuário não encontrado")
        if pr["usuario_id"] != usuario_id:
            raise AcessoNegadoError("Prontuário pertence a outro profissional")
        if pr["assinado"]:
            raise AcaoNaoPermitidaError("Prontuário já está assinado")
        ag = ag_repo.buscar_agendamento_por_id(pr["agendamento_id"], conn)
        if not ag or ag["status"] != "em_atendimento":
            raise AcaoNaoPermitidaError("Assinatura permitida apenas durante atendimento em andamento")
        ts = datetime.now(UTC).isoformat()
        payload = f"{normalizar_conteudo(pr['conteudo'])}|{usuario_id}|{ts}"
        hash_assinatura = hashlib.sha256(payload.encode()).hexdigest()
        antes = dict(pr)
        repo.assinar(prontuario_id, usuario_id, hash_assinatura, conn)
        depois = dict(repo.buscar_por_id(prontuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "prontuarios", prontuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reabrir_prontuario(prontuario_id: int, usuario_id: int, conn: sqlite3.Connection) -> int:
    pr = repo.buscar_por_id(prontuario_id, conn)
    if not pr:
        raise RegistroNaoEncontradoError("Prontuário não encontrado")
    if pr["usuario_id"] != usuario_id:
        raise AcessoNegadoError("Prontuário pertence a outro profissional")
    if not pr["assinado"]:
        raise AcaoNaoPermitidaError("Prontuário não está assinado")
    ag = ag_repo.buscar_agendamento_por_id(pr["agendamento_id"], conn)
    if not ag or ag["status"] != "em_atendimento":
        raise AcaoNaoPermitidaError("Reabertura de prontuário só é permitida durante atendimento em andamento")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o prontuário depois da conferência de cima.
        atual = repo.buscar_por_id(prontuario_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Prontuário não encontrado")
        if not atual["assinado"]:
            raise AcaoNaoPermitidaError("Prontuário não está assinado")
        ag_atual = ag_repo.buscar_agendamento_por_id(atual["agendamento_id"], conn)
        if not ag_atual or ag_atual["status"] != "em_atendimento":
            raise AcaoNaoPermitidaError("Reabertura de prontuário só é permitida durante atendimento em andamento")
        antes = dict(pr)
        repo.limpar_assinatura(prontuario_id, conn)
        depois = dict(repo.buscar_por_id(prontuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "prontuarios", prontuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return pr["agendamento_id"]


def reabrir_agendamento(agendamento_id: int, usuario_id: int, papel: str, conn: sqlite3.Connection) -> None:
    ag = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado")
    if not eh_dono_ou_gestor(ag["usuario_id"], usuario_id, papel):
        raise AcessoNegadoError("Agendamento pertence a outro profissional")
    if ag["status"] != "concluido":
        raise AcaoNaoPermitidaError("Só é possível reabrir agendamentos com status 'concluído'")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o agendamento depois da conferência de cima.
        ag_atual = ag_repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag_atual:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if ag_atual["status"] != "concluido":
            raise AcaoNaoPermitidaError("Só é possível reabrir agendamentos com status 'concluído'")
        repo.limpar_assinaturas_agendamento(agendamento_id, conn)
        antes = dict(ag)
        ag_repo.atualizar_status(agendamento_id, "em_atendimento", conn)
        depois = dict(ag_repo.buscar_agendamento_por_id(agendamento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "agendamentos", agendamento_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def criar_modelo(
    titulo: str, descricao: str, conteudo: str, conn: sqlite3.Connection, usuario_id: int | None = None
) -> int:
    try:
        modelo_v = ModeloCreate(titulo=titulo, descricao=descricao)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        modelo_id = repo.criar_modelo(modelo_v.titulo, modelo_v.descricao, conteudo, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "prontuario_modelos", modelo_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return modelo_id


def atualizar_modelo(
    modelo_id: int,
    titulo: str,
    descricao: str,
    conteudo: str,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    try:
        modelo_v = ModeloUpdate(titulo=titulo, descricao=descricao)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo_atual:  # noqa: BR14 — modelo nunca apagado, só inativado
        raise RegistroNaoEncontradoError("Modelo não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        titulo, descricao = modelo_v.titulo, modelo_v.descricao
        antes = dict(modelo_atual)
        repo.atualizar_modelo(modelo_id, titulo, descricao, conteudo, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "prontuario_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def definir_ativo_modelo(modelo_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    try:
        modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
        if not modelo_atual:
            raise ValueError("Modelo não encontrado")
        if bool(modelo_atual["ativo"]) == ativo:
            conn.commit()
            return dict(modelo_atual)
        antes = dict(modelo_atual)
        repo.definir_ativo_modelo(modelo_id, ativo, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "prontuario_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return depois
