import calendar
import sqlite3
import uuid
from datetime import date, timedelta

from pydantic import ValidationError

from app.repositories import financeiro as repo
from app.schemas.financeiro import CategoriaCreate, CategoriaUpdate, OperadoraCreate, OperadoraUpdate
from app.services import auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services._validacao_utils import conferir_data, mensagem_validacao
from app.services.recusas import AcaoNaoPermitidaError, RegistroNaoEncontradoError
from app.utils import PAGE_SIZE_PADRAO, agora, em_centavos, paginar

_FORMAS_VALIDAS = {"dinheiro", "pix", "boleto", "debito", "credito", "convenio", "outros"}
# Item 25.3: cobrança recebida ou estornada no Asaas não se paga de novo; o recebimento estornado aqui fica livre.
_COBRANCA_ENCERRADA = ("RECEIVED", "RECEIVED_IN_CASH", "REFUNDED")
# Item 25.12: o mesmo limite do campo Parcelas em atendimento/agendamentos/detalhes.html.
_MAX_PARCELAS = 24


def _arred(x: float) -> float:
    return round(x, 2)


def _conferir_valor(valor: float | None, mensagem: str = "Informe um valor maior que zero.") -> float:
    if valor is None:
        raise ValueError(mensagem)
    valor = em_centavos(valor)
    if valor <= 0:
        raise ValueError(mensagem)
    return valor


def _hoje() -> str:
    return agora().date().isoformat()


def _somar_meses(data_iso: str, n: int) -> str:
    d = date.fromisoformat(data_iso)
    mes_total = d.month - 1 + n
    ano = d.year + mes_total // 12
    mes = mes_total % 12 + 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(d.day, ultimo_dia)).isoformat()


# ----------------------------------------------------------------------------
# Operadoras
# ----------------------------------------------------------------------------


