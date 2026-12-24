import logging
import secrets
import sqlite3

from app.repositories import identity as repo_identity
from app.repositories import pagamentos as repo
from app.repositories import pessoas_juridicas as repo_pj
from app.services import auditoria
from app.services.pagamentos import crypto, obter_gateway_da_credencial
from app.services.pagamentos.exceptions import GatewayIndisponivelError
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.settings import settings

# O P3 cria a rota; o endereço nasce aqui porque é o que fica registrado na conta do Asaas (D14).
ASAAS_WEBHOOK_PREFIXO = "/api/v1/webhooks/pagamentos/asaas"

PROVEDORES = {"asaas": "Asaas"}
AMBIENTES = {"producao": "Produção", "sandbox": "Teste (sandbox)"}
TITULARES = {"pf": "Pessoa física", "pj": "Pessoa jurídica"}

_MSG_SO_ADMINISTRADOR = "O cadastro de pagamento é exclusivo do administrador."
_MSG_EMPRESA_NAO_ENCONTRADA = "Empresa de pagamento não encontrada."
_MSG_CREDENCIAL_NAO_ENCONTRADA = "Credencial não encontrada."
_MSG_CREDENCIAL_DE_OUTRO_USUARIO = "Esta credencial é de outro usuário."
_MSG_EMPRESA_INATIVA = "A empresa de pagamento está inativa. Reative a empresa antes."
_MSG_PJ = "A pessoa jurídica precisa ser uma empresa ativa do próprio administrador."
_MSG_ALTERADA = "O cadastro foi alterado enquanto você trabalhava. Abra a tela de novo e tente outra vez."
_MSG_CHAVE_DE_OUTRO_AMBIENTE = (
    "A chave informada é do ambiente de {da_chave} e a credencial é do ambiente de {da_credencial}."
)
_MSG_CHAVE_DE_OUTRA_CONTA = (
    "A chave informada é de outra conta do Asaas, e esta credencial tem lançamento pendente com cobrança emitida "
    "pela conta atual. Limpe a cobrança desse lançamento ou, para usar outra conta, crie uma credencial nova."
)
_MSG_CHAVE_NAO_CONFERIDA = "Não foi possível conferir a chave nova no Asaas, e ela não foi trocada. Motivo: {motivo}"
_MSG_ATIVACAO_NAO_GRAVADA = (
    "O endereço de aviso foi registrado no Asaas, mas o sistema estava ocupado e a credencial não foi ativada. "
    "Clique em 'Ativar' de novo."
)
# Prefixos das chaves do Asaas por ambiente; chave sem nenhum dos dois (formato antigo) não é recusada aqui.
_PREFIXOS_DA_CHAVE = {"$aact_prod_": "producao", "$aact_hmlg_": "sandbox"}
_NOME_DO_AMBIENTE = {"producao": "produção", "sandbox": "teste"}
_SEGREDOS = ("api_key_cifrada", "webhook_token_cifrado")

_log = logging.getLogger(__name__)


def _cifrar(valor: str) -> str:
    return crypto.cifrar(valor.encode()).decode()


def _decifrar(cifrado: str | None) -> str:
    if not cifrado:
        return ""
    try:
        return crypto.decifrar(cifrado.encode()).decode()
    except Exception as exc:
        # Chave Fernet trocada: a credencial fica sem segredo e a fábrica recusa com mensagem, sem erro 500.
        _log.warning("falha ao decifrar credencial de pagamento: %s", type(exc).__name__)
        return ""


def _exigir_administrador(usuario_id: int, conn: sqlite3.Connection) -> dict:
    usuario = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
    if not usuario or usuario["papel"] != "administrador":
        raise AcessoNegadoError(_MSG_SO_ADMINISTRADOR)
    return dict(usuario)


def _dados_empresa(dados: dict) -> dict:
    nome = " ".join((dados.get("nome") or "").split())
    if not nome:
        raise ValueError("O nome da empresa de pagamento é obrigatório.")
    cnpj = "".join(c for c in (dados.get("cnpj") or "") if c.isdigit())
    if cnpj and len(cnpj) != 14:
        raise ValueError("O CNPJ precisa ter 14 dígitos.")
    return {
        "nome": nome,
        "cnpj": cnpj or None,
        "site": (dados.get("site") or "").strip() or None,
        "observacoes": (dados.get("observacoes") or "").strip() or None,
    }


