import math
import sqlite3
from pathlib import Path

from app.repositories import atendimento as repo_atendimento
from app.repositories import implantacao as repo_impl
from app.repositories import servicos as repo_servicos
from app.services.implantacao import common, parser

_CABECALHO = ["agendamento_id_legado", "servico_codigo", "quantidade", "valor_unitario"]
_ENTIDADE = "agendamento_servicos"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    ocorrencias: list[common.Ocorrencia] = []

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        agendamento_id_legado = linha["agendamento_id_legado"].strip()
        servico_codigo = linha["servico_codigo"].strip()

        if not agendamento_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "agendamento_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        # Item 24.45: o agendamento importado antes (ou apagado depois) já tem o que é dele; a linha é pulada.
        if common.chave_ja_importada("agendamentos", agendamento_id_legado, lote_id, conn)[0] != "novo":
            ja_importados += 1
            continue
        if not servico_codigo:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "servico_codigo", "Campo obrigatório ausente"))
            ignorados += 1
            continue

        try:
            quantidade = int(linha["quantidade"].strip())
        except ValueError:
            quantidade = None
        if quantidade is None or quantidade <= 0:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "quantidade", "Deve ser um número inteiro maior que zero")
            )
            ignorados += 1
            continue

        try:
            valor_unitario = float(linha["valor_unitario"].strip())
        except ValueError:
            valor_unitario = None
        if valor_unitario is None or not math.isfinite(valor_unitario) or valor_unitario < 0:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "valor_unitario", "Deve ser um número finito maior ou igual a zero")
            )
            ignorados += 1
            continue

        agendamento_id = repo_impl.resolver_id_qion("agendamentos", agendamento_id_legado, lote_id, conn)
        if agendamento_id is None:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "agendamento_id_legado",
                    f"agendamento_id_legado '{agendamento_id_legado}' não encontrado em 04_agendamentos.csv",
                    tipo="agendamento_id_legado não encontrado em 04_agendamentos.csv",
                )
            )
            ignorados += 1
            continue

        # servico_codigo resolvido direto por codigo (mesmo namespace do Fluxo 1,
        # não usa implantacao_mapa — ver loader_servicos.py).
        servico = repo_servicos.buscar_servico_por_codigo(servico_codigo, conn)
        if not servico:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "servico_codigo",
                    f"servico_codigo '{servico_codigo}' não encontrado (importe 03_servicos.csv antes)",
                    tipo="servico_codigo não encontrado (importe 03_servicos.csv antes)",
                )
            )
            ignorados += 1
            continue

        repo_atendimento.adicionar_servico(agendamento_id, servico["id"], quantidade, valor_unitario, conn)
        inseridos += 1

    contagens = {"inseridos": inseridos, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
