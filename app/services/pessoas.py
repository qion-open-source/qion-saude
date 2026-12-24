import sqlite3
from pathlib import Path

from fastapi import UploadFile
from pydantic import ValidationError

from app.repositories import agendamentos as repo_agendamentos
from app.repositories import atendimento as repo_atendimento
from app.repositories import documentos as repo_documentos
from app.repositories import identity as repo_identity
from app.repositories import mensageria as repo_mensageria
from app.repositories import pessoas as repo
from app.repositories import prontuarios as repo_prontuarios
from app.schemas.pessoas import SEXOS_VALIDOS, UFS_VALIDAS, PessoaCreate, PessoaUpdate
from app.schemas.pessoas import normalizar_telefone as _normalizar_telefone
from app.schemas.pessoas import validar_cpf as _validar_cpf
from app.schemas.pessoas import validar_email as _validar_email
from app.services import arquivos_util, auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services._validacao_utils import conferir_data, mensagem_validacao
from app.services.recusas import AcessoNegadoError
from app.sync.paths_frozen import pasta_quion
from app.utils import calcular_idade
from app.whatsapp import fila_telefone, optin_manager
from app.whatsapp.phone_validator import chave_telefone, is_valido


def _pasta_anexos() -> Path:
    return pasta_quion() / "anexos"


MSG_CADASTRO_ALTERADO = "O cadastro foi alterado enquanto você editava. Abra a tela de novo e tente outra vez."


def normalizar_nome(nome: str) -> str:
    return nome.strip().upper()


def normalizar_endereco(dados: dict) -> dict:
    patch = {}
    for f in ("logradouro", "bairro", "cidade"):
        v = (dados.get(f) or "").strip().upper()
        patch[f] = v or None
    for f in ("cep", "numero", "complemento", "estado"):
        v = (dados.get(f) or "").strip()
        patch[f] = v or None
    # Item 1.117: UF fora da lista virava a mensagem do CPF (CHECK de pessoas.estado).
    if patch["estado"] and patch["estado"] not in UFS_VALIDAS:
        raise ValueError(f"Estado inválido: {patch['estado']}")
    return {**dados, **patch}


def criar_paciente_completo(
    dados_pessoa: dict,
    observacoes: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> int:
    nome = normalizar_nome(dados_pessoa.get("nome_completo", ""))
    if not nome:
        raise ValueError("Nome completo é obrigatório")
    if not dados_pessoa.get("data_nascimento"):
        raise ValueError("Data de nascimento é obrigatória")
    if not dados_pessoa.get("sexo"):
        raise ValueError("Sexo é obrigatório")
    if dados_pessoa["sexo"] not in SEXOS_VALIDOS:
        raise ValueError("Sexo inválido.")
    cpf_raw = dados_pessoa.get("cpf")
    cpf = _validar_cpf(cpf_raw) if cpf_raw else None
    email = _validar_email(dados_pessoa.get("email"))
    telefone = _normalizar_telefone(dados_pessoa.get("telefone"))
    dados_pessoa = normalizar_endereco(
        {**dados_pessoa, "cpf": cpf, "nome_completo": nome, "email": email, "telefone": telefone}
    )
    codigo = dados_pessoa.get("codigo") or None
    conn.execute("BEGIN IMMEDIATE")
    try:
        pessoa_id = repo.criar_pessoa(dados_pessoa, conn)
        auditoria.registrar(
            conn, usuario_id, "CREATE", "pessoas", pessoa_id, depois=dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
        )
        paciente_id = repo.criar_paciente(pessoa_id, observacoes, conn, codigo=codigo)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "pacientes",
            paciente_id,
            depois=dict(repo.buscar_paciente_por_id(paciente_id, conn)),
        )
        if telefone:
            optin_manager.registrar_optin_sync(pessoa_id, telefone, "sistema", None, conn)
            repo_mensageria.vincular_conversa_sem_pessoa(pessoa_id, telefone, conn)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CPF já cadastrado para outra pessoa") from e
    except Exception:
        conn.rollback()
        raise
    return paciente_id


