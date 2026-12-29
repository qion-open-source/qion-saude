import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import UploadFile

from app.repositories import atendimento as repo
from app.repositories import calendario as cal_repo
from app.repositories import financeiro as repo_financeiro
from app.services import arquivos_util, auditoria
from app.services import documentos as svc_documentos
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services import profissional as svc_prof
from app.services._validacao_utils import conferir_data_hora
from app.services.recusas import AcaoNaoPermitidaError, RegistroNaoEncontradoError
from app.sync.paths_frozen import pasta_quion
from app.utils import agora as _agora
from app.utils import fmt_data, formatar_nome_curto
from app.whatsapp.finalidades import finalidade_label
from app.whatsapp.phone_validator import is_valido as _is_valido

_log = logging.getLogger(__name__)


def _pasta_anexos() -> Path:
    return pasta_quion() / "anexos"


MSG_AGENDAMENTO_ALTERADO = "O agendamento foi alterado enquanto você editava. Abra a tela de novo e tente outra vez."
_MSG_OPERADORA_COM_RECEITA = (
    "A operadora não pode mudar enquanto o atendimento tiver uma receita ativa. "
    "Cancele a receita no Financeiro (se já foi paga, estorne antes) e tente de novo."
)


# Horário já ocupado por outro agendamento — router mapeia para HTTP 409.
class ConflitoAgendamentoError(ValueError):
    pass


# Item 1.123: status que não deixa editar ou remover o serviço do agendamento — router mapeia para HTTP 409.
class ServicoNaoPermitidoError(ValueError):
    pass


_STATUS_TRANSICOES = {
    "agendado": {"confirmado", "faltou", "em_espera", "remarcado", "desmarcado", "cancelado"},
    "confirmado": {"faltou", "em_espera", "cancelado", "desmarcado"},
    "em_espera": {"em_atendimento", "faltou", "concluido"},
    "em_atendimento": {"concluido", "faltou"},
    "concluido": set(),
    "faltou": {"agendado"},
    "remarcado": set(),
    "desmarcado": set(),
    "cancelado": set(),
}

_STATUS_TRANSICOES_COMPROMISSO = {
    "agendado": {"concluido", "remarcado", "desmarcado", "cancelado"},
}

_STATUS_ATIVOS = ("agendado", "confirmado", "em_espera", "em_atendimento")


def _calcular_agendado_para_lembrete(data_hora_inicio: str, conn: sqlite3.Connection) -> str:
    """Retorna o datetime ISO para o lembrete (D4): D-1 no mesmo horário do
    atendimento; se D-1 cair em fim de semana ou feriado, envia no próprio
    D-1 às 12:01 — sem recuar para o dia útil anterior."""
    dt = datetime.fromisoformat(data_hora_inicio)
    d1 = dt - timedelta(days=1)
    data_str = d1.date().isoformat()
    dia_semana = d1.weekday()  # 5=sáb, 6=dom
    bloqueado = cal_repo.datas_bloqueadas(data_str, data_str, conn)
    if dia_semana >= 5 or data_str in bloqueado:
        return data_str + "T12:01:00"

    return d1.strftime(f"%Y-%m-%dT{dt.strftime('%H:%M')}:00")


def _fmt_data_hora_atendimento(data_hora_iso: str) -> str:
    try:
        dt = datetime.fromisoformat(data_hora_iso)
    except (ValueError, TypeError):
        return data_hora_iso or ""
    return f"{fmt_data(data_hora_iso)} às {dt.strftime('%H:%M')}"


def _variaveis_confirmacao_lembrete(ag: dict, conn: sqlite3.Connection) -> list[str]:
    """Contrato E1 (confirmacao_agendamento/lembrete_consulta): nome do
    paciente, data/hora do atendimento, nome do profissional e endereço da
    clínica (PJ ativa ou PF do administrador ativo)."""
    profissional = formatar_nome_curto(ag.get("profissional_nome") or "")
    if ag.get("profissional_identidade"):
        profissional += f" — {ag['profissional_identidade']}"
    clinica = svc_documentos.resolver_clinica_mensagem(ag["usuario_id"], conn)
    return [
        ag.get("paciente_nome") or "",
        _fmt_data_hora_atendimento(ag["data_hora_inicio"]),
        profissional,
        clinica["endereco"],
    ]


def enfileirar_mensagens_agendamento(
    agendamento_id: int,
    paciente_id: int,
    data_hora_inicio: str,
    conn: sqlite3.Connection,
    *,
    confirmacao: bool = True,
) -> int:
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag or not ag["paciente_telefone"]:
        return 0
    # Item 25.2: atendimento que já começou (registro depois do fato) não avisa o paciente.
    if datetime.fromisoformat(data_hora_inicio).replace(tzinfo=None) <= _agora():
        return 0

    variaveis = _variaveis_confirmacao_lembrete(dict(ag), conn)
    enfileiradas = 0
    # Mensagem imediata de confirmação de agendamento (a importação pede só o lembrete, item 1.9)
    if confirmacao and repo.enfileirar_mensagem(
        ag["usuario_id"],
        ag["pessoa_id"],
        ag["paciente_telefone"],
        "agendamento",
        agendamento_id,
        None,
        conn,
        variaveis,
    ):
        enfileiradas += 1
    # Lembrete programado
    agendado_para = _calcular_agendado_para_lembrete(data_hora_inicio, conn)
    # Item 25.2: com a hora do lembrete já passada, ele sairia junto com a confirmação; sem confirmação, ele fica.
    if enfileiradas and datetime.fromisoformat(agendado_para) <= _agora():
        return enfileiradas
    if repo.enfileirar_mensagem(
        ag["usuario_id"],
        ag["pessoa_id"],
        ag["paciente_telefone"],
        "lembrete",
        agendamento_id,
        agendado_para,
        conn,
        variaveis,
    ):
        enfileiradas += 1
    return enfileiradas


