import html
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from app.database import _normalize_str
from app.marca import nome_sistema
from app.repositories import implantacao as repo_impl
from app.services.html_seguro import remover_imagens_sem_origem
from app.services.importacao_lote import AVISO_HTML_ENTRE_ASPAS, sanitizar_html_confiavel, tirar_aspas_do_html

_RE_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
_RE_DATA_HORA = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_RE_HORA = re.compile(r"\d{2}:\d{2}(:\d{2})?")
_RE_TAG = re.compile(r"<[^>]+>")


@dataclass
class Ocorrencia:
    entidade: str
    severidade: str
    mensagem: str
    linha: int | None = None
    campo: str | None = None
    tipo: str | None = None


# O tipo agrupa o diagnóstico e vai no CSV para quem exporta: nunca leva valor do pacote (CPF, nome de arquivo).
# A mensagem também não leva dado pessoal (CPF, data de nascimento, telefone): a linha e o campo levam ao valor.
def erro(entidade: str, numero: int | None, campo: str | None, mensagem: str, tipo: str | None = None) -> Ocorrencia:
    return Ocorrencia(entidade, "erro", mensagem, linha=numero, campo=campo, tipo=tipo or mensagem)


# Item 24.6: a mesma linha de anexo repetida no 06 ou no 10 gravaria o arquivo duas vezes.
TIPO_ANEXO_REPETIDO = "Anexo repetido no arquivo — linha ignorada"


def aviso(
    entidade: str, numero: int | None, mensagem: str, campo: str | None = None, tipo: str | None = None
) -> Ocorrencia:
    return Ocorrencia(entidade, "aviso", mensagem, linha=numero, campo=campo, tipo=tipo or mensagem)


def info(
    entidade: str, numero: int | None, mensagem: str, campo: str | None = None, tipo: str | None = None
) -> Ocorrencia:
    return Ocorrencia(entidade, "info", mensagem, linha=numero, campo=campo, tipo=tipo or mensagem)


# Item 24.45: "novo" (chave nunca importada da origem), "existe" (pular e reaproveitar) ou "apagado" (pular e avisar).
def chave_ja_importada(entidade: str, chave: str, lote_id: int, conn: sqlite3.Connection) -> tuple[str, int | None]:
    anterior = repo_impl.buscar_chave_anterior(entidade, chave, lote_id, conn)
    if anterior is None:
        return "novo", None
    if anterior["id_qion"] is None:
        return "apagado", None
    return "existe", anterior["id_qion"]


def aviso_apagado(entidade: str, numero: int, campo: str) -> Ocorrencia:
    tipo = f"{campo}: importado antes e apagado no {nome_sistema()} — linha pulada"
    return aviso(entidade, numero, tipo, campo=campo, tipo=tipo)


# A referência a um registro importado antes e apagado depois pula a linha com aviso, no lugar do erro.
def sem_referencia(
    ocorrencia: Ocorrencia, entidade_ref: str, chave: str, lote_id: int, conn: sqlite3.Connection
) -> Ocorrencia:
    if chave_ja_importada(entidade_ref, chave, lote_id, conn)[0] != "apagado":
        return ocorrencia
    return aviso_apagado(ocorrencia.entidade, ocorrencia.linha, ocorrencia.campo)


def pular_se_ja_importado(
    entidade: str, numero: int, chave: str, lote_id: int, conn: sqlite3.Connection, ocorrencias: list[Ocorrencia]
) -> bool:
    estado, id_existente = chave_ja_importada(entidade, chave, lote_id, conn)
    if estado == "novo":
        return False
    if estado == "apagado":
        ocorrencias.append(aviso_apagado(entidade, numero, "id_legado"))
    else:
        repo_impl.registrar_mapa(lote_id, entidade, chave, id_existente, conn)
    return True


def caminho_anexo_no_pacote(pasta_anexos_pacote: Path, arquivo_origem: str) -> Path | None:
    caminho_win = PureWindowsPath(arquivo_origem)
    if caminho_win.is_absolute() or caminho_win.drive or PurePosixPath(arquivo_origem).is_absolute():
        return None
    if ".." in caminho_win.parts:
        return None
    base = pasta_anexos_pacote.resolve()
    caminho = (base / arquivo_origem).resolve()
    if not caminho.is_relative_to(base):
        return None
    return caminho