# Item 25.1: o código de senha sai para este telefone; quem o troca pode tomar a conta da pessoa.
def _recusar_troca_do_telefone_de_usuario(
    pessoa_id: int, telefone: str | None, ator_id: int | None, conn: sqlite3.Connection
) -> None:
    if chave_telefone(repo.buscar_telefone_por_pessoa_id(pessoa_id, conn) or "") == chave_telefone(telefone or ""):
        return
    dono = repo_identity.buscar_usuario_por_pessoa_id(pessoa_id, conn)
    if not dono:
        return
    # Item 25.22: o perfil pede a senha atual (item 25.21); fora dele, nem o dono troca o próprio telefone.
    if dono["id"] == ator_id:
        raise AcessoNegadoError(svc_mesclagem.MSG_PROPRIO_TELEFONE)
    ator = repo_identity.buscar_usuario_com_papel_por_id(ator_id, conn) if ator_id else None
    if not ator or ator["papel"] != "administrador":
        raise AcessoNegadoError(
            "Esta pessoa tem acesso ao sistema: o telefone só pode ser trocado por ela mesma, no próprio perfil, "
            "ou pelo administrador."
        )


def atualizar_dados_paciente(
    paciente_id: int,
    dados_pessoa: dict,
    observacoes: str | None,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:
        raise ValueError("Paciente não encontrado")
    # Item 1.117: sem esta conferência, o CHECK de pessoas.sexo virava a mensagem do CPF.
    if dados_pessoa.get("sexo") is not None and dados_pessoa["sexo"] not in SEXOS_VALIDOS:
        raise ValueError("Sexo inválido.")
    cpf_raw = dados_pessoa.get("cpf")
    cpf = _validar_cpf(cpf_raw) if cpf_raw else None
    nome = normalizar_nome(dados_pessoa.get("nome_completo", ""))
    email = _validar_email(dados_pessoa.get("email"))
    telefone = _normalizar_telefone(dados_pessoa.get("telefone"))
    dados_pessoa = normalizar_endereco(
        {**dados_pessoa, "cpf": cpf, "nome_completo": nome, "email": email, "telefone": telefone}
    )
    codigo = dados_pessoa.get("codigo") or None
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mesclado o paciente ou trocado a pessoa depois da leitura de cima.
        svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)
        atual = repo.buscar_paciente_por_id(paciente_id, conn)
        if not atual or atual["pessoa_id"] != paciente["pessoa_id"]:
            raise ValueError(MSG_CADASTRO_ALTERADO)
        paciente = atual
        antes_pessoa = dict(repo.buscar_pessoa_por_id(paciente["pessoa_id"], conn))
        _recusar_troca_do_telefone_de_usuario(paciente["pessoa_id"], telefone, usuario_id, conn)
        repo.atualizar_pessoa(paciente["pessoa_id"], dados_pessoa, conn)
        depois_pessoa = dict(repo.buscar_pessoa_por_id(paciente["pessoa_id"], conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pessoas", paciente["pessoa_id"], antes=antes_pessoa, depois=depois_pessoa
        )
        if telefone:
            repo_mensageria.vincular_conversa_sem_pessoa(paciente["pessoa_id"], telefone, conn)
        optin_manager.registrar_optin_numero_novo(paciente["pessoa_id"], antes_pessoa["telefone"], telefone, conn)
        fila_telefone.levar_pendentes_ao_telefone_novo(
            paciente["pessoa_id"], antes_pessoa["telefone"], telefone, conn, usuario_id
        )
        antes_paciente = dict(paciente)
        repo.atualizar_observacoes_paciente(paciente_id, observacoes, conn, codigo=codigo)
        depois_paciente = dict(repo.buscar_paciente_por_id(paciente_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pacientes", paciente_id, antes=antes_paciente, depois=depois_paciente
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CPF já cadastrado para outra pessoa") from e
    except Exception:
        conn.rollback()
        raise


def criar_pessoa_standalone(dados: dict, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    try:
        pessoa_v = PessoaCreate(**dados)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    dados = normalizar_endereco(
        {
            **dados,
            "nome_completo": pessoa_v.nome_completo,
            "sexo": pessoa_v.sexo,
            "cpf": pessoa_v.cpf,
            "email": pessoa_v.email,
            "telefone": pessoa_v.telefone,
        }
    )
    conn.execute("BEGIN IMMEDIATE")
    try:
        pessoa_id = repo.criar_pessoa(dados, conn)
        auditoria.registrar(
            conn, usuario_id, "CREATE", "pessoas", pessoa_id, depois=dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
        )
        if pessoa_v.telefone:
            optin_manager.registrar_optin_sync(pessoa_id, pessoa_v.telefone, "sistema", None, conn)
            repo_mensageria.vincular_conversa_sem_pessoa(pessoa_id, pessoa_v.telefone, conn)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CPF já cadastrado para outra pessoa") from e
    except Exception:
        conn.rollback()
        raise
    return pessoa_id


def atualizar_pessoa_standalone(
    pessoa_id: int, dados: dict, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:  # noqa: BR14 — pessoa nunca apagada
        raise ValueError("Pessoa não encontrada")
    try:
        pessoa_v = PessoaUpdate(**dados)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    dados = normalizar_endereco(
        {
            **dados,
            "nome_completo": pessoa_v.nome_completo,
            "sexo": pessoa_v.sexo,
            "cpf": pessoa_v.cpf,
            "email": pessoa_v.email,
            "telefone": pessoa_v.telefone,
        }
    )
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 25.2: relido na transação; o telefone de antes decide que mensagens da fila mudam de número.
        antes = dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
        _recusar_troca_do_telefone_de_usuario(pessoa_id, pessoa_v.telefone, usuario_id, conn)
        repo.atualizar_pessoa(pessoa_id, dados, conn)
        depois = dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas", pessoa_id, antes=antes, depois=depois)
        if pessoa_v.telefone:
            repo_mensageria.vincular_conversa_sem_pessoa(pessoa_id, pessoa_v.telefone, conn)
        optin_manager.registrar_optin_numero_novo(pessoa_id, antes["telefone"], pessoa_v.telefone, conn)
        fila_telefone.levar_pendentes_ao_telefone_novo(
            pessoa_id, antes["telefone"], pessoa_v.telefone, conn, usuario_id
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CPF já cadastrado para outra pessoa") from e
    except Exception:
        conn.rollback()
        raise


# Item 3.18: contato salvo na conversa do WhatsApp, sem nascimento e sexo; o consentimento é registrado depois, à parte.
def criar_contato_whatsapp(nome: str, numero: str, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    nome = normalizar_nome(" ".join((nome or "").split()))
    if not nome:
        raise ValueError("Informe o nome do contato.")
    telefone = chave_telefone(numero or "")
    if not is_valido(telefone):
        raise ValueError("Número inválido para salvar o contato.")
    if repo.buscar_id_por_numero(telefone, conn):
        raise ValueError("Este número já está cadastrado. Feche a janela e abra a conversa de novo.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 3.42: outro pedido pode ter salvo este número depois da conferência de cima.
        if repo.buscar_id_por_numero(telefone, conn):
            raise ValueError("Este número já está cadastrado. Feche a janela e abra a conversa de novo.")
        pessoa_id = repo.criar_pessoa({"nome_completo": nome, "telefone": telefone}, conn)
        auditoria.registrar(
            conn, usuario_id, "CREATE", "pessoas", pessoa_id, depois=dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
        )
        repo_mensageria.vincular_conversa_sem_pessoa(pessoa_id, telefone, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return pessoa_id


# Item 3.26: liga o número a uma pessoa já cadastrada, sem consentimento; False = falta confirmar a troca do número.
def vincular_contato_whatsapp(
    pessoa_id: int, numero: str, conn: sqlite3.Connection, usuario_id: int | None = None, substituir: bool = False
) -> bool:
    telefone = chave_telefone(numero or "")
    if not is_valido(telefone):
        raise ValueError("Número inválido para vincular o contato.")
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ValueError("Selecione a pessoa do cadastro.")
    trocar = chave_telefone(pessoa["telefone"] or "") != telefone
    if trocar and pessoa["telefone"] and not substituir:
        return False
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mesclado a pessoa ou trocado o telefone depois da leitura de cima.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        atual = repo.buscar_pessoa_por_id(pessoa_id, conn)
        if not atual or (atual["telefone"] or "") != (pessoa["telefone"] or ""):
            raise ValueError(MSG_CADASTRO_ALTERADO)
        if trocar:
            _recusar_troca_do_telefone_de_usuario(pessoa_id, telefone, usuario_id, conn)
            antes = dict(atual)
            repo.atualizar_telefone(pessoa_id, telefone, conn)
            fila_telefone.levar_pendentes_ao_telefone_novo(pessoa_id, antes["telefone"], telefone, conn, usuario_id)
            depois = dict(repo.buscar_pessoa_por_id(pessoa_id, conn))
            auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas", pessoa_id, antes=antes, depois=depois)
        repo_mensageria.vincular_conversa_sem_pessoa(pessoa_id, telefone, conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return True


def criar_paciente_para_pessoa(
    pessoa_id: int,
    observacoes: str | None,
    conn: sqlite3.Connection,
    codigo: str | None = None,
    usuario_id: int | None = None,
) -> int:
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if not pessoa:
        raise ValueError("Pessoa não encontrada")
    existente = repo.buscar_paciente_por_pessoa_id(pessoa_id, conn)
    if existente:
        raise ValueError("Esta pessoa já possui cadastro de paciente")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mesclado a pessoa ou criado o paciente depois da leitura de cima.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        if not repo.buscar_pessoa_por_id(pessoa_id, conn):
            raise ValueError("Pessoa não encontrada")
        if repo.buscar_paciente_por_pessoa_id(pessoa_id, conn):
            raise ValueError("Esta pessoa já possui cadastro de paciente")
        paciente_id = repo.criar_paciente(pessoa_id, observacoes, conn, codigo=codigo)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "pacientes",
            paciente_id,
            depois=dict(repo.buscar_paciente_por_id(paciente_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return paciente_id


def desativar_paciente(paciente_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:  # noqa: BR14 — paciente nunca apagado, só desativado
        raise ValueError("Paciente não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.desativar_paciente(paciente_id, conn)
        auditoria.registrar(conn, usuario_id, "SOFT_DELETE", "pacientes", paciente_id, antes=dict(paciente))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reativar_paciente(paciente_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:
        raise ValueError("Paciente não encontrado")
    if paciente["ativo"]:
        raise ValueError("Paciente já está ativo")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter reativado o paciente depois da conferência de cima.
        paciente = repo.buscar_paciente_por_id(paciente_id, conn)
        if not paciente:
            raise ValueError("Paciente não encontrado")
        if paciente["ativo"]:
            raise ValueError("Paciente já está ativo")
        antes = dict(paciente)
        repo.reativar_paciente(paciente_id, conn)
        depois = dict(repo.buscar_paciente_por_id(paciente_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pacientes", paciente_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def vincular_responsavel(
    paciente_id: int,
    pessoa_id_resp: int,
    grau: str,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> int:
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:
        raise ValueError("Paciente não encontrado")
    if paciente["pessoa_id"] == pessoa_id_resp:
        raise ValueError("Paciente não pode ser seu próprio responsável")
    graus_validos = {"pai", "mae", "avo", "tutor", "outros"}
    if grau not in graus_validos:
        raise ValueError(f"Grau inválido — use: {', '.join(sorted(graus_validos))}")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a mesclagem também é conferida dentro da transação (o router confere antes).
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id_resp, paciente_id=paciente_id)
        # Primeiro responsável torna-se principal automaticamente; leitura dentro da
        # transação evita race entre duas requisições simultâneas (duplo-clique).
        ja_tem_principal = repo.tem_responsavel_principal(paciente_id, conn)
        vinculo = repo.buscar_vinculo_responsavel(paciente_id, pessoa_id_resp, conn)
        if vinculo is not None and not vinculo["ativo"]:
            # Item 19.168: a regra única do par não tem condição; o vínculo desfeito volta com o grau novo.
            rel_id = vinculo["id"]
            repo.reativar_responsavel(rel_id, grau, not ja_tem_principal, conn)
            depois = dict(repo.buscar_vinculo_responsavel(paciente_id, pessoa_id_resp, conn))
            auditoria.registrar(
                conn, usuario_id, "UPDATE", "paciente_responsaveis", rel_id, antes=dict(vinculo), depois=depois
            )
        else:
            rel_id = repo.adicionar_responsavel(paciente_id, pessoa_id_resp, grau, not ja_tem_principal, conn)
            depois = next((dict(r) for r in repo.listar_responsaveis(paciente_id, conn) if r["id"] == rel_id), None)
            auditoria.registrar(conn, usuario_id, "CREATE", "paciente_responsaveis", rel_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("Este responsável já está vinculado ao paciente") from e
    except Exception:
        conn.rollback()
        raise
    return rel_id


def remover_responsavel(paciente_id: int, rel_id: int, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    if not repo.buscar_paciente_por_id(paciente_id, conn):
        raise ValueError("Paciente não encontrado")
    responsaveis = repo.listar_responsaveis(paciente_id, conn)
    resp_alvo = next((r for r in responsaveis if r["id"] == rel_id), None)
    if resp_alvo is None:
        raise ValueError("Responsável não encontrado neste paciente")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter removido o vínculo ou trocado o principal depois da leitura de cima.
        responsaveis = repo.listar_responsaveis(paciente_id, conn)
        resp_alvo = next((r for r in responsaveis if r["id"] == rel_id), None)
        if resp_alvo is None:
            raise ValueError("Responsável não encontrado neste paciente")
        repo.remover_responsavel(rel_id, conn)
        auditoria.registrar(conn, usuario_id, "SOFT_DELETE", "paciente_responsaveis", rel_id, antes=dict(resp_alvo))
        if resp_alvo["principal"]:
            outros = [r for r in responsaveis if r["id"] != rel_id]
            if outros:
                repo.definir_principal(paciente_id, outros[0]["id"], conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def definir_responsavel_principal(
    paciente_id: int,
    rel_id: int,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    if not repo.buscar_paciente_por_id(paciente_id, conn):
        raise ValueError("Paciente não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = next((dict(r) for r in repo.listar_responsaveis(paciente_id, conn) if r["id"] == rel_id), None)
        if antes is None:
            # Item 1.121: rel_id de outro paciente ou já removido deixava o paciente sem responsável principal.
            raise ValueError("Responsável não encontrado neste paciente")
        repo.definir_principal(paciente_id, rel_id, conn)
        depois = next((dict(r) for r in repo.listar_responsaveis(paciente_id, conn) if r["id"] == rel_id), None)
        auditoria.registrar(conn, usuario_id, "UPDATE", "paciente_responsaveis", rel_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ── Perfil Clínico ────────────────────────────────────────────────────────────


def cabecalho_perfil_clinico(paciente_id: int, conn: sqlite3.Connection) -> dict | None:
    paciente = repo.buscar_paciente_por_id(paciente_id, conn)
    if not paciente:
        return None
    dados = dict(paciente)
    dados["idade"] = calcular_idade(dados["data_nascimento"])
    return dados


def contar_evolucao(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    return repo_prontuarios.contar_evolucao_paciente(paciente_id, busca, data_inicio, data_fim, conn)


def listar_evolucao(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
) -> list[dict]:
    agendamentos = repo_prontuarios.listar_evolucao_paciente(
        paciente_id, busca, data_inicio, data_fim, offset, limit, conn
    )
    resultado = []
    for ag in agendamentos:
        item = dict(ag)
        item["prontuarios"] = [dict(p) for p in repo_prontuarios.listar_por_agendamento(item["agendamento_id"], conn)]
        item["servicos"] = [dict(s) for s in repo_atendimento.listar_servicos_agendamento(item["agendamento_id"], conn)]
        resultado.append(item)
    return resultado


def contar_agendamentos_paciente(
    paciente_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
) -> int:
    return repo_agendamentos.contar_por_paciente(
        paciente_id, conn, busca, status_list, data_inicio, data_fim, status_tocado
    )


def listar_agendamentos_paciente(
    paciente_id: int,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
) -> list[dict]:
    return [
        dict(a)
        for a in repo_agendamentos.listar_por_paciente(
            paciente_id, offset, limit, conn, busca, status_list, data_inicio, data_fim, status_tocado
        )
    ]


def contar_documentos_paciente(
    pessoa_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
) -> int:
    return repo_documentos.contar_documentos(
        conn,
        q=busca,
        status=status_list,
        data_inicio=data_inicio,
        data_fim=data_fim,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
    )


def listar_documentos_paciente(
    pessoa_id: int,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    status_list: list[str] | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    status_tocado: bool = False,
) -> list[dict]:
    rows = repo_documentos.listar_documentos_paginado(
        conn,
        q=busca,
        status=status_list,
        data_inicio=data_inicio,
        data_fim=data_fim,
        offset=offset,
        limit=limit,
        pessoa_id=pessoa_id,
        status_tocado=status_tocado,
    )
    return [dict(d) for d in rows]


def contar_mensagens_paciente(
    pessoa_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> int:
    return repo_mensageria.contar_fila(busca, ["enviado"], data_inicio, data_fim, conn, pessoa_id=pessoa_id)


def listar_mensagens_paciente(
    pessoa_id: int,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> list[dict]:
    rows = repo_mensageria.listar_fila_paginada(
        busca, ["enviado"], data_inicio, data_fim, offset, limit, conn, pessoa_id=pessoa_id
    )
    return [dict(m) for m in rows]


def contar_arquivos_paciente(
    paciente_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> int:
    return repo_atendimento.contar_arquivos_por_paciente(paciente_id, busca, data_inicio, data_fim, conn)


def listar_arquivos_paciente(
    paciente_id: int,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
) -> list[dict]:
    rows = repo_atendimento.listar_arquivos_por_paciente(paciente_id, busca, data_inicio, data_fim, offset, limit, conn)
    return [dict(a) for a in rows]


def contar_galeria_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    conn: sqlite3.Connection,
) -> int:
    return repo_atendimento.contar_galeria_por_paciente(paciente_id, busca, data_inicio, data_fim, conn)


def listar_galeria_paciente(
    paciente_id: int,
    busca: str | None,
    data_inicio: str | None,
    data_fim: str | None,
    offset: int,
    limit: int,
    conn: sqlite3.Connection,
) -> list[dict]:
    rows = repo_atendimento.listar_galeria_por_paciente(paciente_id, busca, data_inicio, data_fim, offset, limit, conn)
    servicos_por_agendamento: dict[int, list[dict]] = {}
    resultado = []
    for row in rows:
        item = dict(row)
        ag_id = item["agendamento_id"]
        if ag_id is None:
            item["servicos"] = []
        else:
            if ag_id not in servicos_por_agendamento:
                servicos_por_agendamento[ag_id] = [
                    dict(s) for s in repo_atendimento.listar_servicos_agendamento(ag_id, conn)
                ]
            item["servicos"] = servicos_por_agendamento[ag_id]
        resultado.append(item)
    return resultado


async def salvar_anexos_paciente(
    paciente_id: int,
    usuario_id: int,
    data_aquisicao: str,
    arquivos: list[UploadFile],
    conn: sqlite3.Connection,
) -> list[dict]:
    conferir_data(data_aquisicao, "data de aquisição")
    pasta_paciente = _pasta_anexos() / str(paciente_id)
    inseridos = []
    for arquivo in arquivos:
        conteudo = await arquivo.read()
        mime = arquivos_util.resolver_mime(arquivo.content_type or "", arquivo.filename or "")
        salvo = arquivos_util.salvar_bytes(conteudo, mime, arquivo.filename or "", pasta_paciente)
        dados = {
            "paciente_id": paciente_id,
            "data_aquisicao": data_aquisicao,
            "criado_por": usuario_id,
            "nome_arquivo_original": arquivo.filename or salvo["nome_arquivo_armazenado"],
            **salvo,
        }
        try:
            conn.execute("BEGIN IMMEDIATE")
            # Item 1.30: o paciente foi conferido antes de gravar o arquivo; outro pedido pode tê-lo mesclado.
            svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)
            if not repo.buscar_paciente_por_id(paciente_id, conn):
                raise ValueError("Paciente não encontrado")
            anexo_id = repo.inserir_anexo_paciente(dados, conn)
            auditoria.registrar(
                conn, usuario_id, "CREATE", "paciente_anexos", anexo_id, depois={**dados, "id": anexo_id}
            )
            conn.commit()
        except Exception:
            conn.rollback()
            Path(dados["caminho_arquivo"]).unlink(missing_ok=True)
            if dados["caminho_preview"]:
                Path(dados["caminho_preview"]).unlink(missing_ok=True)
            raise
        inseridos.append({**dados, "id": anexo_id})
    return inseridos


def excluir_anexo_paciente(
    paciente_id: int,
    anexo_id: int,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> None:
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
    if not anexo or anexo["paciente_id"] != paciente_id:
        raise ValueError("Anexo não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter excluído o anexo depois da conferência de cima.
        anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
        if not anexo or anexo["paciente_id"] != paciente_id:
            raise ValueError("Anexo não encontrado")
        repo.remover_anexo_paciente(anexo_id, conn)
        auditoria.registrar(conn, ator_usuario_id, "DELETE", "paciente_anexos", anexo_id, antes=dict(anexo))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    Path(anexo["caminho_arquivo"]).unlink(missing_ok=True)
    if anexo["caminho_preview"]:
        Path(anexo["caminho_preview"]).unlink(missing_ok=True)


def editar_data_aquisicao_paciente(
    paciente_id: int,
    anexo_id: int,
    data_aquisicao: str,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> None:
    conferir_data(data_aquisicao, "data de aquisição")
    anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
    if not anexo or anexo["paciente_id"] != paciente_id:
        raise ValueError("Anexo não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter excluído o anexo depois da conferência de cima.
        anexo = repo.buscar_anexo_paciente_por_id(anexo_id, conn)
        if not anexo or anexo["paciente_id"] != paciente_id:
            raise ValueError("Anexo não encontrado")
        repo.atualizar_data_aquisicao_anexo_paciente(anexo_id, data_aquisicao, conn)
        depois = dict(anexo)
        depois["data_aquisicao"] = data_aquisicao
        auditoria.registrar(
            conn, ator_usuario_id, "UPDATE", "paciente_anexos", anexo_id, antes=dict(anexo), depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
