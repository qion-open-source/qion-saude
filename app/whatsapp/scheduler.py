import asyncio
import json
import logging
from datetime import datetime, timedelta

from app.repositories import mensageria as repo_msg
from app.services import documentos as svc_documentos
from app.utils import agora, fmt_data, formatar_nome_curto
from app.whatsapp.finalidades import montar_componentes_finalidade

_log = logging.getLogger(__name__)


def _fmt_data_hora_atendimento(data_hora_iso: str) -> str:
    try:
        dt = datetime.fromisoformat(data_hora_iso)
    except (ValueError, TypeError):
        return data_hora_iso or ""
    return f"{fmt_data(data_hora_iso)} às {dt.strftime('%H:%M')}"


def _ja_enfileirado(conn, pessoa_id: int, agendamento_id: int) -> bool:
    return (
        conn.execute(
            """
            SELECT 1 FROM mensagem_fila
            WHERE pessoa_id = ?
              AND finalidade = 'lembrete_consulta'
              AND json_extract(template_params, '$.agendamento_id') = ?
              AND (status NOT IN ('cancelado', 'falhou') OR (status = 'cancelado' AND erro_mensagem = ?))
            """,
            (pessoa_id, agendamento_id, repo_msg.MOTIVO_CANCELADA_A_MAO),
        ).fetchone()
        is not None
    )


def _ainda_e_de_amanha(conn, agendamento_id: int, amanha: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM agendamentos WHERE id = ? AND DATE(data_hora_inicio) = ? "
            "AND tipo = 'atendimento' AND status IN ('agendado', 'confirmado')",
            (agendamento_id, amanha),
        ).fetchone()
        is not None
    )


async def enfileirar_lembretes_dia_seguinte(conn) -> int:
    """
    Enfileira lembretes para atendimentos do dia seguinte que ainda não têm
    lembrete pendente/enviado na fila (mecanismo de reforço diário — o
    caminho principal enfileira o lembrete no momento da criação do
    agendamento, ver services/atendimento.py::enfileirar_mensagens_agendamento).
    O horário de envio (agendado_para) é calculado por
    services/atendimento.py::_calcular_agendado_para_lembrete (regra D4, §4.9
    da especificação): D-1 no mesmo horário do atendimento; se D-1 cair em
    sábado, domingo ou feriado, o envio permanece no próprio D-1, às 12:01.
    """
    from app.services.atendimento import _calcular_agendado_para_lembrete

    template = repo_msg.buscar_template_por_finalidade("lembrete_consulta", conn)
    if template is None:
        _log.warning(
            "template para finalidade='lembrete_consulta' não configurado — lembretes não enfileirados",
        )
        return 0
    template_nome = template["nome"]
    amanha = (agora().date() + timedelta(days=1)).isoformat()

    agendamentos = conn.execute(
        """
        SELECT a.id, a.usuario_id, pe.id AS pessoa_id, pe.telefone,
               pe.nome_completo, a.data_hora_inicio,
               pe_prof.nome_completo AS profissional_nome,
               prof.identidade AS profissional_identidade
        FROM agendamentos a
        JOIN pacientes p  ON p.id  = a.paciente_id
        JOIN pessoas   pe ON pe.id = p.pessoa_id
        JOIN usuarios u_prof ON u_prof.id = a.usuario_id
        JOIN pessoas pe_prof ON pe_prof.id = u_prof.pessoa_id
        LEFT JOIN profissional prof ON prof.usuario_id = u_prof.id
        WHERE DATE(a.data_hora_inicio) = ?
          AND a.tipo = 'atendimento'
          AND a.status IN ('agendado', 'confirmado')
          AND pe.telefone IS NOT NULL
          AND pe.telefone != ''
        """,
        (amanha,),
    ).fetchall()

    enfileiradas = 0
    for ag in agendamentos:
        try:
            # Idempotência: evita duplicata para o mesmo agendamento no mesmo dia
            if _ja_enfileirado(conn, ag["pessoa_id"], ag["id"]):
                continue

            from app.whatsapp.optin_manager import verificar_optin

            if not await verificar_optin(ag["pessoa_id"], ag["telefone"], conn):
                continue

            # Calcula agendado_para conforme D4 — mesmo cálculo do enfileiramento imediato
            # (services/atendimento.py::enfileirar_mensagens_agendamento) e do reenvio manual
            # (services/atendimento.py::reenviar_mensagem_manual), reaproveitado aqui para não
            # haver duas fontes divergentes da mesma regra.
            agendado_para = _calcular_agendado_para_lembrete(ag["data_hora_inicio"], conn)

            profissional = formatar_nome_curto(ag["profissional_nome"] or "")
            if ag["profissional_identidade"]:
                profissional += f" — {ag['profissional_identidade']}"
            clinica = svc_documentos.resolver_clinica_mensagem(ag["usuario_id"], conn)
            variaveis = [
                ag["nome_completo"] or "",
                _fmt_data_hora_atendimento(ag["data_hora_inicio"]),
                profissional,
                clinica["endereco"],
            ]
            componentes = montar_componentes_finalidade(template["componentes"], variaveis)
            params = json.dumps(
                {"agendamento_id": ag["id"], "idioma": template["idioma"] or "pt_BR", "componentes": componentes},
                ensure_ascii=False,
            )
            conn.execute("BEGIN IMMEDIATE")
            try:
                # Item 1.36: o agendamento e a fila são conferidos de novo dentro da trava, antes de inserir.
                inserir = _ainda_e_de_amanha(conn, ag["id"], amanha)
                inserir = inserir and not _ja_enfileirado(conn, ag["pessoa_id"], ag["id"])
                if inserir:
                    conn.execute(
                        """
                        INSERT INTO mensagem_fila
                            (usuario_id, pessoa_id, corpo, tipo, template_nome, template_params,
                             numero_destino, agendado_para, finalidade, status)
                        VALUES (?, ?, '', 'template', ?, ?, ?, ?, 'lembrete_consulta', 'pendente')
                        """,
                        (ag["usuario_id"], ag["pessoa_id"], template_nome, params, ag["telefone"], agendado_para),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            if inserir:
                enfileiradas += 1
        except Exception as exc:
            # Falha em UM agendamento não pode impedir os demais de serem enfileirados.
            _log.warning("falha ao enfileirar lembrete do agendamento %s: %s", ag["id"], type(exc).__name__)
            continue

    return enfileiradas


def proximo_horario_lembretes(instante: datetime) -> datetime:
    proximo = instante.replace(hour=8, minute=0, second=0, microsecond=0)
    if proximo <= instante:
        proximo += timedelta(days=1)
    return proximo


async def iniciar_scheduler() -> None:
    from app.database import get_connection
    from app.services.implantacao import gate

    while True:
        try:
            instante = agora()
            proximo = proximo_horario_lembretes(instante)
            await asyncio.sleep((proximo - instante).total_seconds())

            await gate.aguardar_gate_livre()

            for tentativa in range(3):
                conn = get_connection()
                try:
                    n = await enfileirar_lembretes_dia_seguinte(conn)
                    _log.info("%d lembrete(s) enfileirado(s)", n)
                    break
                except Exception as exc:
                    _log.warning(
                        "erro ao enfileirar lembretes (tentativa %d/3): %s",
                        tentativa + 1,
                        type(exc).__name__,
                    )
                    if tentativa < 2:
                        await asyncio.sleep(600)
                finally:
                    conn.close()

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("erro: %s", type(exc).__name__)
            await asyncio.sleep(3600)
