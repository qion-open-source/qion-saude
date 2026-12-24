import logging
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

import bcrypt
from pydantic import ValidationError

from app.repositories import email_config as repo_email
from app.repositories import identity as repo
from app.repositories import mensageria as repo_msg
from app.repositories import pagamentos as repo_pagamentos
from app.repositories import pessoas as repo_pessoas
from app.repositories import pessoas_juridicas as repo_pj
from app.repositories import whatsapp_config as repo_whatsapp
from app.schemas.identity_usuarios import ConviteCreate, TornarUsuarioCreate
from app.schemas.pessoas import normalizar_telefone, validar_cpf
from app.services import auditoria
from app.services._validacao_utils import mensagem_validacao
from app.services.identity import MSG_CODIGO_PARA_ADMINISTRADOR, solicitar_codigo_com_canal
from app.services.recusas import AcaoNaoPermitidaError, RegistroNaoEncontradoError
from app.settings import settings
from app.whatsapp import optin_manager
from app.whatsapp.finalidades import montar_componentes_finalidade
from app.whatsapp.phone_validator import normalizar_e164

logger = logging.getLogger(__name__)

_CONVITE_TTL_DIAS = 7
_PAPEIS_CONVITE = frozenset({"profissional", "colaborador"})


def contar(conn: sqlite3.Connection, busca: str | None = None) -> int:
    return repo.contar_usuarios(conn, busca=busca)


def listar(conn: sqlite3.Connection, busca: str | None = None, offset: int = 0, limit: int = 10) -> list[dict]:
    return [dict(r) for r in repo.listar_usuarios(conn, busca=busca, offset=offset, limit=limit)]


def listar_convites_pendentes(conn: sqlite3.Connection) -> list[dict]:
    return [dict(c) for c in repo.listar_convites_pendentes(conn)]


def template_convite_disponivel(conn: sqlite3.Connection) -> bool:
    return repo_msg.buscar_template_por_finalidade("enviar_convite", conn) is not None


# Item 3.42: convite pendente que ainda vale; o expirado não impede um novo.
def _tem_convite_pendente_valido(email: str, conn: sqlite3.Connection) -> bool:
    convite = repo.buscar_convite_pendente_por_email(email, conn)
    if not convite:
        return False
    try:
        _validar_convite_utilizavel(convite)
    except ValueError:
        return False
    return True


def convidar(
    email: str,
    papel: str,
    criado_por: int,
    conn: sqlite3.Connection,
    telefone: str | None = None,
    pessoa_id: int | None = None,
) -> str:
    try:
        dados = ConviteCreate(email=email, telefone=telefone)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    email = dados.email
    telefone = dados.telefone
    if papel not in _PAPEIS_CONVITE:
        raise ValueError("Papel do convite deve ser 'profissional' ou 'colaborador'.")
    if repo.buscar_usuario_por_email(email, conn):
        raise ValueError("Já existe um usuário cadastrado com este e-mail.")
    if pessoa_id is not None:
        pessoa = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn)
        if not pessoa or not pessoa["ativo"]:
            raise ValueError("Cadastro não encontrado.")
        if repo.buscar_usuario_por_pessoa_id(pessoa_id, conn):
            raise ValueError("Esta pessoa já tem acesso ao sistema.")
    if _tem_convite_pendente_valido(email, conn):
        raise ValueError("Já existe um convite pendente para este e-mail.")
    token = secrets.token_urlsafe(32)
    expira_em = (datetime.now(UTC) + timedelta(days=_CONVITE_TTL_DIAS)).isoformat()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 3.42: outro pedido pode ter criado um convite para este e-mail depois da conferência de cima.
        if _tem_convite_pendente_valido(email, conn):
            raise ValueError("Já existe um convite pendente para este e-mail.")
        # Item 1.16: outro pedido pode ter criado o usuário ou mudado a pessoa depois da conferência de cima.
        if repo.buscar_usuario_por_email(email, conn):
            raise ValueError("Já existe um usuário cadastrado com este e-mail.")
        if pessoa_id is not None:
            pessoa_atual = repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn)
            if not pessoa_atual or not pessoa_atual["ativo"]:
                raise ValueError("Cadastro não encontrado.")
            if repo.buscar_usuario_por_pessoa_id(pessoa_id, conn):
                raise ValueError("Esta pessoa já tem acesso ao sistema.")
        convite_id = repo.criar_convite(token, email, papel, telefone, criado_por, expira_em, conn, pessoa_id=pessoa_id)
        convite = repo.buscar_convite_por_id(convite_id, conn)
        auditoria.registrar(conn, criado_por, "CREATE", "convites_usuario", convite_id, depois=dict(convite))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return token


