import re
import sqlite3

from app.repositories import calendario as repo
from app.schemas.calendario import padrao_fixo_valido
from app.services import importacao_lote as motor
from app.services._validacao_utils import conferir_data
from app.services.importacao_lote import (
    CampoDescritor,
    DescritorImportacao,
    ResultadoImportacao,
)

_MAX_TITULO = 100
_MAX_PADRAO = 20
_MAX_DATA = 10

# Mesmas regras de app/schemas/calendario/__init__.py:EventoBase.validar_campos_por_tipo —
# replicadas aqui porque o motor genérico valida por CSV, não via Pydantic.
_RE_MOVEL = re.compile(r"^PASCOA([+-]\d+)?$", re.IGNORECASE)
_RE_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_TIPOS_VALIDOS = {"PONTUAL", "FIXO", "MOVEL"}


def _normalizar_linha(valores: dict[str, str]) -> tuple[dict[str, str], tuple[str, str] | None]:
    tipo = valores.get("tipo") or "PONTUAL"
    if tipo not in _TIPOS_VALIDOS:
        return valores, ("tipo", "tipo deve ser PONTUAL, FIXO ou MOVEL")

    padrao = valores.get("padrao") or None
    data_programada = valores.get("data_programada") or None

    # data_programada é NOT NULL no banco; FIXO/MOVEL usam o mesmo sentinela
    # '0000-00-00' que app/services/calendario.py:_validar_campos já grava
    # (a recorrência mora em `padrao`, não em uma data fixa).
    if tipo == "FIXO":
        if not padrao_fixo_valido(padrao):
            return valores, ("padrao", "FIXO requer padrao no formato MM-DD, com um dia que existe no mês (ex: 12-25)")
        data_programada = "0000-00-00"
    elif tipo == "MOVEL":
        if not padrao or not _RE_MOVEL.match(padrao):
            return valores, ("padrao", "MOVEL requer padrao no formato PASCOA ou PASCOA±N (ex: PASCOA-2)")
        padrao = padrao.strip().upper()
        data_programada = "0000-00-00"
    else:  # PONTUAL
        if not data_programada or not _RE_DATA.match(data_programada):
            return valores, ("data_programada", "PONTUAL requer data_programada no formato YYYY-MM-DD")
        try:
            conferir_data(data_programada, "data_programada")
        except ValueError as e:
            return valores, ("data_programada", str(e))
        padrao = None

    novos_valores = dict(valores)
    novos_valores["tipo"] = tipo
    novos_valores["padrao"] = padrao or ""
    novos_valores["data_programada"] = data_programada
    return novos_valores, None


def _buscar_existentes(chaves: list[tuple[str, ...]], conn: sqlite3.Connection) -> dict[tuple[str, ...], dict]:
    chaves_par = [(chave[0], chave[1]) for chave in chaves]
    return repo.buscar_eventos_por_titulo_e_data(chaves_par, conn)


def _montar_descritor(usuario_id: int | None) -> DescritorImportacao:
    def _upsert(valores: dict[str, str], conn: sqlite3.Connection) -> None:
        repo.upsert_evento(
            {
                "criado_por": usuario_id,
                "titulo": valores["titulo"],
                "tipo": valores["tipo"],
                "padrao": valores.get("padrao") or None,
                "data_programada": valores["data_programada"],
            },
            conn,
        )

    return DescritorImportacao(
        tabela="calendario",
        cabecalho=["titulo", "data_programada", "tipo", "padrao"],
        campos={
            "titulo": CampoDescritor(perfil="texto_simples", obrigatorio=True, max_len=_MAX_TITULO),
            "data_programada": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_DATA),
            "tipo": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=10),
            "padrao": CampoDescritor(perfil="texto_simples", obrigatorio=False, max_len=_MAX_PADRAO),
        },
        chave_natural=("titulo", "data_programada"),
        rotulo_chave="Evento",
        buscar_existentes=_buscar_existentes,
        upsert=_upsert,
        normalizar_linha=_normalizar_linha,
    )


def validar_arquivo(nome: str, tamanho: int) -> str | None:
    return motor.validar_arquivo(_montar_descritor(None), nome, tamanho)


def analisar_para_preview(conteudo: bytes, conn: sqlite3.Connection) -> dict:
    return motor.analisar_para_preview(_montar_descritor(None), conteudo, conn)


def executar(conteudo: bytes, usuario_id: int, conn: sqlite3.Connection) -> ResultadoImportacao:
    return motor.executar(_montar_descritor(usuario_id), conteudo, conn, usuario_id=usuario_id)