def agendar(
    usuario_id: int,
    dados: dict,
    servicos: list[dict],
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> int:
    tipo = dados.get("tipo", "atendimento")
    # Item 1.117: o banco só aceita estes dois tipos (CHECK de agendamentos).
    if tipo not in ("atendimento", "compromisso"):
        raise ValueError("Tipo de agendamento inválido.")
    paciente_id = dados.get("paciente_id")
    inicio = conferir_data_hora(dados["data_hora_inicio"], "início")
    fim = conferir_data_hora(dados["data_hora_fim"], "fim")

    if inicio >= fim:
        raise ValueError("data_hora_inicio deve ser anterior a data_hora_fim")

    if tipo == "atendimento":
        if not paciente_id:
            raise ValueError("Paciente é obrigatório para atendimento")
        svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)
    else:
        if not (dados.get("observacoes") or "").strip():
            raise ValueError("Observações é obrigatório para compromisso")
        paciente_id = None

    for sv in servicos:
        if sv.get("quantidade", 1) <= 0:
            raise ValueError("quantidade deve ser maior que zero")
        if sv.get("valor", 0.0) < 0:
            raise ValueError("valor não pode ser negativo")

    eleg = svc_prof.verificar_elegibilidade(usuario_id, conn)
    if not eleg["tem_dados_profissionais"]:
        raise ValueError("Profissional sem dados profissionais cadastrados. Cadastre em Dados Profissionais.")
    if not eleg["tem_horarios"]:
        raise ValueError("Profissional sem horários de atendimento cadastrados. Cadastre em Horários.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mesclado o paciente depois da conferência de cima.
        if tipo == "atendimento":
            svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)
        data = inicio[:10]
        datas_bloq = cal_repo.datas_bloqueadas(data, data, conn)
        if data in datas_bloq:
            raise ValueError(f"Data {data} está bloqueada no calendário (feriado/recesso)")

        if not repo.verificar_horario_trabalho(usuario_id, inicio, fim, conn):
            raise ValueError("O horário está fora do expediente configurado")

        if repo.verificar_conflito_usuario(usuario_id, inicio, fim, None, conn):
            raise ConflitoAgendamentoError("Conflito de horário com outro agendamento do usuário")

        if tipo == "atendimento" and paciente_id:
            if repo.verificar_conflito_paciente(paciente_id, inicio, fim, None, conn):
                raise ConflitoAgendamentoError("Paciente já possui atendimento ativo nesse horário")

        ag_id = repo.criar_agendamento(
            {**dados, "usuario_id": usuario_id, "paciente_id": paciente_id, "tipo": tipo},
            conn,
        )
        for sv in servicos:
            repo.adicionar_servico(ag_id, sv["servico_id"], sv.get("quantidade", 1), sv.get("valor", 0.0), conn)
        depois = dict(repo.buscar_agendamento_por_id(ag_id, conn))
        depois["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(ag_id, conn)]
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else usuario_id,
            "CREATE",
            "agendamentos",
            ag_id,
            depois=depois,
        )

        if tipo == "atendimento" and paciente_id:
            enfileirar_mensagens_agendamento(ag_id, paciente_id, inicio, conn)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return ag_id


