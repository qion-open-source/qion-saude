import json
import re
import sqlite3

from app.repositories import identity as repo_identity
from app.repositories import pessoas_mesclagem as repo
from app.services import auditoria
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.whatsapp import fila_telefone
from app.whatsapp.phone_validator import chave_telefone

LADOS = ("mantida", "absorvida")
CAMPOS_ENDERECO = ("cep", "logradouro", "numero", "complemento", "bairro", "cidade", "estado", "pais")
CAMPOS_ESCOLHA = ("nome_completo", "data_nascimento", "sexo", "email", "telefone", "endereco")
CAMPOS_SEM_ESCOLHA = ("idioma", "logomarca_foto")

MSG_ESCOLHA_INVALIDA = "Escolha de campo inválida."
MSG_VINCULO_QUEBRADO = "A mesclagem deixaria um vínculo sem cadastro. Nada foi alterado."
MSG_MESMO_CADASTRO = "Escolha dois cadastros diferentes."
MSG_NAO_ENCONTRADO = "Cadastro não encontrado."
MSG_JA_MESCLADO = "Este cadastro já foi mesclado em outro."
MSG_DOIS_USUARIOS = "Os dois cadastros têm acesso ao sistema. Não é possível mesclar."
MSG_CPFS_DIFERENTES = "Os dois cadastros têm CPFs diferentes: são pessoas diferentes."
MSG_CADASTRO_MESCLADO = "O cadastro escolhido foi mesclado com outro. Escolha de novo."
MSG_PROPRIO_TELEFONE = (
    "O seu telefone só pode ser trocado no seu perfil (Configurações, Editar perfil), que pede a senha atual."
)

_LIGADOS_A_PESSOA = {
    "usuarios": ("usuarios", "pessoa_id"),
    "pacientes": ("pacientes", "pessoa_id"),
    "responsabilidades": ("paciente_responsaveis", "pessoa_id"),
    "documentos": ("documentos", "pessoa_id"),
    "mensagem_fila": ("mensagem_fila", "pessoa_id"),
    "transacoes_financeiras": ("transacoes_financeiras", "pessoa_id"),
    "wapp_optin": ("wapp_optin", "pessoa_id"),
    "wapp_mensagens_recebidas": ("wapp_mensagens_recebidas", "pessoa_id"),
    "wapp_audit_log": ("wapp_audit_log", "pessoa_id"),
    "convites_usuario": ("convites_usuario", "pessoa_id"),
}
_LIGADOS_A_PACIENTE = {
    "agendamentos": ("agendamentos", "paciente_id"),
    "prontuarios": ("prontuarios", "paciente_id"),
    "paciente_anexos": ("paciente_anexos", "paciente_id"),
    "responsaveis": ("paciente_responsaveis", "paciente_id"),
}

# Marcas de "Não é duplicidade" do cadastro que sai são apagadas, não movidas: o par deixa de existir.
# O id do cliente no gateway também (item 22.4): só vale na conta do emissor e o P2 o acha de novo pelo CPF.
_DESCARTADOS_NA_MESCLAGEM = frozenset(
    {
        ("pessoas_nao_duplicadas", "pessoa_a_id"),
        ("pessoas_nao_duplicadas", "pessoa_b_id"),
        ("pessoa_gateway_clientes", "pessoa_id"),
    }
)

VINCULOS_PESSOA = frozenset(_LIGADOS_A_PESSOA.values()) | _DESCARTADOS_NA_MESCLAGEM
VINCULOS_PACIENTE = frozenset(_LIGADOS_A_PACIENTE.values())

