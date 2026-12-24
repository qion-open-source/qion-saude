import sqlite3
from pathlib import Path

from app.repositories import servicos as repo_servicos
from app.services.implantacao import common, parser

_CABECALHO = ["codigo", "descricao"]
_MAX_CODIGO = 20
_MAX_DESCRICAO = 255
_ENTIDADE = "servicos"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    # Tabela híbrida entre os dois fluxos: mesma função de upsert do Fluxo 1
    # (repo.upsert_servico). `codigo` já é a chave natural em ambos os fluxos —
    # não há remapeamento de chave legada aqui (diferente de pessoas/pacientes/
    # agendamentos), por isso não é registrado em implantacao_mapa.
    inseridos = 0
    atualizados = 0
    ignorados = 0
    ocorrencias: list[common.Ocorrencia] = []
    descricoes_vistas: dict[str, str] = {}

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        codigo = linha["codigo"].strip()
        descricao = linha["descricao"].strip()

        if not codigo:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "codigo", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not descricao:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "descricao", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if len(codigo) > _MAX_CODIGO:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "codigo", f"Limite de {_MAX_CODIGO} caracteres ultrapassado")
            )
            ignorados += 1
            continue
        if len(descricao) > _MAX_DESCRICAO:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "descricao", f"Limite de {_MAX_DESCRICAO} caracteres ultrapassado")
            )
            ignorados += 1
            continue
        if codigo in descricoes_vistas:
            if descricoes_vistas[codigo] != descricao:
                ocorrencias.append(
                    common.erro(
                        _ENTIDADE,
                        numero,
                        "descricao",
                        f"Código '{codigo}' repetido com outra descrição ('{descricoes_vistas[codigo]}')",
                        tipo="Código repetido com outra descrição",
                    )
                )
            else:
                ocorrencias.append(
                    common.aviso(
                        _ENTIDADE,
                        numero,
                        f"Código '{codigo}' repetido — linha ignorada",
                        tipo="Código repetido — linha ignorada",
                    )
                )
            ignorados += 1
            continue
        descricoes_vistas[codigo] = descricao

        existente = repo_servicos.buscar_servicos_por_codigos([codigo], conn).get(codigo)
        if existente and existente["ativo"] == 0:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "codigo",
                    f"Código '{codigo}' existe mas está inativo — reative manualmente antes de importar",
                    tipo="Código existe mas está inativo — reative manualmente antes de importar",
                )
            )
            ignorados += 1
            continue

        repo_servicos.upsert_servico(codigo, descricao, conn)
        if existente:
            atualizados += 1
        else:
            inseridos += 1

    contagens = {"inseridos": inseridos, "atualizados": atualizados, "ignorados": ignorados}
    return contagens, ocorrencias