def atualizar(
    agendamento_id: int,
    dados: dict,
    servicos: list[dict],
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> None:
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ValueError("Agendamento não encontrado")

    _STATUS_BLOQUEIO_TOTAL = {"concluido", "faltou", "remarcado", "desmarcado", "cancelado"}
    _STATUS_SO_OBS = {"em_atendimento"}
    _STATUS_OBS_E_SERVICOS = {"agendado", "confirmado", "em_espera"}

    status = ag["status"]
    if status in _STATUS_BLOQUEIO_TOTAL:
        raise ValueError(f"Não é possível editar agendamento com status '{status}'")

    inicio = (dados.get("data_hora_inicio") or "").strip() or ag["data_hora_inicio"]
    fim = (dados.get("data_hora_fim") or "").strip() or ag["data_hora_fim"]
    dados["data_hora_inicio"] = inicio
    dados["data_hora_fim"] = fim

    if status in _STATUS_SO_OBS or status in _STATUS_OBS_E_SERVICOS:
        # Campos de horário/paciente/tipo são imutáveis após criação
        if inicio != ag["data_hora_inicio"] or fim != ag["data_hora_fim"]:
            raise ValueError("Início e Fim não podem ser alterados neste status")

    if inicio >= fim:
        raise ValueError("data_hora_inicio deve ser anterior a data_hora_fim")

    horario_alterado = inicio != ag["data_hora_inicio"] or fim != ag["data_hora_fim"]

    if status not in _STATUS_SO_OBS:
        for sv in servicos:
            if sv.get("quantidade", 1) <= 0:
                raise ValueError("quantidade deve ser maior que zero")
            if sv.get("valor", 0.0) < 0:
                raise ValueError("valor não pode ser negativo")

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o status ou o horário depois da conferência de cima.
        atual = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not atual:
            raise ValueError("Agendamento não encontrado")
        if any(atual[campo] != ag[campo] for campo in ("status", "data_hora_inicio", "data_hora_fim")):
            raise ValueError(MSG_AGENDAMENTO_ALTERADO)
        # Item 25.24: o atendimento reaberto ficaria no lote de uma operadora que não é mais a dele.
        if atual["operadora_id"] != dados.get("operadora_id"):
            if repo_financeiro.buscar_transacao_ativa_por_agendamento(agendamento_id, conn):
                raise ValueError(_MSG_OPERADORA_COM_RECEITA)
        if horario_alterado:
            data = inicio[:10]
            datas_bloq = cal_repo.datas_bloqueadas(data, data, conn)
            if data in datas_bloq:
                raise ValueError(f"Data {data} está bloqueada no calendário (feriado/recesso)")

            if not repo.verificar_horario_trabalho(ag["usuario_id"], inicio, fim, conn):
                raise ValueError("O horário está fora do expediente configurado")

            if repo.verificar_conflito_usuario(ag["usuario_id"], inicio, fim, agendamento_id, conn):
                raise ConflitoAgendamentoError("Conflito de horário com outro agendamento do usuário")

            if ag["tipo"] == "atendimento" and ag["paciente_id"]:
                if repo.verificar_conflito_paciente(ag["paciente_id"], inicio, fim, agendamento_id, conn):
                    raise ConflitoAgendamentoError("Paciente já possui atendimento ativo nesse horário")

        antes = dict(ag)
        antes["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        repo.atualizar_agendamento(agendamento_id, dados, conn)
        operadora_antes = ag["operadora_id"]
        operadora_depois = dados.get("operadora_id")
        if status in _STATUS_SO_OBS and operadora_antes != operadora_depois:
            if operadora_depois is not None:
                repo.zerar_valores_servicos(agendamento_id, conn)
            else:
                repo.propagar_valores_catalogo_pendentes(agendamento_id, conn)
        if status not in _STATUS_SO_OBS:
            # Item 1.105: a tela não envia quantidade nem valor; o serviço já lançado mantém os gravados.
            gravados = {s["servico_id"]: s for s in antes["servicos"]}
            repo.remover_todos_servicos(agendamento_id, conn)
            for sv in servicos:
                atual_sv = gravados.get(sv["servico_id"])
                quantidade = atual_sv["quantidade"] if atual_sv else sv.get("quantidade", 1)
                if atual_sv and operadora_antes == operadora_depois:
                    valor = atual_sv["valor_unitario"]
                else:
                    valor = sv.get("valor", 0.0)
                repo.adicionar_servico(agendamento_id, sv["servico_id"], quantidade, valor, conn)
        depois = dict(repo.buscar_agendamento_por_id(agendamento_id, conn))
        depois["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"],
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes=antes,
            depois=depois,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _como_data_hora(valor: str) -> datetime:
    return datetime.fromisoformat(valor).replace(tzinfo=None)


def mover(
    agendamento_id: int,
    novo_inicio: str,
    novo_fim: str,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> dict:
    """Drag-and-drop: move agendamento para novo horário, revalidando todas as regras."""
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado")
    if ag["status"] not in ("agendado", "confirmado"):
        raise AcaoNaoPermitidaError("Somente agendamentos com status 'agendado' ou 'confirmado' podem ser movidos")
    conferir_data_hora(novo_inicio, "novo início")
    conferir_data_hora(novo_fim, "novo fim")

    if datetime.fromisoformat(novo_inicio).replace(tzinfo=None) < _agora():
        raise ValueError("Não é possível mover um agendamento para um horário no passado")

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o agendamento depois da conferência de cima.
        atual = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if atual["status"] not in ("agendado", "confirmado"):
            raise AcaoNaoPermitidaError("Somente agendamentos com status 'agendado' ou 'confirmado' podem ser movidos")

        data = novo_inicio[:10]
        datas_bloq = cal_repo.datas_bloqueadas(data, data, conn)
        if data in datas_bloq:
            raise ValueError(f"Data {data} está bloqueada no calendário (feriado/recesso)")

        if not repo.verificar_horario_trabalho(ag["usuario_id"], novo_inicio, novo_fim, conn):
            raise ValueError("O horário de destino está fora do expediente configurado")

        if repo.verificar_conflito_usuario(ag["usuario_id"], novo_inicio, novo_fim, agendamento_id, conn):
            raise ConflitoAgendamentoError("Conflito de horário com outro agendamento")

        if ag["tipo"] == "atendimento" and ag["paciente_id"]:
            if repo.verificar_conflito_paciente(ag["paciente_id"], novo_inicio, novo_fim, agendamento_id, conn):
                raise ConflitoAgendamentoError("Paciente já possui atendimento ativo nesse horário")

        antes = dict(ag)
        # Item 1.105: mover não envia operadora nem observações; ficam as gravadas, lidas na transação.
        repo.atualizar_agendamento(
            agendamento_id,
            {
                "data_hora_inicio": novo_inicio,
                "data_hora_fim": novo_fim,
                "observacoes": atual["observacoes"],
                "operadora_id": atual["operadora_id"],
            },
            conn,
        )
        # Item 19.170: as mensagens só levam o início; mudar só o fim não reenvia a confirmação.
        inicio_mudou = _como_data_hora(novo_inicio) != _como_data_hora(atual["data_hora_inicio"])
        if inicio_mudou:
            repo.cancelar_mensagens_agendamento(agendamento_id, conn)
        depois = dict(repo.buscar_agendamento_por_id(agendamento_id, conn))
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"],
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes=antes,
            depois=depois,
        )

        if inicio_mudou and ag["tipo"] == "atendimento" and ag["paciente_id"]:
            enfileirar_mensagens_agendamento(agendamento_id, ag["paciente_id"], novo_inicio, conn)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"movido": True, "novo_inicio": novo_inicio, "novo_fim": novo_fim}


def converter_tipo(
    agendamento_id: int,
    novo_tipo: str,
    paciente_id: int | None,
    observacoes: str | None,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> None:
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado")
    if ag["status"] != "agendado":
        raise AcaoNaoPermitidaError("Conversão de tipo permitida apenas em status 'agendado'")

    if novo_tipo not in ("atendimento", "compromisso"):
        raise ValueError("Tipo inválido")
    if ag["tipo"] == novo_tipo:
        raise AcaoNaoPermitidaError(f"Agendamento já é do tipo '{novo_tipo}'")

    if novo_tipo == "compromisso":
        if not (observacoes or "").strip():
            raise ValueError("observacoes é obrigatório ao converter para compromisso")

    if novo_tipo == "atendimento":
        if not paciente_id:
            raise ValueError("paciente_id é obrigatório ao converter para atendimento")
        svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o agendamento ou mesclado o paciente.
        ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if ag["status"] != "agendado":
            raise AcaoNaoPermitidaError("Conversão de tipo permitida apenas em status 'agendado'")
        if ag["tipo"] == novo_tipo:
            raise AcaoNaoPermitidaError(f"Agendamento já é do tipo '{novo_tipo}'")
        if novo_tipo == "atendimento":
            svc_mesclagem.recusar_cadastro_mesclado(conn, paciente_id=paciente_id)
        antes = dict(ag)
        antes["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        if novo_tipo == "compromisso":
            repo.remover_todos_servicos(agendamento_id, conn)
            repo.cancelar_mensagens_agendamento(agendamento_id, conn)
            # Item 1.108 (S2): o motivo do modal entra depois das observações gravadas, sem apagá-las.
            anteriores = (ag["observacoes"] or "").strip()
            obs = f"{anteriores}\n{observacoes}" if anteriores else observacoes
            repo.atualizar_tipo_e_paciente(agendamento_id, "compromisso", None, obs, conn)
        else:
            if repo.verificar_conflito_paciente(
                paciente_id, ag["data_hora_inicio"], ag["data_hora_fim"], agendamento_id, conn
            ):
                raise ConflitoAgendamentoError("Paciente já possui atendimento ativo nesse horário")
            # Item 1.105: o modal de converter em atendimento não tem observações; ficam as gravadas.
            obs = observacoes if observacoes is not None else ag["observacoes"]
            repo.atualizar_tipo_e_paciente(agendamento_id, "atendimento", paciente_id, obs, conn)
            enfileirar_mensagens_agendamento(agendamento_id, paciente_id, ag["data_hora_inicio"], conn)
        depois = dict(repo.buscar_agendamento_por_id(agendamento_id, conn))
        depois["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"],
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes=antes,
            depois=depois,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def remarcar(
    agendamento_id: int,
    novo_inicio: str,
    novo_fim: str,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> int:
    """Marca o agendamento atual como 'remarcado' e cria um novo no novo horário."""
    conferir_data_hora(novo_inicio, "novo início")
    conferir_data_hora(novo_fim, "novo fim")
    if novo_inicio >= novo_fim:
        raise ValueError("data_hora_inicio deve ser anterior a data_hora_fim")

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Leitura do status dentro da transação: evita que duas chamadas concorrentes
        # (duplo clique) leiam ambas status='agendado' e criem agendamento duplicado.
        ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if ag["status"] not in ("agendado", "confirmado"):
            raise AcaoNaoPermitidaError("Apenas agendamentos 'agendado' ou 'confirmado' podem ser remarcados")

        servicos_atuais = repo.listar_servicos_agendamento(agendamento_id, conn)

        data = novo_inicio[:10]
        datas_bloq = cal_repo.datas_bloqueadas(data, data, conn)
        if data in datas_bloq:
            raise ValueError(f"Data {data} está bloqueada no calendário (feriado/recesso)")

        if not repo.verificar_horario_trabalho(ag["usuario_id"], novo_inicio, novo_fim, conn):
            raise ValueError("O horário de destino está fora do expediente configurado")

        if repo.verificar_conflito_usuario(ag["usuario_id"], novo_inicio, novo_fim, None, conn):
            raise ConflitoAgendamentoError("Conflito de horário com outro agendamento do usuário")

        if ag["tipo"] == "atendimento" and ag["paciente_id"]:
            if repo.verificar_conflito_paciente(ag["paciente_id"], novo_inicio, novo_fim, None, conn):
                raise ConflitoAgendamentoError("Paciente já possui atendimento ativo nesse horário")

        antes = dict(ag)
        repo.cancelar_mensagens_agendamento(agendamento_id, conn)
        repo.atualizar_status(agendamento_id, "remarcado", conn)
        _ator = ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"]
        depois = dict(repo.buscar_agendamento_por_id(agendamento_id, conn))
        auditoria.registrar(conn, _ator, "UPDATE", "agendamentos", agendamento_id, antes=antes, depois=depois)

        novo_id = repo.criar_agendamento(
            {
                "usuario_id": ag["usuario_id"],
                "paciente_id": ag["paciente_id"],
                "tipo": ag["tipo"],
                "data_hora_inicio": novo_inicio,
                "data_hora_fim": novo_fim,
                "observacoes": ag["observacoes"],
                # Item 1.105: o novo agendamento leva a operadora do remarcado.
                "operadora_id": ag["operadora_id"],
            },
            conn,
        )
        for sv in servicos_atuais:
            repo.adicionar_servico(novo_id, sv["servico_id"], sv["quantidade"], sv["valor_unitario"], conn)
        # Item 1.112: mover, não copiar — duas linhas para o mesmo arquivo e excluir uma apagaria a outra.
        for anexo in repo.listar_anexos(agendamento_id, conn):
            repo.mover_anexo(anexo["id"], novo_id, conn)
            auditoria.registrar(
                conn,
                _ator,
                "UPDATE",
                "agendamento_anexos",
                anexo["id"],
                antes={"agendamento_id": agendamento_id},
                depois={"agendamento_id": novo_id},
            )
        depois_novo = dict(repo.buscar_agendamento_por_id(novo_id, conn))
        depois_novo["servicos"] = [dict(s) for s in repo.listar_servicos_agendamento(novo_id, conn)]
        auditoria.registrar(conn, _ator, "CREATE", "agendamentos", novo_id, depois=depois_novo)

        if ag["tipo"] == "atendimento" and ag["paciente_id"]:
            enfileirar_mensagens_agendamento(novo_id, ag["paciente_id"], novo_inicio, conn)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return novo_id


def transicionar_status(
    agendamento_id: int, novo_status: str, conn: sqlite3.Connection, ator_usuario_id: int | None = None
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")

        if ag["tipo"] == "compromisso":
            mapa = _STATUS_TRANSICOES_COMPROMISSO
        else:
            mapa = _STATUS_TRANSICOES
        permitidos = mapa.get(ag["status"], set())
        if novo_status not in permitidos:
            raise AcaoNaoPermitidaError(
                f"Transição inválida: '{ag['status']}' → '{novo_status}'. Permitidas: {sorted(permitidos) or 'nenhuma'}"
            )

        if novo_status == "em_atendimento" and ag["tipo"] == "atendimento":
            if repo.contar_servicos(agendamento_id, conn) == 0:
                raise AcaoNaoPermitidaError("É necessário ao menos um serviço para iniciar o atendimento")

        antes = dict(ag)
        repo.atualizar_status(agendamento_id, novo_status, conn)

        if novo_status in {"cancelado", "desmarcado", "faltou", "remarcado"}:
            repo.cancelar_mensagens_agendamento(agendamento_id, conn)

        depois = dict(repo.buscar_agendamento_por_id(agendamento_id, conn))
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"],
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes=antes,
            depois=depois,
        )

        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reenviar_mensagem(
    agendamento_id: int, tipo_mensagem: str, conn: sqlite3.Connection, ator_usuario_id: int | None = None
) -> None:
    """Reenvio manual de mensagem de agendamento ou lembrete."""
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise RegistroNaoEncontradoError("Agendamento não encontrado")
    if ag["tipo"] != "atendimento":
        raise AcaoNaoPermitidaError("Reenvio de mensagem disponível apenas para atendimentos")
    if not ag["paciente_telefone"]:
        raise AcaoNaoPermitidaError("Paciente sem telefone cadastrado")

    if tipo_mensagem not in ("agendamento", "lembrete"):
        raise ValueError("tipo_mensagem inválido. Use 'agendamento' ou 'lembrete'")

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter mudado o agendamento depois da conferência de cima.
        ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
        if not ag:
            raise RegistroNaoEncontradoError("Agendamento não encontrado")
        if ag["tipo"] != "atendimento":
            raise AcaoNaoPermitidaError("Reenvio de mensagem disponível apenas para atendimentos")
        if not ag["paciente_telefone"]:
            raise AcaoNaoPermitidaError("Paciente sem telefone cadastrado")
        agora = _agora()
        if tipo_mensagem == "agendamento":
            if ag["status"] not in ("agendado", "confirmado"):
                raise AcaoNaoPermitidaError(
                    "Reenvio de agendamento permitido apenas nos status 'agendado' ou 'confirmado'"
                )
        else:
            if ag["status"] != "agendado":
                raise AcaoNaoPermitidaError("Reenvio de lembrete permitido apenas no status 'agendado'")
        # D5: regra unificada para confirmação e lembrete — reenvio permitido
        # apenas enquanto agora <= início - 1h.
        dt_inicio = datetime.fromisoformat(ag["data_hora_inicio"])
        if agora > dt_inicio - timedelta(hours=1):
            raise AcaoNaoPermitidaError("Reenvio permitido apenas até 1 hora antes do início do atendimento")
        agendado_para = None
        if tipo_mensagem == "lembrete":
            agendado_para = _calcular_agendado_para_lembrete(ag["data_hora_inicio"], conn)
        variaveis = _variaveis_confirmacao_lembrete(dict(ag), conn)
        enfileirado = repo.enfileirar_mensagem(
            ag["usuario_id"],
            ag["pessoa_id"],
            ag["paciente_telefone"],
            tipo_mensagem,
            agendamento_id,
            agendado_para,
            conn,
            variaveis,
        )
        if not enfileirado:
            finalidade = "confirmacao_agendamento" if tipo_mensagem == "agendamento" else "lembrete_consulta"
            raise AcaoNaoPermitidaError(
                f"Nenhum modelo aprovado vinculado à finalidade '{finalidade_label(finalidade)}'"
            )
        auditoria.registrar(
            conn,
            ator_usuario_id if ator_usuario_id is not None else ag["usuario_id"],
            "UPDATE",
            "agendamentos",
            agendamento_id,
            depois={"reenvio_mensagem": tipo_mensagem},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def calcular_slots_disponiveis(usuario_id: int, data: str, duracao_min: int, conn: sqlite3.Connection) -> list[dict]:
    if duracao_min <= 0:
        raise ValueError("duracao_min deve ser maior que zero")
    if data in cal_repo.datas_bloqueadas(data, data, conn):
        return []
    horarios = repo.buscar_horarios_dia(usuario_id, data, conn)
    if not horarios:
        return []
    agendados = repo.buscar_agendamentos_por_data(usuario_id, data, conn)
    ocupados = [(r["data_hora_inicio"][11:16], r["data_hora_fim"][11:16]) for r in agendados]
    slots: list[dict] = []
    for horario in horarios:
        h, m = map(int, horario["hora_inicio"].split(":"))
        fim_h, fim_m = map(int, horario["hora_fim"].split(":"))
        atual_min = h * 60 + m
        fim_min = fim_h * 60 + fim_m
        while atual_min + duracao_min <= fim_min:
            slot_ini = f"{atual_min // 60:02d}:{atual_min % 60:02d}"
            slot_fim_m = atual_min + duracao_min
            slot_fim = f"{slot_fim_m // 60:02d}:{slot_fim_m % 60:02d}"
            livre = all(slot_fim <= oc[0] or slot_ini >= oc[1] for oc in ocupados)
            slots.append({"hora_inicio": slot_ini, "hora_fim": slot_fim, "livre": livre})
            atual_min += duracao_min
    return slots


async def salvar_anexos(
    agendamento_id: int,
    paciente_id: int,
    usuario_id: int,
    arquivos: list[UploadFile],
    conn: sqlite3.Connection,
) -> list[dict]:
    pasta_paciente = _pasta_anexos() / str(paciente_id)
    inseridos = []
    for arquivo in arquivos:
        conteudo = await arquivo.read()
        mime = arquivos_util.resolver_mime(arquivo.content_type or "", arquivo.filename or "")
        salvo = arquivos_util.salvar_bytes(conteudo, mime, arquivo.filename or "", pasta_paciente)
        dados = {
            "agendamento_id": agendamento_id,
            "criado_por": usuario_id,
            "nome_arquivo_original": arquivo.filename or salvo["nome_arquivo_armazenado"],
            **salvo,
        }
        try:
            conn.execute("BEGIN IMMEDIATE")
            # Item 1.30: o agendamento e a permissão de envio foram conferidos antes de gravar o arquivo.
            ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
            if not ag or ag["paciente_id"] != paciente_id:
                raise ValueError(MSG_AGENDAMENTO_ALTERADO)
            if not calcular_permissoes(dict(ag), _agora())["anexos_crud"]["pode_upload"]:
                raise ValueError(MSG_AGENDAMENTO_ALTERADO)
            anexo_id = repo.inserir_anexo(dados, conn)
            auditoria.registrar(
                conn, usuario_id, "CREATE", "agendamento_anexos", anexo_id, depois={**dados, "id": anexo_id}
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


def excluir_anexo(
    agendamento_id: int,
    anexo_id: int,
    conn: sqlite3.Connection,
    ator_usuario_id: int | None = None,
) -> None:
    anexo = repo.buscar_anexo_por_id(anexo_id, conn)
    if not anexo or anexo["agendamento_id"] != agendamento_id:
        raise ValueError("Anexo não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter excluído o anexo depois da conferência de cima.
        anexo = repo.buscar_anexo_por_id(anexo_id, conn)
        if not anexo or anexo["agendamento_id"] != agendamento_id:
            raise ValueError("Anexo não encontrado")
        repo.remover_anexo(anexo_id, conn)
        auditoria.registrar(conn, ator_usuario_id, "DELETE", "agendamento_anexos", anexo_id, antes=dict(anexo))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    Path(anexo["caminho_arquivo"]).unlink(missing_ok=True)
    if anexo["caminho_preview"]:
        Path(anexo["caminho_preview"]).unlink(missing_ok=True)


def calcular_permissoes(
    ag: dict,
    agora: datetime,
    optin_ativo: bool = True,
    tem_operadora: bool = False,
    tem_receita_ativa: bool = False,
    papel: str | None = None,
    tem_prontuario: bool = True,
    tem_template_confirmacao: bool = False,
    tem_template_lembrete: bool = False,
) -> dict:
    # ag deve conter: status, tipo, data_hora_inicio (ISO str); agora é passado
    # pelo caller (em vez de datetime.now() interno) para testabilidade.
    # tem_operadora/tem_receita_ativa/papel alimentam o módulo Financeiro: atendimento
    # de convênio não permite editar valores nem abrir o modal de recebimento particular.
    status = ag["status"]
    tipo = ag["tipo"]
    dt_inicio = datetime.fromisoformat(ag["data_hora_inicio"])
    data_inicio = dt_inicio.date()
    hoje = agora.date()

    # ── Campos do formulário ────────────────────────────────────────────────
    _BLOQUEIO_TOTAL = {"concluido", "faltou", "remarcado", "desmarcado", "cancelado"}
    _SO_OBS = {"em_atendimento"}
    _OBS_E_SERVICOS = {"agendado", "confirmado", "em_espera"}

    if status in _BLOQUEIO_TOTAL:
        campos_disabled = {
            "tipo": True,
            "paciente": True,
            "inicio": True,
            "fim": True,
            "observacoes": True,
            "servicos": True,
        }
    elif status in _SO_OBS:
        campos_disabled = {
            "tipo": True,
            "paciente": True,
            "inicio": True,
            "fim": True,
            "observacoes": False,
            "servicos": True,
        }
    elif status in _OBS_E_SERVICOS:
        campos_disabled = {
            "tipo": True,
            "paciente": True,
            "inicio": True,
            "fim": True,
            "observacoes": False,
            "servicos": False,
        }
    else:
        campos_disabled = {
            "tipo": False,
            "paciente": False,
            "inicio": False,
            "fim": False,
            "observacoes": False,
            "servicos": False,
        }

    # ── Botões de ação ──────────────────────────────────────────────────────
    # dia_passou_ou_chegou: True no dia do atendimento e após (>= inclui o próprio dia)
    # ainda_futuro: True apenas para dias estritamente anteriores ao agendamento
    dia_passou_ou_chegou = hoje >= data_inicio
    ainda_futuro = hoje < data_inicio
    antes_do_inicio = agora < dt_inicio  # datetime completo antes do início

    _tem_telefone_valido = _is_valido(ag.get("paciente_telefone") or "")
    _pode_enviar_wapp = _tem_telefone_valido and optin_ativo
    # D5: regra unificada de reenvio (confirmação e lembrete) — permitido apenas
    # enquanto agora <= início - 1h (mesma janela validada em reenviar_mensagem).
    _pode_reenviar_wapp = agora <= dt_inicio - timedelta(hours=1)

    botoes: dict[str, bool] = {
        "editar": False,
        "prontuario": False,
        "confirmar": False,
        "paciente_chegou": False,
        "faltou": False,
        "desmarcar": False,
        "cancelar": False,
        "remarcar": False,
        "iniciar_atendimento": False,
        "converter_tipo": False,
        "reenviar_lembrete": False,
        "reenviar_confirmacao": False,
        "mostrar_widget_optin": False,
        "marcar_concluido": False,
        "reaproveitar_horario": False,
        "reabrir_atendimento": False,
        "reabrir_como_agendado": False,
        "registrar_recebimento": False,
    }
    avisos_wapp = {
        "template_confirmacao_ausente": False,
        "template_lembrete_ausente": False,
    }

    if tipo == "atendimento":
        if status == "agendado":
            botoes["editar"] = True
            botoes["confirmar"] = True
            botoes["cancelar"] = True
            botoes["remarcar"] = True
            botoes["paciente_chegou"] = dia_passou_ou_chegou
            botoes["faltou"] = dia_passou_ou_chegou
            botoes["desmarcar"] = ainda_futuro
            botoes["converter_tipo"] = antes_do_inicio
            botoes["reenviar_lembrete"] = _pode_reenviar_wapp and _pode_enviar_wapp and tem_template_lembrete
            botoes["reenviar_confirmacao"] = _pode_reenviar_wapp and _pode_enviar_wapp and tem_template_confirmacao
            avisos_wapp["template_lembrete_ausente"] = (
                _pode_reenviar_wapp and _pode_enviar_wapp and not tem_template_lembrete
            )
            avisos_wapp["template_confirmacao_ausente"] = (
                _pode_reenviar_wapp and _pode_enviar_wapp and not tem_template_confirmacao
            )
            _habilitaria_wapp = antes_do_inicio or ainda_futuro
            botoes["mostrar_widget_optin"] = _habilitaria_wapp and _tem_telefone_valido and not optin_ativo

        elif status == "confirmado":
            botoes["editar"] = True
            botoes["cancelar"] = True
            botoes["remarcar"] = True
            botoes["paciente_chegou"] = dia_passou_ou_chegou
            botoes["faltou"] = dia_passou_ou_chegou
            botoes["desmarcar"] = ainda_futuro
            botoes["converter_tipo"] = antes_do_inicio
            botoes["reenviar_lembrete"] = _pode_reenviar_wapp and _pode_enviar_wapp and tem_template_lembrete
            botoes["reenviar_confirmacao"] = _pode_reenviar_wapp and _pode_enviar_wapp and tem_template_confirmacao
            avisos_wapp["template_lembrete_ausente"] = (
                _pode_reenviar_wapp and _pode_enviar_wapp and not tem_template_lembrete
            )
            avisos_wapp["template_confirmacao_ausente"] = (
                _pode_reenviar_wapp and _pode_enviar_wapp and not tem_template_confirmacao
            )
            _habilitaria_wapp = antes_do_inicio or ainda_futuro
            botoes["mostrar_widget_optin"] = _habilitaria_wapp and _tem_telefone_valido and not optin_ativo

        elif status == "em_espera":
            botoes["editar"] = True
            botoes["iniciar_atendimento"] = True
            botoes["marcar_concluido"] = True
            botoes["faltou"] = dia_passou_ou_chegou

        elif status == "em_atendimento":
            botoes["editar"] = True
            botoes["prontuario"] = True
            botoes["marcar_concluido"] = True
            botoes["faltou"] = dia_passou_ou_chegou

        elif status == "concluido":
            botoes["prontuario"] = tem_prontuario
            botoes["reabrir_atendimento"] = True
            botoes["registrar_recebimento"] = not tem_operadora and not tem_receita_ativa and papel != "profissional"

        elif status in {"remarcado", "desmarcado", "cancelado"}:
            botoes["reaproveitar_horario"] = antes_do_inicio

        elif status == "faltou":
            botoes["reabrir_como_agendado"] = True

        # demais status → todos False (padrão)

    elif tipo == "compromisso":
        if status == "agendado":
            botoes["editar"] = True
            botoes["desmarcar"] = True
            botoes["cancelar"] = True
            botoes["remarcar"] = True
            botoes["marcar_concluido"] = dia_passou_ou_chegou
            botoes["converter_tipo"] = ainda_futuro

        elif status in {"remarcado", "desmarcado", "cancelado"}:
            botoes["reaproveitar_horario"] = antes_do_inicio

        # concluido → todos False (padrão)

    _PERMITE_INCLUIR_REMOVER = {"agendado", "confirmado", "em_espera", "em_atendimento"}
    _PERMITE_EDITAR_VALOR = {"agendado", "confirmado", "em_espera", "em_atendimento", "concluido"}

    servicos_crud = {
        "pode_incluir": status in _PERMITE_INCLUIR_REMOVER,
        "pode_remover": status in _PERMITE_INCLUIR_REMOVER,
        "pode_editar": status in _PERMITE_EDITAR_VALOR and not tem_operadora,
    }

    _e_atendimento = tipo == "atendimento"
    anexos_crud = {
        "pode_upload": _e_atendimento and status in _PERMITE_INCLUIR_REMOVER,
        "pode_remover": _e_atendimento and status in _PERMITE_INCLUIR_REMOVER,
        "pode_baixar": _e_atendimento,
    }

    return {
        "campos_disabled": campos_disabled,
        "botoes": botoes,
        "avisos_wapp": avisos_wapp,
        "servicos_crud": servicos_crud,
        "anexos_crud": anexos_crud,
    }


# Item 1.123: editar e remover serviço só valem para um rel_id deste agendamento (antes a rota gravava direto).
def _servicos_na_transacao(agendamento_id: int, rel_id: int, acao: str, conn: sqlite3.Connection) -> list[dict]:
    # Item 1.16: o status e a operadora podem ter mudado depois da conferência de fora da transação.
    ag = repo.buscar_agendamento_por_id(agendamento_id, conn)
    if not ag:
        raise ValueError("Não encontrado")
    permissoes = calcular_permissoes(dict(ag), _agora(), tem_operadora=bool(ag["operadora_id"]))
    if not permissoes["servicos_crud"][acao]:
        raise ServicoNaoPermitidoError("Operação não permitida para o status atual")
    servicos = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
    if not any(s["id"] == rel_id for s in servicos):
        raise ValueError("Serviço não encontrado neste agendamento")
    return servicos


def atualizar_servico_do_agendamento(
    agendamento_id: int,
    rel_id: int,
    quantidade: int,
    valor: float,
    conn: sqlite3.Connection,
    usuario_id: int | None = None,
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = _servicos_na_transacao(agendamento_id, rel_id, "pode_editar", conn)
        repo.atualizar_servico_agendamento(rel_id, agendamento_id, quantidade, valor, conn)
        depois = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes={"servicos": antes},
            depois={"servicos": depois},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def remover_servico_do_agendamento(
    agendamento_id: int, rel_id: int, conn: sqlite3.Connection, usuario_id: int | None = None
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = _servicos_na_transacao(agendamento_id, rel_id, "pode_remover", conn)
        repo.remover_servico(rel_id, agendamento_id, conn)
        depois = [dict(s) for s in repo.listar_servicos_agendamento(agendamento_id, conn)]
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "agendamentos",
            agendamento_id,
            antes={"servicos": antes},
            depois={"servicos": depois},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
