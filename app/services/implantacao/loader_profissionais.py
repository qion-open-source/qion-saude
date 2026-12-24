import sqlite3
from pathlib import Path

from app.marca import nome_sistema
from app.repositories import implantacao as repo_impl
from app.services.implantacao import common, parser

_CABECALHO = ["usuario_id_legado", "usuario_id_qion"]
_ENTIDADE = "profissionais"


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    # Não cria usuarios — o pipeline nunca provisiona contas QiON (D1, decisão
    # revisada: cadastro só via convite/setup). Este loader apenas valida e
    # registra o de-para legado→QiON usado pelos demais loaders (agendamentos,
    # documentos) para resolver o profissional responsável de cada registro.
    mapeados = 0
    ignorados = 0
    ocorrencias: list[common.Ocorrencia] = []
    legados_vistos: set[str] = set()

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        usuario_id_legado = linha["usuario_id_legado"].strip()
        usuario_id_qion_raw = linha["usuario_id_qion"].strip()

        if not usuario_id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "usuario_id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if usuario_id_legado in legados_vistos:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "usuario_id_legado",
                    f"usuario_id_legado '{usuario_id_legado}' duplicado no arquivo",
                    tipo="usuario_id_legado duplicado no arquivo",
                )
            )
            ignorados += 1
            continue
        if not usuario_id_qion_raw:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "usuario_id_qion", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        try:
            usuario_id_qion = int(usuario_id_qion_raw)
        except ValueError:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "usuario_id_qion", "usuario_id_qion deve ser numérico"))
            ignorados += 1
            continue

        usuario = conn.execute("SELECT ativo FROM usuarios WHERE id = ?", (usuario_id_qion,)).fetchone()
        if usuario is None:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "usuario_id_qion",
                    f"usuario_id_qion '{usuario_id_qion}' não existe no {nome_sistema()}",
                    tipo="usuario_id_qion não existe no " + nome_sistema(),
                )
            )
            ignorados += 1
            continue
        if not usuario["ativo"]:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "usuario_id_qion",
                    f"usuario_id_qion '{usuario_id_qion}' está inativo no {nome_sistema()}",
                    tipo="usuario_id_qion está inativo no " + nome_sistema(),
                )
            )
            ignorados += 1
            continue

        legados_vistos.add(usuario_id_legado)
        repo_impl.registrar_mapa(lote_id, _ENTIDADE, usuario_id_legado, usuario_id_qion, conn)
        mapeados += 1

    contagens = {"mapeados": mapeados, "ignorados": ignorados}
    return contagens, ocorrencias
