import os
import sqlite3
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.services import arquivos_util
from app.services.implantacao import common, compensacao, parser
from app.sync.paths_frozen import pasta_quion

_CABECALHO = ["agendamento_id_legado", "arquivo_origem", "nome_original"]
_ENTIDADE = "agendamento_anexos"

# Mesma allowlist de app/services/arquivos_util.py — usa o mapa extensão → mime
# canônico (arquivos_util.EXTENSAO_PARA_MIME, já com as extensões-alias homologadas)
# porque o layout do pacote não traz Content-Type (§4.3), só o nome do arquivo.
# A assinatura real do conteúdo ainda é validada por salvar_bytes.


def _mime_por_extensao(nome_arquivo: str) -> str | None:
    return arquivos_util.EXTENSAO_PARA_MIME.get(Path(nome_arquivo).suffix.lower())


def carregar(
    caminho_csv: Path,
    pasta_anexos_pacote: Path,
    lote_id: int,
    manifesto_path: Path,
    conn: sqlite3.Connection,
    executar: bool = True,
) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    ignorados = 0
    ja_importados = 0
    ocorrencias: list[common.Ocorrencia] = []
    arquivos_gravados: list[str] = compensacao.ler(manifesto_path)
    anexos_dir = pasta_quion() / "anexos"

    indice_anexos: dict[str, str] | None = None
    vistos: set[tuple[str, str]] = set()
    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        agendamento_id_legado = linha["agendamento_id_legado"].strip()
        arquivo_origem = linha["arquivo_origem"].strip()
        nome_original = linha["nome_original"].strip() or arquivo_origem

        if not agendamento_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "agendamento_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        # Item 24.45: o agendamento importado antes (ou apagado depois) já tem o que é dele; a linha é pulada.
        if common.chave_ja_importada("agendamentos", agendamento_id_legado, lote_id, conn)[0] != "novo":
            ja_importados += 1
            continue
        if not arquivo_origem:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "arquivo_origem", "Campo obrigatório ausente"))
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

        caminho_origem = common.caminho_anexo_no_pacote(pasta_anexos_pacote, arquivo_origem)
        if caminho_origem is None:
            ocorrencias.append(common.erro_anexo_fora_do_pacote(_ENTIDADE, numero, arquivo_origem))
            ignorados += 1
            continue
        if not caminho_origem.is_file():
            if indice_anexos is None:
                indice_anexos = common.indice_nomes_anexos(pasta_anexos_pacote)
            ocorrencias.append(common.erro_anexo_ausente(_ENTIDADE, numero, arquivo_origem, indice_anexos))
            ignorados += 1
            continue
        # Item 24.144: ./receita.txt e receita.txt (e, no Windows, A.PDF e a.pdf) são o mesmo arquivo do pacote.
        chave_anexo = (agendamento_id_legado, os.path.normcase(caminho_origem))
        if chave_anexo in vistos:
            tipo = common.TIPO_ANEXO_REPETIDO
            ocorrencias.append(common.aviso(_ENTIDADE, numero, tipo, campo="arquivo_origem", tipo=tipo))
            ignorados += 1
            continue
        vistos.add(chave_anexo)

        mime = _mime_por_extensao(nome_original)
        if mime is None:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "nome_original",
                    f"Extensão de '{nome_original}' não está na allowlist de tipos permitidos",
                    tipo="Extensão do arquivo não está na allowlist de tipos permitidos",
                )
            )
            ignorados += 1
            continue

        # Sem coluna própria: o anexo é sempre creditado ao dono do agendamento
        # a que pertence (já mapeado acima, garantidamente ativo).
        agendamento = conn.execute(
            "SELECT paciente_id, usuario_id FROM agendamentos WHERE id = ?", (agendamento_id,)
        ).fetchone()
        pasta_destino = anexos_dir / str(agendamento["paciente_id"])

        try:
            arquivos_util.conferir_tamanho(caminho_origem.stat().st_size, mime, nome_original)
            conteudo = caminho_origem.read_bytes()
            if executar:
                salvo = arquivos_util.salvar_bytes(conteudo, mime, nome_original, pasta_destino)
            else:
                # dry-run: valida (allowlist, tamanho, assinatura real) sem gravar em disco.
                validado = arquivos_util.validar_apenas(conteudo, mime, nome_original)
                salvo = {
                    "nome_arquivo_armazenado": "(dry-run)",
                    "caminho_arquivo": "(dry-run)",
                    "caminho_preview": None,
                    **validado,
                }
        except ValueError as exc:
            ocorrencias.append(
                common.erro(_ENTIDADE, numero, "arquivo_origem", str(exc), tipo=common.tipo_erro_arquivo(str(exc)))
            )
            ignorados += 1
            continue

        if executar:
            arquivos_gravados.append(salvo["caminho_arquivo"])
            if salvo["caminho_preview"]:
                arquivos_gravados.append(salvo["caminho_preview"])
            compensacao.registrar(manifesto_path, arquivos_gravados)

        conn.execute(
            """INSERT INTO agendamento_anexos
                (agendamento_id, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
                 caminho_arquivo, mime_type, tamanho_bytes, caminho_preview)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                agendamento_id,
                agendamento["usuario_id"],
                nome_original,
                salvo["nome_arquivo_armazenado"],
                salvo["caminho_arquivo"],
                salvo["mime_type"],
                salvo["tamanho_bytes"],
                salvo["caminho_preview"],
            ),
        )
        inseridos += 1

    contagens = {"inseridos": inseridos, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