_TIPO_ANEXO_FORA = "Arquivo fora da subpasta anexos/ do pacote (caminho absoluto ou com '..' não é aceito)"
_TIPO_ANEXO_AUSENTE = "Arquivo não encontrado na subpasta anexos/ do pacote"
_TIPO_ANEXO_PARECIDO = (
    "Arquivo não encontrado na subpasta anexos/ do pacote — existe outro com diferença de maiúsculas ou acentos"
)


def erro_anexo_fora_do_pacote(entidade: str, numero: int, arquivo_origem: str) -> Ocorrencia:
    mensagem = (
        f"Arquivo '{arquivo_origem}' fora da subpasta anexos/ do pacote (caminho absoluto ou com '..' não é aceito)"
    )
    return erro(entidade, numero, "arquivo_origem", mensagem, tipo=_TIPO_ANEXO_FORA)


def indice_nomes_anexos(pasta_anexos_pacote: Path) -> dict[str, str]:
    if not pasta_anexos_pacote.is_dir():
        return {}
    indice: dict[str, str] = {}
    for caminho in sorted(pasta_anexos_pacote.rglob("*")):
        if caminho.is_file():
            relativo = caminho.relative_to(pasta_anexos_pacote).as_posix()
            indice.setdefault(_normalize_str(relativo), relativo)
    return indice


def erro_anexo_ausente(entidade: str, numero: int, arquivo_origem: str, indice: dict[str, str]) -> Ocorrencia:
    mensagem = f"Arquivo '{arquivo_origem}' não encontrado na subpasta anexos/ do pacote"
    tipo = _TIPO_ANEXO_AUSENTE
    parecido = indice.get(_normalize_str(arquivo_origem.replace("\\", "/")))
    if parecido:
        mensagem += f" — existe '{parecido}', com diferença de maiúsculas ou acentos; o nome precisa ser idêntico"
        tipo = _TIPO_ANEXO_PARECIDO
    return erro(entidade, numero, "arquivo_origem", mensagem, tipo=tipo)


# Recusas de arquivos_util (validar_apenas/salvar_bytes): só a do tamanho e a do tipo levam valor.
def tipo_erro_arquivo(mensagem: str) -> str:
    if mensagem.startswith("Tipo de arquivo não permitido"):
        return "Tipo de arquivo não permitido"
    if "excede o limite de 100 MB" in mensagem:
        return "Arquivo excede o limite de 100 MB"
    if "excede o limite de" in mensagem:
        return "Arquivo excede o limite de 20 MB"
    return mensagem


def _converte(valor: str, formato: str) -> bool:
    try:
        datetime.strptime(valor, formato)
    except ValueError:
        return False
    return True


def data_valida(valor: str) -> bool:
    return _RE_DATA.fullmatch(valor) is not None and _converte(valor, "%Y-%m-%d")


def data_hora_valida(valor: str) -> bool:
    return _RE_DATA_HORA.fullmatch(valor) is not None and _converte(valor, "%Y-%m-%d %H:%M:%S")


def data_hora_agenda(valor: str) -> str:
    # A Agenda compara data-hora como texto: gravar no formato da tela (AAAA-MM-DDTHH:MM), nunca com espaço.
    return f"{valor[:10]}T{valor[11:16]}"


def hora_valida(valor: str) -> bool:
    formato = "%H:%M:%S" if len(valor) == 8 else "%H:%M"
    return _RE_HORA.fullmatch(valor) is not None and _converte(valor, formato)


def texto_simples(valor: str) -> str:
    return html.unescape(_RE_TAG.sub("", valor)).strip()


def conteudo_importado(entidade: str, numero: int, conteudo: str) -> tuple[str, list[Ocorrencia]]:
    ocorrencias: list[Ocorrencia] = []
    conteudo, tinha_aspas = tirar_aspas_do_html(conteudo)
    if tinha_aspas:
        ocorrencias.append(
            aviso(entidade, numero, AVISO_HTML_ENTRE_ASPAS, campo="conteudo", tipo=AVISO_HTML_ENTRE_ASPAS)
        )
    resultado, removidas = remover_imagens_sem_origem(sanitizar_html_confiavel(conteudo))
    if removidas:
        ocorrencias.append(
            aviso(entidade, numero, "Imagem com endereço externo ou embutida removida", campo="conteudo")
        )
    return resultado, ocorrencias