_ROTULOS_CONTAGEM = {
    "usuarios": ("acesso ao sistema", "acessos ao sistema"),
    "pacientes": ("cadastro de paciente", "cadastros de paciente"),
    "agendamentos": ("agendamento", "agendamentos"),
    "prontuarios": ("ficha de atendimento", "fichas de atendimento"),
    "paciente_anexos": ("anexo", "anexos"),
    "responsaveis": ("responsável do paciente", "responsáveis do paciente"),
    "responsabilidades": ("vínculo como responsável", "vínculos como responsável"),
    "documentos": ("documento", "documentos"),
    "mensagem_fila": ("mensagem na fila", "mensagens na fila"),
    "transacoes_financeiras": ("lançamento financeiro", "lançamentos financeiros"),
    "wapp_optin": ("consentimento de WhatsApp", "consentimentos de WhatsApp"),
    "wapp_mensagens_recebidas": ("mensagem recebida", "mensagens recebidas"),
    "wapp_audit_log": ("registro do histórico do WhatsApp", "registros do histórico do WhatsApp"),
    "convites_usuario": ("convite de acesso", "convites de acesso"),
}


def resumir(contagens: dict) -> list[str]:
    return [
        f"{contagens[chave]} {singular if contagens[chave] == 1 else plural}"
        for chave, (singular, plural) in _ROTULOS_CONTAGEM.items()
        if contagens.get(chave)
    ]


# Item 3.20: o resumo da tela vem do registro da mesclagem, nunca dos números da URL.
def resumo_da_mesclagem(absorvida_id: int, mantida_id: int, conn: sqlite3.Connection) -> list[str] | None:
    marca = repo.buscar_marca_da_mesclagem(absorvida_id, conn)
    if not marca or marca.get("mesclada_em_id") != mantida_id:
        return None
    return resumir(json.loads(marca.get("contagens") or "{}"))


# Item 3.26: id que veio no formulário e aponta para o cadastro que saiu da mesclagem.
def recusar_cadastro_mesclado(
    conn: sqlite3.Connection, pessoa_id: int | None = None, paciente_id: int | None = None
) -> None:
    if pessoa_id and repo.buscar_destino_da_pessoa(pessoa_id, conn):
        raise ValueError(MSG_CADASTRO_MESCLADO)
    if paciente_id and repo.buscar_destino_do_paciente(paciente_id, conn):
        raise ValueError(MSG_CADASTRO_MESCLADO)


def _bloqueios(mantida_id: int, absorvida_id: int, conn: sqlite3.Connection) -> list[str]:
    if mantida_id == absorvida_id:
        return [MSG_MESMO_CADASTRO]
    mantida = repo.buscar_pessoa_completa(mantida_id, conn)
    absorvida = repo.buscar_pessoa_completa(absorvida_id, conn)
    if not mantida or not absorvida:
        return [MSG_NAO_ENCONTRADO]
    if mantida["mesclada_em_id"] or absorvida["mesclada_em_id"]:
        return [MSG_JA_MESCLADO]
    bloqueios = []
    if repo_identity.buscar_usuario_por_pessoa_id(mantida_id, conn) and repo_identity.buscar_usuario_por_pessoa_id(
        absorvida_id, conn
    ):
        bloqueios.append(MSG_DOIS_USUARIOS)
    cpfs = {re.sub(r"\D", "", p["cpf"] or "") for p in (mantida, absorvida)}
    if "" not in cpfs and len(cpfs) == 2:
        bloqueios.append(MSG_CPFS_DIFERENTES)
    return bloqueios


def _contagens(mantida_id: int, absorvida_id: int, conn: sqlite3.Connection) -> dict:
    contagens = {
        chave: repo.contar_vinculo(tabela, coluna, absorvida_id, conn)
        for chave, (tabela, coluna) in _LIGADOS_A_PESSOA.items()
    }
    fica = repo.buscar_paciente_completo_por_pessoa(mantida_id, conn)
    sai = repo.buscar_paciente_completo_por_pessoa(absorvida_id, conn)
    for chave, (tabela, coluna) in _LIGADOS_A_PACIENTE.items():
        # Só há paciente que sai quando os dois são pacientes; senão o próprio paciente muda de pessoa.
        contagens[chave] = repo.contar_vinculo(tabela, coluna, sai["id"], conn) if fica and sai else 0
    return contagens


def prever_mesclagem(mantida_id: int, absorvida_id: int, conn: sqlite3.Connection) -> dict:
    bloqueios = _bloqueios(mantida_id, absorvida_id, conn)
    comparavel = bloqueios not in ([MSG_MESMO_CADASTRO], [MSG_NAO_ENCONTRADO])
    contagens = _contagens(mantida_id, absorvida_id, conn) if comparavel else {}
    return {"bloqueios": bloqueios, "contagens": contagens}