def revogar_convite(convite_id: int, ator_usuario_id: int, conn: sqlite3.Connection) -> None:
    convite = repo.buscar_convite_por_id(convite_id, conn)
    if not convite:
        raise ValueError("Convite não encontrado.")
    if convite["usado_em"]:
        raise ValueError("Convite já foi utilizado.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter usado o convite depois da conferência de cima.
        if repo.buscar_convite_por_id(convite_id, conn)["usado_em"]:
            raise ValueError("Convite já foi utilizado.")
        antes = dict(convite)
        repo.revogar_convite(convite_id, conn)
        depois = dict(repo.buscar_convite_por_id(convite_id, conn))
        auditoria.registrar(conn, ator_usuario_id, "UPDATE", "convites_usuario", convite_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _validar_convite_utilizavel(convite) -> None:
    if not convite:
        raise ValueError("Convite inválido.")
    if convite["usado_em"]:
        raise ValueError("Este convite já foi utilizado.")
    if convite["revogado_em"]:
        raise ValueError("Este convite foi revogado.")
    expira_em = datetime.fromisoformat(convite["expira_em"])
    if expira_em.tzinfo is None:
        expira_em = expira_em.replace(tzinfo=UTC)
    if datetime.now(UTC) > expira_em:
        raise ValueError("Este convite expirou.")


def enviar_convite_whatsapp(convite_id: int, ator_usuario_id: int, conn: sqlite3.Connection) -> None:
    convite = repo.buscar_convite_por_id(convite_id, conn)
    if not convite:
        raise RegistroNaoEncontradoError("Convite não encontrado.")
    _validar_convite_utilizavel(convite)
    if not convite["telefone"]:
        raise ValueError("Convite sem telefone cadastrado.")
    tpl = repo_msg.buscar_template_por_finalidade("enviar_convite", conn)
    if tpl is None:
        raise ValueError("Nenhum modelo aprovado vinculado à finalidade de convite.")
    try:
        numero = normalizar_e164(convite["telefone"])
    except ValueError:
        raise ValueError("Telefone do convite é inválido.") from None
    if not settings.public_base_url:
        raise ValueError("QUION_PUBLIC_BASE_URL não configurado — necessário para o link do convite.")
    botao_url = f"{settings.public_base_url}/identity/aceitar-convite/{convite['token']}"
    componentes = montar_componentes_finalidade(tpl["componentes"], [convite["email"]], botao_url=botao_url)
    dados = {
        "pessoa_id": None,
        "corpo": "",
        "tipo": "template",
        "template_nome": tpl["nome"],
        "template_params": {"idioma": tpl["idioma"] or "pt_BR", "componentes": componentes},
        "numero_destino": numero,
        "finalidade": "enviar_convite",
    }
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter usado ou revogado o convite depois da conferência de cima.
        _validar_convite_utilizavel(repo.buscar_convite_por_id(convite_id, conn))
        # Item 1.16: outro pedido pode ter desvinculado ou trocado o modelo do convite depois da conferência.
        atual_tpl = repo_msg.buscar_template_por_finalidade("enviar_convite", conn)
        if atual_tpl is None or atual_tpl["id"] != tpl["id"]:
            raise ValueError("O modelo de mensagem do convite mudou. Tente enviar de novo.")
        msg_id = repo_msg.enfileirar(dados, ator_usuario_id, conn)
        auditoria.registrar(
            conn,
            ator_usuario_id,
            "UPDATE",
            "convites_usuario",
            convite_id,
            depois={"envio_whatsapp": "enviar_convite", "mensagem_fila_id": msg_id},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def buscar_convite_valido(token: str, conn: sqlite3.Connection) -> dict:
    convite = repo.buscar_convite_por_token(token, conn)
    _validar_convite_utilizavel(convite)
    return dict(convite)


# Item 3.3: liga o acesso à pessoa escolhida por quem convidou; dentro da transação do aceite, sem trocar o nome.
def _criar_usuario_na_pessoa_do_convite(
    convite, cpf: str, telefone: str | None, senha_hash: str, conn: sqlite3.Connection
) -> int:
    pessoa_id = convite["pessoa_id"]
    antes = dict(repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn))
    if repo.buscar_usuario_por_pessoa_id(pessoa_id, conn):
        raise ValueError("Este cadastro já tem acesso ao sistema. Entre em contato com o administrador da clínica.")
    if antes["cpf"] and antes["cpf"] != cpf:
        raise ValueError(
            "O CPF informado não confere com o cadastro da clínica. Entre em contato com o administrador da clínica."
        )
    repo_pessoas.completar_campos_vazios(pessoa_id, cpf, telefone, convite["email"], conn)
    depois = dict(repo_pessoas.buscar_pessoa_por_id(pessoa_id, conn))
    if any(antes[campo] != depois[campo] for campo in ("cpf", "telefone", "email")):
        auditoria.registrar(conn, None, "UPDATE", "pessoas", pessoa_id, antes=antes, depois=depois)
    usuario_id = repo.criar_usuario_para_pessoa(pessoa_id, convite["email"], senha_hash, convite["papel"], conn)
    # A função nasce com troca de senha obrigatória ("Tornar usuário"); aqui a senha é a que a pessoa acabou de criar.
    repo.marcar_requer_troca_senha(usuario_id, 0, conn)
    return usuario_id


def aceitar_convite(
    token: str,
    cpf: str,
    nome_completo: str,
    telefone: str,
    senha: str,
    conn: sqlite3.Connection,
) -> int:
    convite = repo.buscar_convite_por_token(token, conn)
    _validar_convite_utilizavel(convite)
    cpf = validar_cpf(cpf)
    telefone = normalizar_telefone(telefone)
    if len(senha) < 8:
        raise ValueError("Senha deve ter pelo menos 8 caracteres.")
    nome_completo = nome_completo.strip().upper()
    senha_hash = bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter usado ou revogado o convite depois da conferência de cima.
        convite = repo.buscar_convite_por_id(convite["id"], conn)
        _validar_convite_utilizavel(convite)
        # E o aceite segue com o convite relido: a mesclagem pode ter movido o convite para outro cadastro.
        if convite["pessoa_id"]:
            usuario_id = _criar_usuario_na_pessoa_do_convite(convite, cpf, telefone, senha_hash, conn)
        else:
            usuario_id = repo.criar_pessoa_e_usuario_com_papel(
                cpf, nome_completo, convite["email"], telefone, senha_hash, convite["papel"], conn
            )
        usuario_criado = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if telefone:
            optin_manager.registrar_optin_sync(usuario_criado["pessoa_id"], telefone, "sistema", None, conn)
            repo_msg.vincular_conversa_sem_pessoa(usuario_criado["pessoa_id"], telefone, conn)
        auditoria.registrar(conn, None, "CREATE", "usuarios", usuario_id, depois=dict(usuario_criado))
        antes_convite = dict(convite)
        repo.marcar_convite_usado(convite["id"], usuario_id, conn)
        depois_convite = dict(repo.buscar_convite_por_id(convite["id"], conn))
        auditoria.registrar(
            conn, None, "UPDATE", "convites_usuario", convite["id"], antes=antes_convite, depois=depois_convite
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        if "pessoas.cpf" in str(e):
            raise ValueError(
                "Já existe uma pessoa cadastrada com este CPF. Entre em contato com o administrador da clínica."
            ) from e
        if "usuarios.email" in str(e):
            raise ValueError(
                "Já existe um usuário cadastrado com este e-mail. Entre em contato com o administrador da clínica."
            ) from e
        raise ValueError(
            "Não foi possível concluir o cadastro. Entre em contato com o administrador da clínica."
        ) from e
    except Exception:
        conn.rollback()
        raise
    return usuario_id


def ativar(usuario_id: int, ator_usuario_id: int, conn: sqlite3.Connection) -> None:
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:  # noqa: BR14 — usuário nunca apagado, só desativado
        raise ValueError("Usuário não encontrado.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(usuario)
        repo.ativar_usuario(usuario_id, conn)
        depois = dict(repo.buscar_usuario_com_papel_por_id(usuario_id, conn))
        auditoria.registrar(conn, ator_usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def desativar(usuario_id: int, ator_usuario_id: int, conn: sqlite3.Connection) -> None:
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ValueError("Usuário não encontrado.")
    if usuario["papel"] == "administrador":
        raise ValueError("O administrador precisa transferir o papel antes de ser desativado.")
    if usuario_id == ator_usuario_id:
        raise ValueError("Você não pode desativar a própria conta.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter passado o papel de administrador depois da conferência de cima.
        if repo.buscar_usuario_com_papel_por_id(usuario_id, conn)["papel"] == "administrador":
            raise ValueError("O administrador precisa transferir o papel antes de ser desativado.")
        antes = dict(usuario)
        repo.desativar_usuario(usuario_id, conn)
        auditoria.registrar(conn, ator_usuario_id, "SOFT_DELETE", "usuarios", usuario_id, antes=antes)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _conflitos_da_transferencia(atual_id: int, alvo_id: int, conn: sqlite3.Connection) -> list[str]:
    # Item 19.169: o que o destino já tem de seu não é desligado em silêncio; com os dois lados preenchidos, nada muda.
    conflitos = []
    if repo_whatsapp.buscar_por_usuario(atual_id, conn) and repo_whatsapp.buscar_por_usuario(alvo_id, conn):
        conflitos.append("configuração de WhatsApp")
    if repo_email.buscar_config_por_usuario(atual_id, conn) and repo_email.buscar_config_por_usuario(alvo_id, conn):
        conflitos.append("configuração de e-mail")
    credencial_atual = repo_pagamentos.buscar_credencial_ativa(atual_id, "pj", conn)
    if credencial_atual and repo_pagamentos.buscar_credencial_ativa(alvo_id, "pj", conn):
        conflitos.append("credencial de pagamento de empresa ativa")
    return conflitos


def _passar_o_que_e_do_administrador(atual_id: int, alvo_id: int, conn: sqlite3.Connection) -> None:
    # Item 19.169 (decisão de 18/12/2026): empresas, empresa ativa, e-mail e credenciais de empresa vão com o papel,
    # como o WhatsApp; as credenciais de pessoa física são pessoais e ficam com o dono.
    dono = {"antes": {"usuario_id": atual_id}, "depois": {"usuario_id": alvo_id}}
    config_whatsapp = repo_whatsapp.buscar_por_usuario(atual_id, conn)
    if config_whatsapp:
        auditoria.registrar(conn, atual_id, "UPDATE", "usuario_whatsapp_config", config_whatsapp["id"], **dono)
        repo_whatsapp.transferir_para_usuario(atual_id, alvo_id, conn)
    for pj_id in repo_pj.listar_ids_por_usuario(atual_id, conn):
        auditoria.registrar(conn, atual_id, "UPDATE", "pessoas_juridicas", pj_id, **dono)
    repo_pj.transferir_para_usuario(atual_id, alvo_id, conn)
    pj_ativa_id = repo.buscar_pj_ativa_id(atual_id, conn)
    if pj_ativa_id is not None:
        repo_pj.vincular(pj_ativa_id, alvo_id, conn)
        repo_pj.desvincular(atual_id, conn)
    config_email = repo_email.buscar_config_por_usuario(atual_id, conn)
    if config_email:
        auditoria.registrar(conn, atual_id, "UPDATE", "usuario_email_config", config_email["id"], **dono)
        repo_email.transferir_para_usuario(atual_id, alvo_id, conn)
    for credencial_id in repo_pagamentos.listar_ids_credenciais_pj(atual_id, conn):
        auditoria.registrar(conn, atual_id, "UPDATE", "pagamento_credenciais", credencial_id, **dono)
    repo_pagamentos.transferir_credenciais_pj(atual_id, alvo_id, conn)


def transferir_administrador(atual_id: int, alvo_id: int, conn: sqlite3.Connection) -> None:
    if atual_id == alvo_id:
        raise ValueError("Selecione um usuário diferente para transferir o papel de administrador.")
    atual = repo.buscar_usuario_com_papel_por_id(atual_id, conn)
    alvo = repo.buscar_usuario_com_papel_por_id(alvo_id, conn)
    if not atual or atual["papel"] != "administrador":
        raise ValueError("Apenas o administrador atual pode transferir o papel.")
    if not alvo:
        raise ValueError("Usuário de destino não encontrado.")
    if not alvo["ativo"]:
        raise ValueError("Usuário de destino está inativo.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o papel ou desativado o destino depois da conferência de cima.
        if repo.buscar_usuario_com_papel_por_id(atual_id, conn)["papel"] != "administrador":
            raise ValueError("Apenas o administrador atual pode transferir o papel.")
        if not repo.buscar_usuario_com_papel_por_id(alvo_id, conn)["ativo"]:
            raise ValueError("Usuário de destino está inativo.")
        conflitos = _conflitos_da_transferencia(atual_id, alvo_id, conn)
        if conflitos:
            lista = ", ".join(conflitos[:-1]) + " e " + conflitos[-1] if len(conflitos) > 1 else conflitos[0]
            raise ValueError(
                f"O usuário de destino já tem {lista}. "
                "A transferência foi recusada e nada foi alterado; fale com o suporte para resolver antes."
            )
        antes_atual = dict(atual) | {"pj_ativa_id": repo.buscar_pj_ativa_id(atual_id, conn)}
        antes_alvo = dict(alvo) | {"pj_ativa_id": repo.buscar_pj_ativa_id(alvo_id, conn)}
        repo.transferir_administrador(atual_id, alvo_id, conn)
        _passar_o_que_e_do_administrador(atual_id, alvo_id, conn)
        depois_atual = dict(repo.buscar_usuario_com_papel_por_id(atual_id, conn))
        depois_atual["pj_ativa_id"] = repo.buscar_pj_ativa_id(atual_id, conn)
        depois_alvo = dict(repo.buscar_usuario_com_papel_por_id(alvo_id, conn))
        depois_alvo["pj_ativa_id"] = repo.buscar_pj_ativa_id(alvo_id, conn)
        auditoria.registrar(conn, atual_id, "UPDATE", "usuarios", atual_id, antes=antes_atual, depois=depois_atual)
        auditoria.registrar(conn, atual_id, "UPDATE", "usuarios", alvo_id, antes=antes_alvo, depois=depois_alvo)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def alterar_papel(usuario_id: int, novo_papel: str, ator_usuario_id: int, conn: sqlite3.Connection) -> None:
    if novo_papel not in _PAPEIS_CONVITE:
        raise ValueError("Papel inválido. Escolha profissional ou colaborador.")
    ator = repo.buscar_usuario_com_papel_por_id(ator_usuario_id, conn)
    if not ator or ator["papel"] != "administrador":
        raise ValueError("Apenas o administrador pode trocar o papel de um usuário.")
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise ValueError("Usuário não encontrado.")
    if usuario["papel"] == "administrador":
        raise ValueError("O papel do administrador só muda pela transferência de administrador.")
    if not usuario["ativo"]:
        raise ValueError("Usuário inativo — reative antes de trocar o papel.")
    if usuario["papel"] == novo_papel:
        raise ValueError("O usuário já tem esse papel.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado os papéis ou desativado o usuário depois da conferência de cima.
        if repo.buscar_usuario_com_papel_por_id(ator_usuario_id, conn)["papel"] != "administrador":
            raise ValueError("Apenas o administrador pode trocar o papel de um usuário.")
        usuario_agora = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if usuario_agora["papel"] == "administrador":
            raise ValueError("O papel do administrador só muda pela transferência de administrador.")
        if not usuario_agora["ativo"]:
            raise ValueError("Usuário inativo — reative antes de trocar o papel.")
        if usuario_agora["papel"] == novo_papel:
            raise ValueError("O usuário já tem esse papel.")
        antes = dict(usuario)
        repo.alterar_papel(usuario_id, novo_papel, conn)
        depois = dict(repo.buscar_usuario_com_papel_por_id(usuario_id, conn))
        auditoria.registrar(conn, ator_usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def criar_usuario_para_pessoa(
    pessoa_id: int, email: str, papel: str, ator_usuario_id: int, conn: sqlite3.Connection
) -> tuple[int, str]:
    try:
        email = TornarUsuarioCreate(email=email).email
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    if papel not in _PAPEIS_CONVITE:
        raise ValueError("Papel deve ser 'profissional' ou 'colaborador'.")
    if repo.buscar_usuario_por_pessoa_id(pessoa_id, conn):
        raise AcaoNaoPermitidaError("Esta pessoa já é um usuário do sistema.")
    if repo.buscar_usuario_por_email(email, conn):
        raise ValueError("Já existe um usuário cadastrado com este e-mail.")
    # Sem senha real: o usuário só define a senha depois de provar posse do
    # código de verificação enviado por WhatsApp ou e-mail (2º passo, fora deste fluxo).
    senha_hash = repo.hash_bcrypt_inutilizavel()
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 3.11: outro pedido pode ter ligado um usuário a esta pessoa depois da conferência de cima.
        if repo.buscar_usuario_por_pessoa_id(pessoa_id, conn):
            raise AcaoNaoPermitidaError("Esta pessoa já é um usuário do sistema.")
        usuario_id = repo.criar_usuario_para_pessoa(pessoa_id, email, senha_hash, papel, conn)
        depois = dict(repo.buscar_usuario_com_papel_por_id(usuario_id, conn))
        auditoria.registrar(conn, ator_usuario_id, "CREATE", "usuarios", usuario_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        if "usuarios.email" in str(e):
            raise ValueError("Já existe um usuário cadastrado com este e-mail.") from e
        raise ValueError("Não foi possível concluir o cadastro.") from e
    except Exception:
        conn.rollback()
        raise
    canal = ""
    try:
        _token, canal = await solicitar_codigo_com_canal(usuario_id, "enviar_nova_senha", conn)
    except Exception as exc:
        logger.warning(
            "criar_usuario_para_pessoa: falha ao enviar código de verificação para usuário %s: %s",
            usuario_id,
            type(exc).__name__,
        )
    return usuario_id, canal


async def enviar_codigo_verificacao_admin(usuario_id: int, ator_usuario_id: int, conn: sqlite3.Connection) -> str:
    usuario = repo.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario:
        raise RegistroNaoEncontradoError("Usuário não encontrado.")
    if usuario["papel"] == "administrador":
        raise ValueError(MSG_CODIGO_PARA_ADMINISTRADOR)
    if not usuario["ativo"]:
        raise ValueError("Usuário está inativo.")
    _token, canal = await solicitar_codigo_com_canal(usuario_id, "enviar_nova_senha", conn, recusar_administrador=True)
    return canal
