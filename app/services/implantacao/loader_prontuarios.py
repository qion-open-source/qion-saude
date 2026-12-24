import sqlite3
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.services.implantacao import common, parser

_CABECALHO = [
    "id_legado",
    "agendamento_id_legado",
    "paciente_id_legado",
    "conteudo",
    "data_atendimento",
    "hora_inicio",
    "hora_fim",
]
_ENTIDADE = "prontuarios"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    ocorrencias: list[common.Ocorrencia] = []
    ids_vistos: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        agendamento_id_legado = linha["agendamento_id_legado"].strip()
        paciente_id_legado = linha["paciente_id_legado"].strip()
        conteudo_bruto = linha["conteudo"]
        data_atendimento = linha["data_atendimento"].strip()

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
        if not agendamento_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "agendamento_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not paciente_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "paciente_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not conteudo_bruto.strip():
            ocorrencias.append(common.erro(_ENTIDADE, numero, "conteudo", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not data_atendimento:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "data_atendimento", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not common.data_valida(data_atendimento):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_atendimento",
                    f"Data inválida: '{data_atendimento}' — use AAAA-MM-DD",
                    tipo="Data inválida — use AAAA-MM-DD",
                )
            )
            ignorados += 1
            continue
        hora_inicio = linha["hora_inicio"].strip() or None
        hora_fim = linha["hora_fim"].strip() or None
        hora_invalida = next(
            (
                (campo, valor)
                for campo, valor in (("hora_inicio", hora_inicio), ("hora_fim", hora_fim))
                if valor and not common.hora_valida(valor)
            ),
            None,
        )
        if hora_invalida:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, hora_invalida[0], "Hora inválida — use HH:MM ou HH:MM:SS")
            )
            ignorados += 1
            continue

        # Decisão D3 (default): prontuário sem agendamento correspondente no
        # pacote é erro pré-carga — não gera agendamento sintético.
        agendamento_id = repo_impl.resolver_id_qion("agendamentos", agendamento_id_legado, lote_id, conn)
        if agendamento_id is None:
            ocorrencias.append(
                common.sem_referencia(
                    common.erro(
                        _ENTIDADE,
                        numero,
                        "agendamento_id_legado",
                        f"agendamento_id_legado '{agendamento_id_legado}' não encontrado em 04_agendamentos.csv "
                        "— prontuário órfão",
                        tipo="agendamento_id_legado não encontrado em 04_agendamentos.csv — prontuário órfão",
                    ),
                    "agendamentos",
                    agendamento_id_legado,
                    lote_id,
                    conn,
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

        # Sem coluna própria: o profissional do prontuário é sempre o dono do
        # agendamento a que pertence (já mapeado acima, garantidamente ativo).
        agendamento = conn.execute(
            "SELECT usuario_id, paciente_id FROM agendamentos WHERE id = ?", (agendamento_id,)
        ).fetchone()
        if agendamento["paciente_id"] != paciente_id:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "paciente_id_legado",
                    f"paciente_id_legado '{paciente_id_legado}' diferente do paciente do agendamento "
                    f"'{agendamento_id_legado}'",
                    tipo="paciente_id_legado diferente do paciente do agendamento",
                )
            )
            ignorados += 1
            continue
        usuario_id = agendamento["usuario_id"]

        ids_vistos.add(id_legado)
        conteudo_html, avisos_conteudo = common.conteudo_importado(_ENTIDADE, numero, conteudo_bruto)
        ocorrencias.extend(avisos_conteudo)

        cur = conn.execute(
            """INSERT INTO prontuarios
                (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento,
                 hora_inicio, hora_fim, assinado)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                agendamento_id,
                paciente_id,
                usuario_id,
                conteudo_html,
                data_atendimento,
                hora_inicio,
                hora_fim,
            ),
        )
        prontuario_id = cur.lastrowid
        inseridos += 1
        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, prontuario_id, conn)

    contagens = {"inseridos": inseridos, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