def _preenchido(pessoa, campo: str) -> bool:
    if campo != "endereco":
        return bool(pessoa[campo])
    # O banco preenche pais com "Brasil" sozinho: não conta como endereço informado.
    return any(pessoa[c] and not (c == "pais" and pessoa[c] == "Brasil") for c in CAMPOS_ENDERECO)


def lado_padrao(mantida, absorvida, campo: str) -> str:
    return "absorvida" if not _preenchido(mantida, campo) and _preenchido(absorvida, campo) else "mantida"


def _dados_da_mantida(mantida, absorvida, escolhas: dict) -> dict:
    pessoas = {"mantida": mantida, "absorvida": absorvida}
    dados = {"cpf": mantida["cpf"] or absorvida["cpf"] or None}
    for campo in (*CAMPOS_ESCOLHA, *CAMPOS_SEM_ESCOLHA):
        origem = pessoas[escolhas.get(campo) or lado_padrao(mantida, absorvida, campo)]
        for coluna in CAMPOS_ENDERECO if campo == "endereco" else (campo,):
            dados[coluna] = origem[coluna]
    return dados


def _mesclar_responsaveis(
    mantida_id: int, absorvida_id: int, fica, sai, movidos: dict, removidos: list, conn: sqlite3.Connection
) -> None:
    paciente_final = (fica or sai)["id"] if (fica or sai) else None

    def destino(linha) -> tuple[int, int]:
        paciente_id = fica["id"] if fica and sai and linha["paciente_id"] == sai["id"] else linha["paciente_id"]
        pessoa_id = mantida_id if linha["pessoa_id"] == absorvida_id else linha["pessoa_id"]
        return paciente_id, pessoa_id

    def remover(linha) -> None:
        removidos.append(dict(linha))
        repo.apagar_responsavel(linha["id"], conn)

    restantes = []
    # Quem viraria responsável de si mesma sai primeiro, para não segurar o lugar de principal.
    for linha in repo.listar_responsaveis_envolvidos(absorvida_id, sai["id"] if sai else None, conn):
        if destino(linha) == (paciente_final, mantida_id):
            remover(linha)
        else:
            restantes.append(linha)

    for linha in restantes:
        paciente_id, pessoa_id = destino(linha)
        if (paciente_id, pessoa_id) == (linha["paciente_id"], linha["pessoa_id"]):
            continue
        era_principal = bool(linha["principal"] and linha["ativo"])
        existente = repo.buscar_responsavel_do_par(paciente_id, pessoa_id, linha["id"], conn)
        if existente:
            remover(linha)
            # Removido nos dois lados continua removido.
            ativo = int(bool(existente["ativo"] or linha["ativo"]))
            principal = int(
                bool(existente["ativo"] and existente["principal"])
                or (era_principal and not repo.tem_outra_principal(paciente_id, existente["id"], conn))
            )
            repo.gravar_responsavel(existente["id"], paciente_id, pessoa_id, principal, ativo, conn)
            continue
        principal = linha["principal"]
        if era_principal and repo.tem_outra_principal(paciente_id, linha["id"], conn):
            principal = 0
        for coluna, novo in (("paciente_id", paciente_id), ("pessoa_id", pessoa_id)):
            if linha[coluna] != novo:
                movidos.setdefault(f"paciente_responsaveis.{coluna}", []).append(linha["id"])
        repo.gravar_responsavel(linha["id"], paciente_id, pessoa_id, principal, linha["ativo"], conn)


def _data_do_consentimento(linha) -> str:
    return max(linha[c] or "" for c in ("data_revogacao", "data_consentimento", "criado_em"))


