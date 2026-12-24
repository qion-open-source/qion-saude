import sqlite3
from pathlib import Path

from app.repositories import financeiro as repo_financeiro
from app.repositories import implantacao as repo_impl
from app.services.implantacao import common, parser

_CABECALHO = ["id_legado", "nome"]
_ENTIDADE = "operadoras"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    # Reaproveita operadora existente por nome (normalize() — trim/case/acento-insensível)
    # em vez de duplicar, respeitando o UNIQUE de idx_operadoras_nome (decisão D1).
    inseridos = 0
    reaproveitados = 0
    ignorados = 0
    ja_importados = 0
    ocorrencias: list[common.Ocorrencia] = []
    ids_vistos: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        nome = linha["nome"].strip()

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
        if not nome:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "nome", "Campo obrigatório ausente"))
            ignorados += 1
            continue

        ids_vistos.add(id_legado)

        existente = repo_financeiro.buscar_operadora_por_nome_normalizado(nome, conn)
        if existente:
            operadora_id = existente["id"]
            reaproveitados += 1
        else:
            operadora_id = repo_financeiro.criar_operadora(nome, conn)
            inseridos += 1

        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, operadora_id, conn)

    contagens = {"inseridos": inseridos, "reaproveitados": reaproveitados, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