def criar_operadora(nome: str, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    try:
        nome = OperadoraCreate(nome=nome).nome
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    if repo.buscar_operadora_por_nome(nome, conn):  # noqa: BR14 — nome UNIQUE, IntegrityError traduzido
        raise ValueError(f"Operadora '{nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        operadora_id = repo.criar_operadora(nome, conn)
        depois = dict(repo.buscar_operadora_por_id(operadora_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "operadora", operadora_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Operadora '{nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise
    return operadora_id


def atualizar_operadora(operadora_id: int, nome: str, conn: sqlite3.Connection, usuario_id: int | None = None) -> None:
    try:
        nome = OperadoraUpdate(nome=nome).nome
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    existente = repo.buscar_operadora_por_id(operadora_id, conn)
    if not existente:  # noqa: BR14 — operadora nunca apagada; nome UNIQUE, IntegrityError traduzido
        raise ValueError("Operadora não encontrada.")
    duplicada = repo.buscar_operadora_por_nome(nome, conn)
    if duplicada and duplicada["id"] != operadora_id:
        raise ValueError(f"Operadora '{nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.atualizar_operadora(operadora_id, nome, conn)
        depois = dict(repo.buscar_operadora_por_id(operadora_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "operadora", operadora_id, antes=antes, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Operadora '{nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise


def definir_ativo_operadora(
    operadora_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        existente = repo.buscar_operadora_por_id(operadora_id, conn)
        if not existente:
            raise ValueError("Operadora não encontrada.")
        if bool(existente["ativo"]) == ativo:
            conn.commit()
            return
        antes = dict(existente)
        if ativo:
            repo.ativar_operadora(operadora_id, conn)
        else:
            repo.desativar_operadora(operadora_id, conn)
        depois = dict(repo.buscar_operadora_por_id(operadora_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "operadora", operadora_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Categorias financeiras
# ----------------------------------------------------------------------------


def criar_categoria(nome: str, tipo: str, conn: sqlite3.Connection, usuario_id: int | None = None) -> int:
    try:
        categoria_v = CategoriaCreate(nome=nome, tipo=tipo)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    nome, tipo = categoria_v.nome, categoria_v.tipo
    if repo.buscar_categoria_por_nome(nome, conn):  # noqa: BR14 — nome UNIQUE, IntegrityError traduzido
        raise ValueError(f"Categoria '{nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        categoria_id = repo.criar_categoria(nome, tipo, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "categoria_financeira", categoria_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Categoria '{nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise
    return categoria_id


def atualizar_categoria(
    categoria_id: int, nome: str, tipo: str, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    try:
        categoria_v = CategoriaUpdate(nome=nome, tipo=tipo)
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    nome, tipo = categoria_v.nome, categoria_v.tipo
    existente = repo.buscar_categoria_por_id(categoria_id, conn)
    if not existente:  # noqa: BR14 — categoria nunca apagada e sistema não muda; nome UNIQUE, IntegrityError traduzido
        raise ValueError("Categoria não encontrada.")
    if existente["sistema"]:
        raise ValueError("Categorias do sistema não podem ser editadas.")
    duplicada = repo.buscar_categoria_por_nome(nome, conn)
    if duplicada and duplicada["id"] != categoria_id:
        raise ValueError(f"Categoria '{nome}' já existe.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(existente)
        repo.atualizar_categoria(categoria_id, nome, tipo, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "categoria_financeira", categoria_id, antes=antes, depois=depois
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError(f"Categoria '{nome}' já existe.") from None
    except Exception:
        conn.rollback()
        raise


def definir_ativo_categoria(
    categoria_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        existente = repo.buscar_categoria_por_id(categoria_id, conn)
        if not existente:
            raise ValueError("Categoria não encontrada.")
        if existente["sistema"]:
            raise ValueError("Categorias do sistema não podem ser desativadas.")
        if bool(existente["ativo"]) == ativo:
            conn.commit()
            return
        antes = dict(existente)
        if ativo:
            repo.ativar_categoria(categoria_id, conn)
        else:
            repo.desativar_categoria(categoria_id, conn)
        depois = dict(repo.buscar_categoria_por_id(categoria_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "categoria_financeira", categoria_id, antes=antes, depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Transações — validação, sugestão de valor e parcelamento
# ----------------------------------------------------------------------------


def _validar_dados_transacao(dados: dict, conn: sqlite3.Connection, categoria_id_atual: int | None = None) -> None:
    if dados.get("tipo") not in ("receita", "despesa"):
        raise ValueError("Tipo de lançamento inválido.")
    descricao = (dados.get("descricao") or "").strip()
    if not descricao:
        raise ValueError("Informe a descrição.")
    dados["descricao"] = descricao
    dados["valor"] = _conferir_valor(dados.get("valor"))
    if not dados.get("data_vencimento"):
        raise ValueError("Informe a data de vencimento.")
    conferir_data(dados["data_vencimento"], "data de vencimento")
    svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=dados.get("pessoa_id"))
    categoria = repo.buscar_categoria_por_id(dados["categoria_id"], conn) if dados.get("categoria_id") else None
    if not categoria:
        raise ValueError("Selecione uma categoria.")
    if not categoria["ativo"] and dados.get("categoria_id") != categoria_id_atual:
        # Bloqueia só a escolha NOVA de categoria inativa (FIN-04) — editar um
        # lançamento mantendo a categoria já vinculada (desativada depois da
        # criação) continua permitido, sem travar edições legítimas.
        raise ValueError("Categoria inativa não pode ser usada em novos lançamentos.")
    if categoria["tipo"] != "ambos" and categoria["tipo"] != dados["tipo"]:
        raise ValueError("Categoria incompatível com o tipo do lançamento.")
    forma = dados.get("forma_pagamento")
    if forma and forma not in _FORMAS_VALIDAS:
        raise ValueError("Forma de pagamento inválida.")


def sugerir_valor_agendamento(agendamento_id: int, conn: sqlite3.Connection) -> dict:
    valor_servicos = repo.somar_valor_servicos_agendamento(agendamento_id, conn)
    if valor_servicos > 0:
        return {"valor": _arred(valor_servicos), "origem": "agendamento_servicos"}
    valor_catalogo = repo.somar_valor_catalogo_agendamento(agendamento_id, conn)
    if valor_catalogo > 0:
        return {"valor": _arred(valor_catalogo), "origem": "catalogo"}
    return {"valor": None, "origem": "manual"}


def sugerir_pagador(agendamento_id: int, conn: sqlite3.Connection) -> int | None:
    return repo.resolver_pessoa_pagadora(agendamento_id, conn)


def calcular_parcelas(valor_total: float, quantidade: int, data_vencimento_inicial: str) -> list[dict]:
    if not quantidade or quantidade < 1:
        raise ValueError("Quantidade de parcelas inválida.")
    if quantidade > _MAX_PARCELAS:
        raise ValueError(f"O recebimento pode ter no máximo {_MAX_PARCELAS} parcelas.")
    valor_total = _arred(valor_total)
    if quantidade == 1:
        return [
            {
                "valor": valor_total,
                "data_vencimento": data_vencimento_inicial,
                "parcela_numero": None,
                "parcela_total": None,
                "grupo_parcela": None,
            }
        ]
    # Item 25.25: a conta é em centavos inteiros; os que sobram vão um a um para as últimas parcelas.
    base, sobra = divmod(round(valor_total * 100), quantidade)
    if base < 1:
        raise ValueError(f"O valor não dá para {quantidade} parcelas de pelo menos R$ 0,01.")
    grupo = uuid.uuid4().hex
    parcelas = []
    for i in range(1, quantidade + 1):
        parcelas.append(
            {
                "valor": (base + (i > quantidade - sobra)) / 100,
                "data_vencimento": _somar_meses(data_vencimento_inicial, i - 1),
                "parcela_numero": i,
                "parcela_total": quantidade,
                "grupo_parcela": grupo,
            }
        )
    return parcelas


# ----------------------------------------------------------------------------
# Receita de atendimento particular (4.1)
# ----------------------------------------------------------------------------


def registrar_recebimento_particular(
    agendamento_id: int,
    valor_total: float,
    data_vencimento: str,
    forma_pagamento: str,
    quantidade_parcelas: int,
    pessoa_id: int,
    conn: sqlite3.Connection,
    usuario_id: int,
) -> list[int]:
    ag = repo.buscar_agendamento_basico(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado.")
    if ag["tipo"] != "atendimento" or ag["status"] != "concluido":
        raise AcaoNaoPermitidaError("Recebimento só pode ser lançado para atendimentos concluídos.")
    if ag["operadora_id"] is not None:
        raise AcaoNaoPermitidaError("Atendimento de convênio não usa recebimento particular — use o lote da operadora.")
    if repo.buscar_transacao_ativa_por_agendamento(agendamento_id, conn):
        raise AcaoNaoPermitidaError("Este atendimento já possui uma receita ativa vinculada.")
    valor_total = _conferir_valor(valor_total)
    if not data_vencimento:
        raise ValueError("Informe a data de vencimento.")
    conferir_data(data_vencimento, "data de vencimento")
    if not pessoa_id:
        raise ValueError("Selecione o pagador.")
    svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
    if forma_pagamento and forma_pagamento not in _FORMAS_VALIDAS:
        raise ValueError("Forma de pagamento inválida.")
    categoria_id = repo.buscar_categoria_atendimentos_id(conn)
    parcelas = calcular_parcelas(valor_total, quantidade_parcelas or 1, data_vencimento)
    total_parcelas = len(parcelas)
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o agendamento depois da conferência de cima.
        atual = repo.buscar_agendamento_basico(agendamento_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Agendamento não encontrado.")
        if atual["tipo"] != "atendimento" or atual["status"] != "concluido":
            raise AcaoNaoPermitidaError("Recebimento só pode ser lançado para atendimentos concluídos.")
        if atual["operadora_id"] is not None:
            raise AcaoNaoPermitidaError(
                "Atendimento de convênio não usa recebimento particular — use o lote da operadora."
            )
        if repo.buscar_transacao_ativa_por_agendamento(agendamento_id, conn):
            raise AcaoNaoPermitidaError("Este atendimento já possui uma receita ativa vinculada.")
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        ids = []
        for parcela in parcelas:
            descricao = "Atendimento particular"
            if total_parcelas > 1:
                descricao += f" ({parcela['parcela_numero']}/{parcela['parcela_total']})"
            transacao_id = repo.criar_transacao(
                {
                    "tipo": "receita",
                    "categoria_id": categoria_id,
                    "pessoa_id": pessoa_id,
                    "usuario_id": ag["usuario_id"],
                    "criado_por": usuario_id,
                    "descricao": descricao,
                    "valor": parcela["valor"],
                    "data_vencimento": parcela["data_vencimento"],
                    "forma_pagamento": forma_pagamento,
                    "parcela_numero": parcela["parcela_numero"],
                    "parcela_total": parcela["parcela_total"],
                    "grupo_parcela": parcela["grupo_parcela"],
                },
                conn,
            )
            repo.vincular_agendamento(transacao_id, agendamento_id, conn)
            depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
            auditoria.registrar(conn, usuario_id, "CREATE", "transacao_financeira", transacao_id, depois=depois)
            ids.append(transacao_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return ids


# ----------------------------------------------------------------------------
# Lançamento manual e edição (transações avulsas)
# ----------------------------------------------------------------------------


def criar_transacao_manual(dados: dict, conn: sqlite3.Connection, usuario_id: int) -> int:
    _validar_dados_transacao(dados, conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mesclado a pessoa ou inativado a categoria depois da conferência.
        _validar_dados_transacao(dados, conn)
        transacao_id = repo.criar_transacao({**dados, "criado_por": usuario_id}, conn)
        depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "transacao_financeira", transacao_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError("Categoria ou operadora inválida para o lançamento.") from None
    except Exception:
        conn.rollback()
        raise
    return transacao_id


# Item 25.3: o link da cobrança continua pagável no Asaas até "Limpar cobrança".
def tem_cobranca_em_aberto(transacao: sqlite3.Row | dict) -> bool:
    return bool(transacao["gateway_cobranca_id"]) and transacao["gateway_status_bruto"] not in _COBRANCA_ENCERRADA


def _recusar_com_cobranca_em_aberto(transacao: sqlite3.Row, acao: str) -> None:
    if tem_cobranca_em_aberto(transacao):
        raise AcaoNaoPermitidaError(
            f"Este lançamento tem uma cobrança em aberto no Asaas. Use 'Limpar cobrança' antes de {acao}."
        )


def _muda_o_que_foi_cobrado(antes: sqlite3.Row, dados: dict) -> bool:
    return (
        _arred(dados["valor"]) != _arred(antes["valor"])
        or dados["data_vencimento"] != antes["data_vencimento"]
        or dados["pessoa_id"] != antes["pessoa_id"]
    )


def atualizar_transacao(transacao_id: int, dados: dict, conn: sqlite3.Connection, usuario_id: int) -> None:
    existente = repo.buscar_transacao_por_id(transacao_id, conn)
    if not existente:
        raise ValueError("Lançamento não encontrado.")
    if existente["status"] != "pendente":
        raise ValueError("Apenas lançamentos pendentes podem ser editados.")
    # Item 1.102: sem pessoa_id nos dados, a edição mantém o pagador gravado.
    dados_completos = {"pessoa_id": existente["pessoa_id"], **dados, "tipo": existente["tipo"]}
    _validar_dados_transacao(dados_completos, conn, categoria_id_atual=existente["categoria_id"])
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Relê dentro da trava: evita que duas requisições concorrentes (ex.: uma
        # baixa e uma edição do mesmo lançamento) leiam ambas status='pendente'
        # antes de qualquer uma commitar (FIN-02).
        antes = repo.buscar_transacao_por_id(transacao_id, conn)
        if not antes or antes["status"] != "pendente":
            raise ValueError("Apenas lançamentos pendentes podem ser editados.")
        # Item 1.16: a pessoa e a categoria também são conferidas de novo dentro da transação.
        _validar_dados_transacao(dados_completos, conn, categoria_id_atual=antes["categoria_id"])
        if _muda_o_que_foi_cobrado(antes, dados_completos):
            _recusar_com_cobranca_em_aberto(antes, "mudar o valor, o vencimento ou o pagador")
        antes = dict(antes)
        repo.atualizar_transacao(transacao_id, dados_completos, conn)
        depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "transacao_financeira", transacao_id, antes=antes, depois=depois
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Baixa, comissões (D3), estorno (D5) e cancelamento
# ----------------------------------------------------------------------------


# BR5: a auditoria da baixa é gravada por dar_baixa_na_transacao, dentro da transação aberta aqui.
def dar_baixa(  # noqa: BR5
    transacao_id: int,
    data_pagamento: str | None,
    forma_pagamento: str | None,
    conn: sqlite3.Connection,
    usuario_id: int,
    origem: str = "ui",
) -> None:
    existente = repo.buscar_transacao_por_id(transacao_id, conn)
    if not existente:
        raise ValueError("Lançamento não encontrado.")
    if existente["status"] != "pendente":
        raise ValueError("Apenas lançamentos pendentes podem receber baixa.")
    data_pagamento = conferir_data(data_pagamento or _hoje(), "data de pagamento")
    forma_pagamento = forma_pagamento or existente["forma_pagamento"]
    if not forma_pagamento:
        raise ValueError("Informe a forma de pagamento.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 25.3: só a baixa à mão é recusada; o aviso do Asaas e a limpeza baixam por dar_baixa_na_transacao.
        atual = repo.buscar_transacao_por_id(transacao_id, conn)
        if atual and atual["status"] == "pendente":
            _recusar_com_cobranca_em_aberto(atual, "dar baixa")
            # Item 25.24: só o lote tem operadora; atendimento reaberto depois dele ainda pode mudar a comissão.
            if atual["operadora_id"] is not None and repo.contar_nao_concluidos_da_transacao(transacao_id, conn):
                raise ValueError(
                    "O lote tem atendimento que não está concluído. Conclua o atendimento e dê a baixa de novo, "
                    "ou cancele o lote e monte outro sem ele."
                )
        dar_baixa_na_transacao(transacao_id, data_pagamento, forma_pagamento, conn, usuario_id, origem)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# Item 1.32: a mesma baixa para quem já abriu a transação (limpeza da cobrança e webhook do gateway).
def dar_baixa_na_transacao(
    transacao_id: int,
    data_pagamento: str | None,
    forma_pagamento: str | None,
    conn: sqlite3.Connection,
    usuario_id: int,
    origem: str = "ui",
) -> None:
    # Relê dentro da trava: evita que duplo clique/retry dispare _gerar_comissoes
    # duas vezes para a mesma baixa (FIN-01).
    antes = repo.buscar_transacao_por_id(transacao_id, conn)
    if not antes or antes["status"] != "pendente":
        raise ValueError("Apenas lançamentos pendentes podem receber baixa.")
    antes = dict(antes)
    data_pagamento = data_pagamento or _hoje()
    forma_pagamento = forma_pagamento or antes["forma_pagamento"]
    if not forma_pagamento:
        raise ValueError("Informe a forma de pagamento.")
    # Item 1.117: a mesma lista do lançamento; fora dela o banco recusaria (CHECK de transacoes_financeiras).
    if forma_pagamento not in _FORMAS_VALIDAS:
        raise ValueError("Forma de pagamento inválida.")
    repo.dar_baixa(transacao_id, data_pagamento, forma_pagamento, conn)
    depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
    auditoria.registrar(
        conn,
        usuario_id,
        "UPDATE",
        "transacao_financeira",
        transacao_id,
        antes=antes,
        depois=depois,
        origem=origem,
    )
    if antes["tipo"] == "receita":
        _gerar_comissoes(transacao_id, depois["valor"], data_pagamento, conn, usuario_id)


def _gerar_comissoes(
    transacao_id: int, valor_pago: float, data_pagamento: str, conn: sqlite3.Connection, usuario_id: int
) -> None:
    vinculos = repo.listar_agendamentos_da_transacao(transacao_id, conn)
    if not vinculos:
        return
    soma_servicos = sum(v["valor_servicos"] for v in vinculos)
    bases: dict[int, float] = {}
    if soma_servicos > 0:
        for v in vinculos:
            bases[v["usuario_id"]] = bases.get(v["usuario_id"], 0.0) + valor_pago * (
                v["valor_servicos"] / soma_servicos
            )
    else:
        base_por_agendamento = valor_pago / len(vinculos)
        for v in vinculos:
            bases[v["usuario_id"]] = bases.get(v["usuario_id"], 0.0) + base_por_agendamento
    percentuais = repo.buscar_percentuais_comissao(list(bases.keys()), conn)
    categoria_comissoes_id = repo.buscar_categoria_comissoes_id(conn)
    descricao_receita = repo.buscar_transacao_por_id(transacao_id, conn)["descricao"]
    for uid, base in bases.items():
        percentual = percentuais.get(uid, 0)
        if not percentual:
            continue
        valor_comissao = _arred(base * percentual / 100)
        if valor_comissao <= 0:
            continue
        nome = repo.buscar_nome_usuario(uid, conn) or "Profissional"
        comissao_id = repo.criar_transacao(
            {
                "tipo": "despesa",
                "categoria_id": categoria_comissoes_id,
                "usuario_id": uid,
                "transacao_origem_id": transacao_id,
                "criado_por": usuario_id,
                "descricao": f"Comissão — {nome} — {descricao_receita}",
                "valor": valor_comissao,
                "data_vencimento": data_pagamento,
                "status": "pendente",
            },
            conn,
        )
        depois = dict(repo.buscar_transacao_por_id(comissao_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "transacao_financeira", comissao_id, depois=depois)


def estornar(transacao_id: int, conn: sqlite3.Connection, usuario_id: int, papel: str, origem: str = "ui") -> None:
    if papel != "administrador":
        raise ValueError("Apenas administrador pode estornar um recebimento.")
    existente = repo.buscar_transacao_por_id(transacao_id, conn)
    if not existente:
        raise ValueError("Lançamento não encontrado.")
    if existente["status"] != "pago":
        raise ValueError("Apenas lançamentos pagos podem ser estornados.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Relê dentro da trava (FIN-03): evita duplo estorno/estorno concorrente
        # com pagamento de comissão derivada.
        antes = repo.buscar_transacao_por_id(transacao_id, conn)
        if not antes or antes["status"] != "pago":
            raise ValueError("Apenas lançamentos pagos podem ser estornados.")
        comissoes = repo.buscar_comissoes_derivadas(transacao_id, conn)
        if any(c["status"] == "pago" for c in comissoes):
            raise ValueError("Existe comissão derivada já paga — ajuste manualmente antes de estornar.")
        antes = dict(antes)
        repo.cancelar_comissoes_pendentes_derivadas(transacao_id, conn)
        repo.estornar(transacao_id, conn)
        depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "transacao_financeira",
            transacao_id,
            antes=antes,
            depois=depois,
            origem=origem,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def cancelar(transacao_id: int, conn: sqlite3.Connection, usuario_id: int, cancelar_futuras: bool = False) -> None:
    existente = repo.buscar_transacao_por_id(transacao_id, conn)
    if not existente:
        raise ValueError("Lançamento não encontrado.")
    if existente["status"] == "cancelado":
        raise ValueError("Lançamento já está cancelado.")
    if existente["status"] == "pago":
        raise ValueError("Lançamento pago não pode ser cancelado — estorne antes.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Relê dentro da trava (FIN-03): evita cancelamento concorrente com baixa.
        antes = repo.buscar_transacao_por_id(transacao_id, conn)
        if not antes or antes["status"] == "cancelado":
            raise ValueError("Lançamento já está cancelado.")
        if antes["status"] == "pago":
            raise ValueError("Lançamento pago não pode ser cancelado — estorne antes.")
        _recusar_com_cobranca_em_aberto(antes, "cancelar")
        antes = dict(antes)
        repo.cancelar(transacao_id, conn)
        depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
        auditoria.registrar(
            conn, usuario_id, "SOFT_DELETE", "transacao_financeira", transacao_id, antes=antes, depois=depois
        )
        if cancelar_futuras and existente["grupo_parcela"]:
            futuras = repo.listar_parcelas_futuras(existente["grupo_parcela"], existente["parcela_numero"], conn)
            for futura in futuras:
                if futura["status"] == "pago":
                    continue
                if tem_cobranca_em_aberto(futura):
                    raise AcaoNaoPermitidaError(
                        f"A parcela {futura['parcela_numero']}/{futura['parcela_total']} tem uma cobrança em aberto no "
                        "Asaas. Use 'Limpar cobrança' nessa parcela antes de cancelar as parcelas futuras."
                    )
                antes_f = dict(futura)
                repo.cancelar(futura["id"], conn)
                depois_f = dict(repo.buscar_transacao_por_id(futura["id"], conn))
                auditoria.registrar(
                    conn,
                    usuario_id,
                    "SOFT_DELETE",
                    "transacao_financeira",
                    futura["id"],
                    antes=antes_f,
                    depois=depois_f,
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Lote de convênio (4.2)
# ----------------------------------------------------------------------------


def listar_elegiveis_lote(
    operadora_id: int, data_inicio: str | None, data_fim: str | None, conn: sqlite3.Connection
) -> list[dict]:
    if not operadora_id:
        raise ValueError("Selecione a operadora.")
    return [dict(r) for r in repo.listar_agendamentos_elegiveis_lote(operadora_id, data_inicio, data_fim, conn)]


def montar_lote(
    operadora_id: int,
    agendamento_ids: list[int],
    valor_total: float,
    data_vencimento: str,
    descricao: str | None,
    conn: sqlite3.Connection,
    usuario_id: int,
) -> int:
    if not operadora_id:
        raise ValueError("Selecione a operadora.")
    if not agendamento_ids:
        raise ValueError("Selecione ao menos um agendamento.")
    agendamento_ids = list(dict.fromkeys(agendamento_ids))
    valor_total = _conferir_valor(valor_total, "Informe um valor total maior que zero.")
    if not data_vencimento:
        raise ValueError("Informe a data de vencimento.")
    conferir_data(data_vencimento, "data de vencimento")
    operadora = repo.buscar_operadora_por_id(operadora_id, conn)
    if not operadora:
        raise ValueError("Operadora não encontrada.")
    if not operadora["ativo"]:
        raise ValueError("Operadora inativa não pode receber novos lotes.")
    categoria_id = repo.buscar_categoria_atendimentos_id(conn)
    descricao = (descricao or "").strip() or f"Lote {operadora['nome']}"
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado a operadora depois da conferência de cima.
        operadora = repo.buscar_operadora_por_id(operadora_id, conn)
        if not operadora:
            raise ValueError("Operadora não encontrada.")
        if not operadora["ativo"]:
            raise ValueError("Operadora inativa não pode receber novos lotes.")
        for agendamento_id in agendamento_ids:
            # Item 25.12: as mesmas condições de listar_agendamentos_elegiveis_lote; a tela pode ter ficado aberta.
            ag = repo.buscar_agendamento_basico(agendamento_id, conn)
            if (
                not ag
                or ag["tipo"] != "atendimento"
                or ag["status"] != "concluido"
                or ag["operadora_id"] != operadora_id
            ):
                raise ValueError(
                    "Um dos agendamentos selecionados não é mais um atendimento concluído desta operadora. "
                    "Confira a lista e envie de novo."
                )
            if repo.buscar_transacao_ativa_por_agendamento(agendamento_id, conn):
                raise ValueError("Um dos agendamentos selecionados já possui receita ativa vinculada.")
        transacao_id = repo.criar_transacao(
            {
                "tipo": "receita",
                "categoria_id": categoria_id,
                "operadora_id": operadora_id,
                "criado_por": usuario_id,
                "descricao": descricao,
                "valor": valor_total,
                "data_vencimento": data_vencimento,
                "forma_pagamento": "convenio",
            },
            conn,
        )
        for agendamento_id in agendamento_ids:
            repo.vincular_agendamento(transacao_id, agendamento_id, conn)
        depois = dict(repo.buscar_transacao_por_id(transacao_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "transacao_financeira", transacao_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValueError("Um dos agendamentos selecionados já possui receita ativa vinculada.") from None
    except Exception:
        conn.rollback()
        raise
    return transacao_id


# ----------------------------------------------------------------------------
# Comissões — consulta e pagamento em lote por profissional
# ----------------------------------------------------------------------------


def listar_comissoes_agrupadas(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in repo.listar_comissoes_pendentes_agrupadas(conn)]


def listar_comissoes_usuario(
    usuario_id: int,
    conn: sqlite3.Connection,
    status: str | None = None,
    page: int = 1,
    por_pagina: int = PAGE_SIZE_PADRAO,
    primeiro_registro: int | None = None,
) -> dict:
    total = repo.contar_comissoes_usuario(conn, usuario_id, status)
    pag = paginar(total, page, por_pagina, primeiro_registro=primeiro_registro)
    itens = repo.listar_comissoes_usuario(conn, usuario_id, status, offset=pag["offset"], limit=por_pagina)
    return {"itens": [dict(r) for r in itens], "paginacao": pag}


def pagar_comissoes_usuario(usuario_id_profissional: int, conn: sqlite3.Connection, usuario_id_ator: int) -> int:
    pendentes = repo.listar_comissoes_pendentes_usuario(usuario_id_profissional, conn)
    if not pendentes:
        raise ValueError("Não há comissões pendentes para este profissional.")
    hoje = _hoje()
    conn.execute("BEGIN IMMEDIATE")
    pagas = 0
    try:
        # Item 1.6: outro pedido pode ter mudado as comissões pendentes depois da conferência de cima.
        if not repo.listar_comissoes_pendentes_usuario(usuario_id_profissional, conn):
            raise ValueError("Não há comissões pendentes para este profissional.")
        for comissao in pendentes:
            # Relê dentro da trava (FIN-03): ignora comissão que deixou de estar
            # pendente entre a listagem e a trava (ex.: estornada nesse intervalo).
            atual = repo.buscar_transacao_por_id(comissao["id"], conn)
            if not atual or atual["status"] != "pendente":
                continue
            antes = dict(atual)
            forma = atual["forma_pagamento"] or "outros"
            repo.dar_baixa(comissao["id"], hoje, forma, conn)
            depois = dict(repo.buscar_transacao_por_id(comissao["id"], conn))
            auditoria.registrar(
                conn, usuario_id_ator, "UPDATE", "transacao_financeira", comissao["id"], antes=antes, depois=depois
            )
            pagas += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return pagas


# ----------------------------------------------------------------------------
# Painel financeiro
# ----------------------------------------------------------------------------


def _resolver_periodo(periodo: str, hoje: str) -> tuple[str | None, str | None]:
    d = date.fromisoformat(hoje)
    if periodo == "hoje":
        return hoje, hoje
    if periodo == "semana":
        inicio = d - timedelta(days=d.weekday())
        fim = inicio + timedelta(days=6)
        return inicio.isoformat(), fim.isoformat()
    if periodo == "mes":
        inicio = d.replace(day=1)
        ultimo_dia = calendar.monthrange(d.year, d.month)[1]
        fim = d.replace(day=ultimo_dia)
        return inicio.isoformat(), fim.isoformat()
    return None, None


def obter_painel(periodo: str, conn: sqlite3.Connection) -> dict:
    hoje = _hoje()
    data_inicio, data_fim = _resolver_periodo(periodo, hoje)
    a_receber = _arred(repo.somar_pendentes_por_tipo("receita", data_inicio, data_fim, conn))
    a_pagar = _arred(repo.somar_pendentes_por_tipo("despesa", data_inicio, data_fim, conn))
    saldo = _arred(a_receber - a_pagar)
    margem = None if a_receber == 0 else round((saldo / a_receber) * 100, 1)
    return {
        "a_receber": a_receber,
        "a_pagar": a_pagar,
        "saldo": saldo,
        "margem": margem,
        "vencimentos_receber": [dict(r) for r in repo.listar_vencimentos_dia("receita", hoje, conn)],
        "vencimentos_pagar": [dict(r) for r in repo.listar_vencimentos_dia("despesa", hoje, conn)],
        "comissoes_pendentes": listar_comissoes_agrupadas(conn),
    }