def _descartar_consentimentos_repetidos(
    mantida_id: int, absorvida_id: int, removidos: list, conn: sqlite3.Connection
) -> None:
    por_numero: dict[str, list] = {}
    for linha in (*repo.listar_consentimentos(mantida_id, conn), *repo.listar_consentimentos(absorvida_id, conn)):
        por_numero.setdefault(chave_telefone(linha["numero_telefone"]), []).append(linha)
    for linhas in por_numero.values():
        if len({linha["pessoa_id"] for linha in linhas}) < 2:
            continue
        fica = max(linhas, key=lambda item: (_data_do_consentimento(item), item["pessoa_id"] == mantida_id))
        for linha in linhas:
            if linha["id"] != fica["id"]:
                removidos.append(dict(linha))
                repo.apagar_consentimento(linha["id"], conn)


def _mover(tabela: str, coluna: str, de: int, para: int, movidos: dict, conn: sqlite3.Connection) -> None:
    ids = repo.listar_ids_vinculo(tabela, coluna, de, conn)
    if ids:
        movidos[f"{tabela}.{coluna}"] = ids
        repo.trocar_dono(tabela, coluna, de, para, conn)


def _observacoes_unidas(fica, sai) -> str | None:
    codigo = f"Código anterior: {sai['codigo']}" if sai["codigo"] else None
    acrescimos = [parte for parte in (sai["observacoes"], codigo) if parte]
    if not acrescimos:
        return fica["observacoes"]
    return "\n".join(parte for parte in (fica["observacoes"], *acrescimos) if parte)


