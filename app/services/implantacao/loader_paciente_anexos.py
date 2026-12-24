import os
import sqlite3
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.repositories import pessoas as repo_pessoas
from app.services import arquivos_util
from app.services.implantacao import common, compensacao, parser
from app.sync.paths_frozen import pasta_quion

_CABECALHO = ["paciente_id_legado", "usuario_id_legado", "data_aquisicao", "arquivo_origem", "nome_original"]
_ENTIDADE = "paciente_anexos"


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
        paciente_id_legado = linha["paciente_id_legado"].strip()
        usuario_id_legado = linha["usuario_id_legado"].strip()
        data_aquisicao = linha["data_aquisicao"].strip()
        arquivo_origem = linha["arquivo_origem"].strip()
        nome_original = linha["nome_original"].strip() or arquivo_origem

        if not paciente_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "paciente_id_legado", "Campo obrigatório ausente"))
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

        if not data_aquisicao or not common.data_valida(data_aquisicao):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_aquisicao",
                    f"data_aquisicao '{data_aquisicao}' ausente ou fora do formato YYYY-MM-DD",
                    tipo="data_aquisicao ausente ou fora do formato YYYY-MM-DD",
                )
            )
            ignorados += 1
            continue

        criado_por = None
        if usuario_id_legado:
            criado_por = repo_impl.resolver_id_qion("profissionais", usuario_id_legado, lote_id, conn)
            if criado_por is None:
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

        if not arquivo_origem:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "arquivo_origem", "Campo obrigatório ausente"))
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
        chave_anexo = (paciente_id_legado, os.path.normcase(caminho_origem))
        if chave_anexo in vistos:
            tipo = common.TIPO_ANEXO_REPETIDO
            ocorrencias.append(common.aviso(_ENTIDADE, numero, tipo, campo="arquivo_origem", tipo=tipo))
            ignorados += 1
            continue
        vistos.add(chave_anexo)
        # Item 24.45: paciente importado antes já com este anexo (mesmo nome e tamanho): a linha é pulada.
        tamanho = caminho_origem.stat().st_size
        ja_importado = common.chave_ja_importada("pacientes", paciente_id_legado, lote_id, conn)[0] == "existe"
        if ja_importado and repo_impl.existe_anexo_paciente(paciente_id, nome_original, tamanho, conn):
            ja_importados += 1
            continue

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

        pasta_destino = anexos_dir / str(paciente_id)
        try:
            arquivos_util.conferir_tamanho(tamanho, mime, nome_original)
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

        dados = {
            "paciente_id": paciente_id,
            "data_aquisicao": data_aquisicao,
            "criado_por": criado_por,
            "nome_arquivo_original": nome_original,
            "nome_arquivo_armazenado": salvo["nome_arquivo_armazenado"],
            "caminho_arquivo": salvo["caminho_arquivo"],
            "mime_type": salvo["mime_type"],
            "tamanho_bytes": salvo["tamanho_bytes"],
            "caminho_preview": salvo["caminho_preview"],
        }
        repo_pessoas.inserir_anexo_paciente(dados, conn)
        inseridos += 1

    contagens = {"inseridos": inseridos, "ignorados": ignorados}
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
