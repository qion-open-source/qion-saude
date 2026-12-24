import re
import sqlite3
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.services.implantacao import common, parser

_CABECALHO = [
    "id_legado",
    "usuario_id_legado",
    "pessoa_id_legado",
    "titulo",
    "tipos_compativeis",
    "conteudo",
    "data_hora_emissao",
]
_ENTIDADE = "documentos"
_RE_HR = re.compile(r"<hr\b", re.IGNORECASE)

# Heurística conservadora e documentada (ajustável) de limpeza de conteúdo legado:
# trunca no primeiro marcador reconhecido de rodapé/assinatura antiga (comentário
# <!-- assinatura --> ou uma linha "---", convenção comum de assinatura de
# texto/e-mail), mantendo tudo antes dele. Na ausência de marcador, o conteúdo
# é mantido integralmente — não inventamos remoção agressiva sem uma amostra
# real do formato do sistema legado. Toda aplicação é reportada como aviso
# (ver spec §4.5) para revisão humana pós-implantação.
_RE_MARCADOR_LEGADO = re.compile(r"(<!--\s*assinatura\s*-->|^---\s*$)", re.IGNORECASE | re.MULTILINE)


def _limpar_legado(conteudo: str) -> tuple[str, bool]:
    m = _RE_MARCADOR_LEGADO.search(conteudo)
    if not m:
        return conteudo, False
    return conteudo[: m.start()].rstrip(), True


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    ocorrencias: list[common.Ocorrencia] = []
    ids_vistos: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        usuario_id_legado = linha["usuario_id_legado"].strip()
        pessoa_id_legado = linha["pessoa_id_legado"].strip()
        titulo = common.texto_simples(linha["titulo"])
        tipos_compativeis = linha["tipos_compativeis"].strip()
        conteudo_bruto = linha["conteudo"]
        data_hora_emissao = linha["data_hora_emissao"].strip()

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
        if not pessoa_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "pessoa_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not titulo:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "titulo", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not tipos_compativeis:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "tipos_compativeis", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not conteudo_bruto.strip():
            ocorrencias.append(common.erro(_ENTIDADE, numero, "conteudo", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not data_hora_emissao:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "data_hora_emissao", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if not common.data_hora_valida(data_hora_emissao):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_hora_emissao",
                    f"Data inválida: '{data_hora_emissao}' — use AAAA-MM-DD HH:MM:SS",
                    tipo="Data inválida — use AAAA-MM-DD HH:MM:SS",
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

        ids_vistos.add(id_legado)

        conteudo_limpo, heuristica_aplicada = _limpar_legado(conteudo_bruto)
        if heuristica_aplicada:
            ocorrencias.append(
                common.aviso(
                    _ENTIDADE,
                    numero,
                    "Heurística de limpeza de cabeçalho/rodapé/assinatura legada aplicada — "
                    "revisar conteúdo após a implantação",
                )
            )
        conteudo_html, avisos_conteudo = common.conteudo_importado(_ENTIDADE, numero, conteudo_limpo)
        ocorrencias.extend(avisos_conteudo)
        if _RE_HR.search(conteudo_html):
            ocorrencias.append(
                common.aviso(
                    _ENTIDADE,
                    numero,
                    "Conteúdo com linha horizontal (<hr>) — confira se o rodapé ou a assinatura do sistema "
                    "antigo ficou no documento",
                    campo="conteudo",
                )
            )
        conteudo_texto_simples = common.texto_simples(conteudo_html)

        # numero_documento sempre NULL — numeração é sempre gerada pelo QiON,
        # nunca importada (índice único parcial uq_documentos_numero).
        cur = conn.execute(
            """INSERT INTO documentos
                (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo,
                 conteudo_texto_simples, status, importado, data_hora_emissao)
               VALUES (?, ?, ?, ?, ?, ?, 'rascunho', 1, ?)""",
            (
                usuario_id,
                pessoa_id,
                titulo,
                tipos_compativeis,
                conteudo_html,
                conteudo_texto_simples,
                data_hora_emissao,
            ),
        )
        documento_id = cur.lastrowid
        inseridos += 1
        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, documento_id, conn)

    contagens = {"inseridos": inseridos, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