def contar_empresas(conn: sqlite3.Connection, busca: str | None = None) -> int:
    return repo.contar_empresas(conn, busca=busca)


def listar_empresas(conn: sqlite3.Connection, busca: str | None = None, offset: int = 0, limit: int = 10) -> list[dict]:
    return [dict(e) for e in repo.listar_empresas(conn, busca=busca, offset=offset, limit=limit)]


def listar_empresas_ativas(conn: sqlite3.Connection) -> list[dict]:
    return [dict(e) for e in repo.listar_empresas_ativas(conn)]


def buscar_empresa(empresa_id: int, conn: sqlite3.Connection) -> dict:
    empresa = repo.buscar_empresa(empresa_id, conn)
    if not empresa:
        raise RegistroNaoEncontradoError(_MSG_EMPRESA_NAO_ENCONTRADA)
    return dict(empresa)


def criar_empresa(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> int:
    _exigir_administrador(usuario_id, conn)
    limpos = _dados_empresa(dados)
    provedor = (dados.get("provedor") or "").strip()
    if provedor not in PROVEDORES:
        raise ValueError("Provedor de pagamento inválido.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        empresa_id = repo.criar_empresa({**limpos, "provedor": provedor}, conn)
        depois = dict(repo.buscar_empresa(empresa_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "pagamento_empresas", empresa_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return empresa_id


def atualizar_empresa(empresa_id: int, usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    _exigir_administrador(usuario_id, conn)
    antes = buscar_empresa(empresa_id, conn)
    limpos = _dados_empresa(dados)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        if buscar_empresa(empresa_id, conn) != antes:
            raise AcaoNaoPermitidaError(_MSG_ALTERADA)
        repo.atualizar_empresa(empresa_id, limpos, conn)
        depois = dict(repo.buscar_empresa(empresa_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pagamento_empresas", empresa_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _ligar_ou_desligar_empresa(empresa_id: int, usuario_id: int, ativo: bool, conn: sqlite3.Connection) -> None:
    _exigir_administrador(usuario_id, conn)
    buscar_empresa(empresa_id, conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        antes = buscar_empresa(empresa_id, conn)
        # Credencial ativa com empresa inativa não pode existir: a emissão do P3 confia na credencial ativa.
        if not ativo and repo.contar_credenciais_ativas_da_empresa(empresa_id, conn):
            raise AcaoNaoPermitidaError("Esta empresa tem credencial ativa. Desative a credencial antes.")
        repo.definir_empresa_ativa(empresa_id, ativo, conn)
        depois = dict(repo.buscar_empresa(empresa_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pagamento_empresas", empresa_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def desativar_empresa(empresa_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    _ligar_ou_desligar_empresa(empresa_id, usuario_id, False, conn)


def reativar_empresa(empresa_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    _ligar_ou_desligar_empresa(empresa_id, usuario_id, True, conn)


def credencial_decifrada(credencial) -> dict:
    dados = dict(credencial)
    dados["api_key"] = _decifrar(dados.get("api_key_cifrada"))
    dados["webhook_token"] = _decifrar(dados.get("webhook_token_cifrado"))
    return dados


def _credencial_do_usuario(credencial_id: int, usuario_id: int, conn: sqlite3.Connection):
    credencial = repo.buscar_credencial(credencial_id, conn)
    if not credencial:
        raise RegistroNaoEncontradoError(_MSG_CREDENCIAL_NAO_ENCONTRADA)
    # 404 × 403 (especificacao_crud_lista_gerenciavel.md §4.7): a de outro usuário existe, mas não é de quem pede.
    if credencial["usuario_id"] != usuario_id:
        raise AcessoNegadoError(_MSG_CREDENCIAL_DE_OUTRO_USUARIO)
    return credencial


def _pj_do_usuario(pessoa_juridica_id: int | None, usuario_id: int, conn: sqlite3.Connection):
    # D20: a pessoa jurídica é do próprio administrador e está ativa; o banco aceitaria a de outro usuário.
    pj = repo_pj.buscar_por_id(pessoa_juridica_id, usuario_id, conn) if pessoa_juridica_id else None
    if not pj or not pj["ativo"]:
        raise AcaoNaoPermitidaError(_MSG_PJ)
    return pj


def _conferir_titular_e_empresa(credencial, usuario_id: int, conn: sqlite3.Connection) -> None:
    empresa = repo.buscar_empresa(credencial["empresa_id"], conn)
    if not empresa or not empresa["ativo"]:
        raise AcaoNaoPermitidaError(_MSG_EMPRESA_INATIVA)
    if credencial["titular_tipo"] == "pj":
        _pj_do_usuario(credencial["pessoa_juridica_id"], usuario_id, conn)


def emissores_ativos(conn: sqlite3.Connection) -> dict[str, dict]:
    # Padrões §9: as credenciais são as do administrador vigente, nunca as de quem está usando a tela.
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    usuario = repo_identity.buscar_usuario_com_papel_por_id(admin_id, conn) if admin_id else None
    if not usuario:
        return {}
    emissores = {}
    for tipo in TITULARES:
        credencial = repo.buscar_credencial_ativa(admin_id, tipo, conn)
        if not credencial:
            continue
        try:
            # D20: a empresa de pagamento e a pessoa jurídica podem ter sido desativadas depois da ativação.
            _conferir_titular_e_empresa(credencial, admin_id, conn)
        except AcaoNaoPermitidaError:
            continue
        decifrada = credencial_decifrada(credencial)
        if not decifrada["api_key"]:
            # Item 1.41 do painel Achados de Uso: chave que não decifra não emite; a lista de credenciais avisa.
            continue
        nome = _resumo(credencial, dict(usuario), conn)["titular_nome"]
        emissores[tipo] = decifrada | {"titular_nome": nome}
    return emissores


def _resumo(credencial, usuario: dict, conn: sqlite3.Connection) -> dict:
    dados = {k: v for k, v in dict(credencial).items() if k not in _SEGREDOS}
    dados["webhook_registrado"] = bool(credencial["gateway_webhook_id"] and credencial["webhook_token_cifrado"])
    dados["chave_ilegivel"] = not _decifrar(credencial["api_key_cifrada"])
    dados["titular_nome"] = usuario["nome_completo"]
    if credencial["titular_tipo"] == "pj":
        pj = repo_pj.buscar_por_id(credencial["pessoa_juridica_id"], usuario["id"], conn)
        dados["titular_nome"] = pj["nome_fantasia"] if pj else ""
    return dados


def listar_credenciais(usuario_id: int, conn: sqlite3.Connection) -> list[dict]:
    usuario = _exigir_administrador(usuario_id, conn)
    return [_resumo(c, usuario, conn) for c in repo.listar_credenciais_do_usuario(usuario_id, conn)]


def buscar_credencial(credencial_id: int, usuario_id: int, conn: sqlite3.Connection) -> dict:
    usuario = _exigir_administrador(usuario_id, conn)
    return _resumo(_credencial_do_usuario(credencial_id, usuario_id, conn), usuario, conn)


def listar_pjs_ativas(usuario_id: int, conn: sqlite3.Connection) -> list[dict]:
    total = repo_pj.contar_todas_por_usuario(usuario_id, conn)
    pjs = repo_pj.listar_todas_por_usuario(usuario_id, conn, limit=max(total, 1))
    return [dict(pj) for pj in pjs if pj["ativo"]]


def _dados_credencial(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> dict:
    empresa = repo.buscar_empresa(dados.get("empresa_id") or 0, conn)
    if not empresa:
        raise RegistroNaoEncontradoError(_MSG_EMPRESA_NAO_ENCONTRADA)
    if not empresa["ativo"]:
        raise AcaoNaoPermitidaError(_MSG_EMPRESA_INATIVA)
    titular_tipo = (dados.get("titular_tipo") or "").strip()
    if titular_tipo not in TITULARES:
        raise ValueError("Informe se a conta é de pessoa física ou de pessoa jurídica.")
    pessoa_juridica_id = None
    if titular_tipo == "pj":
        pessoa_juridica_id = _pj_do_usuario(dados.get("pessoa_juridica_id"), usuario_id, conn)["id"]
    ambiente = (dados.get("ambiente") or "").strip()
    if ambiente not in AMBIENTES:
        raise ValueError("Ambiente inválido.")
    return {
        "empresa_id": empresa["id"],
        "usuario_id": usuario_id,
        "titular_tipo": titular_tipo,
        "pessoa_juridica_id": pessoa_juridica_id,
        "ambiente": ambiente,
    }


def _chave_informada(dados: dict, ambiente: str) -> str:
    api_key = (dados.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("A chave de API é obrigatória.")
    da_chave = next((amb for prefixo, amb in _PREFIXOS_DA_CHAVE.items() if api_key.startswith(prefixo)), ambiente)
    if da_chave != ambiente:
        nomes = {"da_chave": _NOME_DO_AMBIENTE[da_chave], "da_credencial": _NOME_DO_AMBIENTE[ambiente]}
        raise ValueError(_MSG_CHAVE_DE_OUTRO_AMBIENTE.format(**nomes))
    return api_key


def criar_credencial(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> int:
    _exigir_administrador(usuario_id, conn)
    ambiente = _dados_credencial(usuario_id, dados, conn)["ambiente"]
    api_key_cifrada = _cifrar(_chave_informada(dados, ambiente))
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        limpos = _dados_credencial(usuario_id, dados, conn)
        # O identificador público vai no endereço do webhook: aleatório, nunca o id sequencial.
        limpos |= {"api_key_cifrada": api_key_cifrada, "webhook_id_publico": secrets.token_urlsafe(24)}
        credencial_id = repo.criar_credencial(limpos, conn)
        depois = dict(repo.buscar_credencial(credencial_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "pagamento_credenciais", credencial_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return credencial_id


async def _conferir_a_conta_da_chave(credencial: dict, api_key: str, cobranca_id: str) -> None:
    # Decisão de Augusto (06/12/2026): a cobrança em aberto tem de existir na conta da chave nova. Se a chave fosse
    # de outra conta, o pagamento dessa cobrança nunca chegaria ao sistema nem daria para limpá-la.
    gateway = obter_gateway_da_credencial({**credencial, "api_key": api_key, "webhook_token": ""})
    try:
        existe = await gateway.cobranca_existe(cobranca_id)
    except GatewayIndisponivelError as exc:
        raise GatewayIndisponivelError(_MSG_CHAVE_NAO_CONFERIDA.format(motivo=exc)) from exc
    if not existe:
        raise AcaoNaoPermitidaError(_MSG_CHAVE_DE_OUTRA_CONTA)


async def trocar_chave(credencial_id: int, usuario_id: int, dados: dict, conn: sqlite3.Connection) -> bool:
    _exigir_administrador(usuario_id, conn)
    antes = dict(_credencial_do_usuario(credencial_id, usuario_id, conn))
    api_key = _chave_informada(dados, antes["ambiente"])
    cobranca_id = repo.buscar_cobranca_em_aberto_da_credencial(credencial_id, conn)
    if cobranca_id:
        await _conferir_a_conta_da_chave(antes, api_key, cobranca_id)
    api_key_cifrada = _cifrar(api_key)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        if dict(_credencial_do_usuario(credencial_id, usuario_id, conn)) != antes:
            raise AcaoNaoPermitidaError(_MSG_ALTERADA)
        # A conferência de cima valeu para a cobrança em aberto daquele momento.
        if repo.buscar_cobranca_em_aberto_da_credencial(credencial_id, conn) != cobranca_id:
            raise AcaoNaoPermitidaError(_MSG_ALTERADA)
        # Sem cobrança em aberto, a chave nova pode ser de outra conta (item 22.6): o registro do webhook é esquecido
        # e a credencial ativa é desligada até a próxima ativação, que registra o endereço na conta da chave nova.
        # O token continua.
        repo.trocar_chave_credencial(credencial_id, api_key_cifrada, conn)
        repo.esquecer_registro_webhook_credencial(credencial_id, conn)
        if antes["ativo"]:
            repo.desativar_credencial(credencial_id, conn)
        depois = dict(repo.buscar_credencial(credencial_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pagamento_credenciais", credencial_id, antes=antes, depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return bool(antes["ativo"])


def desativar_credencial(credencial_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    _exigir_administrador(usuario_id, conn)
    _credencial_do_usuario(credencial_id, usuario_id, conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        antes = dict(_credencial_do_usuario(credencial_id, usuario_id, conn))
        # O webhook segue registrado no Asaas: cobrança já emitida por esta conta ainda pode ser paga.
        repo.desativar_credencial(credencial_id, conn)
        depois = dict(repo.buscar_credencial(credencial_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pagamento_credenciais", credencial_id, antes=antes, depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _guardar_token_do_webhook(credencial, usuario_id: int, token: str, conn: sqlite3.Connection):
    antes = dict(credencial)
    conn.execute("BEGIN IMMEDIATE")
    try:
        _exigir_administrador(usuario_id, conn)
        if dict(_credencial_do_usuario(antes["id"], usuario_id, conn)) != antes:
            raise AcaoNaoPermitidaError(_MSG_ALTERADA)
        repo.gravar_token_webhook_credencial(antes["id"], _cifrar(token), conn)
        depois = repo.buscar_credencial(antes["id"], conn)
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pagamento_credenciais", antes["id"], antes=antes, depois=dict(depois)
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return depois


async def ativar_credencial(credencial_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    usuario = _exigir_administrador(usuario_id, conn)
    credencial = _credencial_do_usuario(credencial_id, usuario_id, conn)
    _conferir_titular_e_empresa(credencial, usuario_id, conn)
    if not settings.public_base_url:
        raise ValueError("QUION_PUBLIC_BASE_URL não configurado — necessário para o endereço do webhook.")
    # D14 e item 22.6: o token nasce uma vez (64 caracteres sem espaço; o Asaas pede de 32 a 255) e é gravado
    # antes da chamada ao Asaas. As ativações seguintes reusam o mesmo: falha no meio não deixa o banco diferente
    # do que ficou registrado na conta.
    token = credencial_decifrada(credencial)["webhook_token"]
    if not token:
        token = secrets.token_urlsafe(48)
        credencial = _guardar_token_do_webhook(credencial, usuario_id, token, conn)
    antes = dict(credencial)
    url = f"{settings.public_base_url}{ASAAS_WEBHOOK_PREFIXO}/{credencial['webhook_id_publico']}"
    gateway = obter_gateway_da_credencial(credencial_decifrada(credencial))
    webhook_id = await gateway.registrar_webhook(url, token, usuario["email"])
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        # Item 22.13: com o banco ocupado nada é gravado. O registro feito no Asaas vai para o log e a tela pede
        # nova ativação, que reusa o token e atualiza o mesmo endereço.
        _log.error(
            "Ativar a credencial %s: o webhook %s foi registrado no Asaas e a ativação não foi gravada (%s).",
            credencial_id,
            webhook_id,
            type(exc).__name__,
        )
        raise AcaoNaoPermitidaError(_MSG_ATIVACAO_NAO_GRAVADA) from exc
    try:
        _exigir_administrador(usuario_id, conn)
        relida = _credencial_do_usuario(credencial_id, usuario_id, conn)
        if dict(relida) != antes:
            raise AcaoNaoPermitidaError(_MSG_ALTERADA)
        _conferir_titular_e_empresa(relida, usuario_id, conn)
        repo.gravar_webhook_credencial(credencial_id, relida["webhook_token_cifrado"], webhook_id, conn)
        repo.ativar_credencial(credencial_id, conn)
        depois = dict(repo.buscar_credencial(credencial_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pagamento_credenciais", credencial_id, antes=antes, depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