def _mesclar_pacientes(
    mantida_id: int, absorvida_id: int, fica, sai, usuario_id: int, movidos: dict, conn: sqlite3.Connection
) -> None:
    if not sai:
        return
    if not fica:
        repo.mudar_pessoa_do_paciente(sai["id"], mantida_id, conn)
        movidos["pacientes.pessoa_id"] = [sai["id"]]
        depois = dict(repo.buscar_paciente_completo_por_pessoa(mantida_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pacientes", sai["id"], antes=dict(sai), depois=depois)
        return
    for tabela in ("agendamentos", "prontuarios", "paciente_anexos"):
        _mover(tabela, "paciente_id", sai["id"], fica["id"], movidos, conn)
    repo.gravar_paciente_mantido(fica["id"], _observacoes_unidas(fica, sai), max(fica["ativo"], sai["ativo"]), conn)
    repo.marcar_paciente_mesclado(sai["id"], fica["id"], conn)
    depois = dict(repo.buscar_paciente_completo_por_pessoa(mantida_id, conn))
    auditoria.registrar(conn, usuario_id, "UPDATE", "pacientes", fica["id"], antes=dict(fica), depois=depois)
    auditoria.registrar(
        conn,
        usuario_id,
        "SOFT_DELETE",
        "pacientes",
        sai["id"],
        antes=dict(sai),
        depois={"ativo": 0, "mesclado_em_id": fica["id"]},
    )


# Item 25.23: a mesclagem não pede a senha atual; o próprio telefone só muda no perfil (itens 25.21 e 25.22).
def _recusar_troca_do_proprio_telefone(
    mantida: dict, absorvida: dict, escolhas: dict, usuario_id: int, conn: sqlite3.Connection
) -> None:
    telefone_final = chave_telefone(_dados_da_mantida(mantida, absorvida, escolhas)["telefone"] or "")
    for pessoa in (mantida, absorvida):
        dono = repo_identity.buscar_usuario_por_pessoa_id(pessoa["id"], conn)
        if dono and dono["id"] == usuario_id and chave_telefone(pessoa["telefone"] or "") != telefone_final:
            raise AcessoNegadoError(MSG_PROPRIO_TELEFONE)


def _aplicar(
    mantida: dict, absorvida: dict, escolhas: dict, usuario_id: int, conn: sqlite3.Connection
) -> tuple[dict, dict]:
    mantida_id, absorvida_id = mantida["id"], absorvida["id"]
    fica = repo.buscar_paciente_completo_por_pessoa(mantida_id, conn)
    sai = repo.buscar_paciente_completo_por_pessoa(absorvida_id, conn)
    movidos: dict[str, list[int]] = {}
    removidos: dict[str, list[dict]] = {"paciente_responsaveis": [], "wapp_optin": []}

    _mesclar_responsaveis(mantida_id, absorvida_id, fica, sai, movidos, removidos["paciente_responsaveis"], conn)
    _descartar_consentimentos_repetidos(mantida_id, absorvida_id, removidos["wapp_optin"], conn)
    removidos["pessoas_nao_duplicadas"] = repo.apagar_nao_duplicidades_da_pessoa(absorvida_id, conn)
    removidos["pessoa_gateway_clientes"] = repo.apagar_clientes_gateway_da_pessoa(absorvida_id, conn)
    for tabela, coluna in _LIGADOS_A_PESSOA.values():
        # Paciente e responsáveis têm regras próprias.
        if tabela not in ("pacientes", "paciente_responsaveis"):
            _mover(tabela, coluna, absorvida_id, mantida_id, movidos, conn)
    _mesclar_pacientes(mantida_id, absorvida_id, fica, sai, usuario_id, movidos, conn)

    dados = _dados_da_mantida(mantida, absorvida, escolhas)
    # cpf é único: sai de um cadastro antes de entrar no outro.
    repo.limpar_cpf(absorvida_id, conn)
    repo.gravar_pessoa_mantida(mantida_id, dados, conn)
    # Item 25.2: as mensagens dos dois cadastros já são da mantida; as do telefone que não ficou mudam de número.
    for telefone_antes in (mantida["telefone"], absorvida["telefone"]):
        fila_telefone.levar_pendentes_ao_telefone_novo(mantida_id, telefone_antes, dados["telefone"], conn, usuario_id)
    repo.marcar_pessoa_mesclada(absorvida_id, mantida_id, conn)

    contagens = {
        chave: len(movidos.get(f"{tabela}.{coluna}", []))
        for chave, (tabela, coluna) in (*_LIGADOS_A_PESSOA.items(), *_LIGADOS_A_PACIENTE.items())
    }
    contagens["pacientes"] = 1 if sai else 0
    # A auditoria achata o que não é texto ou número: as listas vão como JSON.
    marca = {
        "ativo": 0,
        "mesclada_em_id": mantida_id,
        "movidos": json.dumps(movidos, ensure_ascii=False),
        "removidos": json.dumps(removidos, ensure_ascii=False),
        "contagens": json.dumps(contagens, ensure_ascii=False),
    }
    return contagens, marca


def mesclar_pessoas(
    mantida_id: int, absorvida_id: int, escolhas: dict, usuario_id: int, conn: sqlite3.Connection
) -> dict:
    if any(campo not in CAMPOS_ESCOLHA or lado not in LADOS for campo, lado in escolhas.items()):
        raise ValueError(MSG_ESCOLHA_INVALIDA)
    conn.execute("BEGIN IMMEDIATE")
    try:
        bloqueios = _bloqueios(mantida_id, absorvida_id, conn)
        # Item 1.127: cadastro do endereço que não existe é 404 e o estado que impede a mesclagem é 409.
        if bloqueios == [MSG_NAO_ENCONTRADO]:
            raise RegistroNaoEncontradoError(MSG_NAO_ENCONTRADO)
        if bloqueios and bloqueios != [MSG_MESMO_CADASTRO]:
            raise AcaoNaoPermitidaError(" ".join(bloqueios))
        if bloqueios:
            raise ValueError(MSG_MESMO_CADASTRO)
        mantida = dict(repo.buscar_pessoa_completa(mantida_id, conn))
        absorvida = dict(repo.buscar_pessoa_completa(absorvida_id, conn))
        _recusar_troca_do_proprio_telefone(mantida, absorvida, escolhas, usuario_id, conn)
        contagens, marca = _aplicar(mantida, absorvida, escolhas, usuario_id, conn)
        depois = dict(repo.buscar_pessoa_completa(mantida_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas", mantida_id, antes=mantida, depois=depois)
        auditoria.registrar(conn, usuario_id, "SOFT_DELETE", "pessoas", absorvida_id, antes=absorvida, depois=marca)
        if repo.listar_chaves_quebradas(conn):
            raise ValueError(MSG_VINCULO_QUEBRADO)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return contagens
