import sqlite3
from datetime import datetime
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.services import atendimento as svc_atendimento
from app.services.implantacao import common, parser
from app.utils import agora

_CABECALHO = [
    "id_legado",
    "usuario_id_legado",
    "paciente_id_legado",
    "data_hora_inicio",
    "data_hora_fim",
    "observacoes",
    "status",
    "operadora_id_legado",
]
_ENTIDADE = "agendamentos"

_STATUS_VALIDOS = frozenset(
    {
        "agendado",
        "confirmado",
        "em_espera",
        "em_atendimento",
        "concluido",
        "faltou",
        "remarcado",
        "desmarcado",
        "cancelado",
    }
)


def _tem_sobreposicao(usuario_id: int, inicio: str, fim: str, conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        """SELECT 1 FROM agendamentos
           WHERE usuario_id = ? AND status NOT IN ('cancelado', 'desmarcado')
             AND data_hora_inicio < ? AND data_hora_fim > ?
           LIMIT 1""",
        (usuario_id, fim, inicio),
    ).fetchone()
    return row is not None


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    # Grava tipo='atendimento' fixo e status lido/validado do CSV; NÃO chama
    # repo.verificar_conflito_usuario/verificar_conflito_paciente (decisão D2) —
    # dado histórico não é mutilado; sobreposição vira ocorrência 'aviso'.
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    mensagens_enfileiradas = 0
    ocorrencias: list[common.Ocorrencia] = []
    ids_vistos: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        usuario_id_legado = linha["usuario_id_legado"].strip()
        paciente_id_legado = linha["paciente_id_legado"].strip()
        inicio = linha["data_hora_inicio"].strip()
        fim = linha["data_hora_fim"].strip()

        if not id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if id_legado in ids_vistos:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "id_legado",
                    f"id_legado '{id_legado}' duplicado no arquivo",
                    tipo="id_legado duplicado no arquivo",
                )
            )
            ignorados += 1
            continue
        if common.pular_se_ja_importado(_ENTIDADE, numero, id_legado, lote_id, conn, ocorrencias):
            ids_vistos.add(id_legado)
            ja_importados += 1
            continue
        if not usuario_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "usuario_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not paciente_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "paciente_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not common.data_hora_valida(inicio):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_hora_inicio",
                    "Data inválida — use AAAA-MM-DD HH:MM:SS com data real",
                )
            )
            ignorados += 1
            continue
        if not common.data_hora_valida(fim):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_hora_fim",
                    "Data inválida — use AAAA-MM-DD HH:MM:SS com data real",
                )
            )
            ignorados += 1
            continue
        inicio = common.data_hora_agenda(inicio)
        fim = common.data_hora_agenda(fim)
        if inicio >= fim:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "data_hora_fim", "data_hora_fim deve ser posterior a data_hora_inicio")
            )
            ignorados += 1
            continue

        status = linha["status"].strip()
        if not status:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "status", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if status not in _STATUS_VALIDOS:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "status",
                    f"status '{status}' não reconhecido. Valores válidos: " + ", ".join(sorted(_STATUS_VALIDOS)),
                    tipo="status não reconhecido. Valores válidos: " + ", ".join(sorted(_STATUS_VALIDOS)),
                )
            )
            ignorados += 1
            continue

        usuario_id = repo_impl.resolver_id_qion("profissionais", usuario_id_legado, lote_id, conn)
        if usuario_id is None:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "usuario_id_legado",
                    f"usuario_id_legado '{usuario_id_legado}' não encontrado em 00_profissionais.csv",
                    tipo="usuario_id_legado não encontrado em 00_profissionais.csv",
                )
            )
            ignorados += 1
            continue

        paciente_id = repo_impl.resolver_id_qion("pacientes", paciente_id_legado, lote_id, conn)
        if paciente_id is None:
            ocorrencias.append(
                common.sem_referencia(
                    common.erro(
                        _ENTIDADE,
                        numero,
                        "paciente_id_legado",
                        f"paciente_id_legado '{paciente_id_legado}' não encontrado em 02_pacientes.csv",
                        tipo="paciente_id_legado não encontrado em 02_pacientes.csv",
                    ),
                    "pacientes",
                    paciente_id_legado,
                    lote_id,
                    conn,
                )
            )
            ignorados += 1
            continue

        operadora_id_legado = linha["operadora_id_legado"].strip()
        operadora_id = None
        if operadora_id_legado:
            operadora_id = repo_impl.resolver_id_qion("operadoras", operadora_id_legado, lote_id, conn)
            if operadora_id is None:
                ocorrencias.append(
                    common.sem_referencia(
                        common.erro(
                            _ENTIDADE,
                            numero,
                            "operadora_id_legado",
                            f"operadora_id_legado '{operadora_id_legado}' não encontrado em 09_operadoras.csv",
                            tipo="operadora_id_legado não encontrado em 09_operadoras.csv",
                        ),
                        "operadoras",
                        operadora_id_legado,
                        lote_id,
                        conn,
                    )
                )
                ignorados += 1
                continue

        ids_vistos.add(id_legado)

        if _tem_sobreposicao(usuario_id, inicio, fim, conn):
            ocorrencias.append(
                common.aviso(
                    _ENTIDADE,
                    numero,
                    "Sobreposição de horário com outro agendamento — dado histórico importado sem bloqueio",
                )
            )

        cur = conn.execute(
            """INSERT INTO agendamentos
                (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, observacoes, status, operadora_id)
               VALUES (?, ?, 'atendimento', ?, ?, ?, ?, ?)""",
            (
                usuario_id,
                paciente_id,
                inicio,
                fim,
                common.texto_simples(linha["observacoes"]) or None,
                status,
                operadora_id,
            ),
        )
        agendamento_id = cur.lastrowid
        inseridos += 1
        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, agendamento_id, conn)

        # Agenda futura (agendado ou confirmado) ganha só o lembrete; a histórica não notifica (D3 e item 1.9).
        if status in ("agendado", "confirmado") and datetime.fromisoformat(inicio) > agora():
            mensagens_enfileiradas += svc_atendimento.enfileirar_mensagens_agendamento(
                agendamento_id, paciente_id, inicio, conn, confirmacao=False
            )

    contagens = {
        "inseridos": inseridos,
        "ignorados": ignorados,
        "mensagens_enfileiradas": mensagens_enfileiradas,
    }
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
