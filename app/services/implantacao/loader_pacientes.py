import sqlite3
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.repositories import pessoas as repo_pessoas
from app.services.implantacao import common, optin_importacao, parser

_CABECALHO = ["id_legado", "pessoa_id_legado", "codigo_legado", "observacoes"]
_ENTIDADE = "pacientes"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    optins_registrados = 0
    ocorrencias: list[common.Ocorrencia] = []
    pessoas_vistas: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        pessoa_id_legado = linha["pessoa_id_legado"].strip()

        if not id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not pessoa_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "pessoa_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if common.pular_se_ja_importado(_ENTIDADE, numero, id_legado, lote_id, conn, ocorrencias):
            pessoas_vistas.add(pessoa_id_legado)
            ja_importados += 1
            continue
        if pessoa_id_legado in pessoas_vistas:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "pessoa_id_legado",
                    f"pessoa_id_legado '{pessoa_id_legado}' repetido no arquivo — "
                    "uma pessoa só pode ter um registro de paciente",
                    tipo="pessoa_id_legado repetido no arquivo — uma pessoa só pode ter um registro de paciente",
                )
            )
            ignorados += 1
            continue

        pessoa_id = repo_impl.resolver_id_qion("pessoas", pessoa_id_legado, lote_id, conn)
        if pessoa_id is None:
            ocorrencias.append(
                common.sem_referencia(
                    common.erro(
                        _ENTIDADE,
                        numero,
                        "pessoa_id_legado",
                        f"pessoa_id_legado '{pessoa_id_legado}' não encontrado em 01_pessoas.csv",
                        tipo="pessoa_id_legado não encontrado em 01_pessoas.csv",
                    ),
                    "pessoas",
                    pessoa_id_legado,
                    lote_id,
                    conn,
                )
            )
            ignorados += 1
            continue

        pessoas_vistas.add(pessoa_id_legado)

        existente = repo_pessoas.buscar_paciente_por_pessoa_id(pessoa_id, conn)
        if existente:
            paciente_id = existente["id"]
            ocorrencias.append(
                common.info(
                    _ENTIDADE,
                    numero,
                    f"Pessoa (id {pessoa_id}) já é paciente — reaproveitando registro existente (id {paciente_id})",
                    tipo="Pessoa já é paciente — reaproveitando registro existente",
                )
            )
        else:
            cur = conn.execute(
                "INSERT INTO pacientes (pessoa_id, codigo, observacoes) VALUES (?, ?, ?)",
                (pessoa_id, linha["codigo_legado"].strip() or None, common.texto_simples(linha["observacoes"]) or None),
            )
            paciente_id = cur.lastrowid
            inseridos += 1

        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, paciente_id, conn)

        telefone = repo_pessoas.buscar_telefone_por_pessoa_id(pessoa_id, conn)
        # O 01 já avisa do telefone inválido de cada pessoa; aqui o aviso saía repetido (item 24.22).
        if optin_importacao.registrar(
            _ENTIDADE, pessoa_id, telefone, numero, conn, ocorrencias, avisar_telefone_invalido=False
        ):
            optins_registrados += 1

    contagens = {
        "inseridos": inseridos,
        "ignorados": ignorados,
        "optins_registrados": optins_registrados,
    }
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
