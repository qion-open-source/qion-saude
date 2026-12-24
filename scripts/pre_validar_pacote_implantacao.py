#!/usr/bin/env python3
"""
Pré-validação do pacote de implantação (migração de sistema legado) na máquina de quem exporta.

Confere, antes do envio, o que o servidor só descobre depois de receber o pacote inteiro: os 10
arquivos na raiz, UTF-8, cabeçalho, número de colunas, referências entre arquivos e os anexos
(caminho, nome exato, tipo e tamanho). Lê o .zip com a mesma biblioteca do servidor (zipfile): um
nome de anexo com acento gravado sem a marca UTF-8 aparece aqui do mesmo jeito que lá. Usa só a
biblioteca padrão (Python 3.10 ou mais novo), para rodar fora do repositório. Do pacote, só imprime
a chave do registro (a primeira coluna: id_legado ou a chave que o liga a outro arquivo); nunca
nome, CPF, contato, conteúdo ou nome de anexo.

Os cabeçalhos, as extensões e os limites copiam app/services/implantacao/, app/services/importacao_lote.py
e app/services/arquivos_util.py; tests/scripts/test_pre_validar_pacote_implantacao.py falha se
divergirem. Das regras de cada arquivo, confere só: no 02, id_legado vazio e paciente repetido; no 04,
id_legado vazio ou repetido, data fora do formato e fim não posterior ao início; no 01, 07, 08 e 09,
id_legado vazio ou repetido; e as datas do 01, 07, 08 e 10. Não substitui a validação do servidor
(CPF, status, valores e o resto).

Avisa também, como o servidor: telefone do 01 em mais de 5 cadastros (o servidor importa essas pessoas
sem telefone) e conteúdo do 07 e do 08 com uma aspa simples antes e depois do HTML (o servidor tira as
duas aspas). Aqui o telefone é comparado só pelos dígitos, com o 55 e o nono dígito acertados; o servidor
usa a mesma normalização do cadastro pela tela.

Conta também os arquivos de anexos/ que nenhum CSV cita (o servidor nunca os importa). Com
--sem-anexos-nao-citados grava uma cópia do pacote sem eles, em outro .zip; o original não muda.

Uso:
    python pre_validar_pacote_implantacao.py <pacote.zip | pasta do pacote> [--sem-anexos-nao-citados <novo.zip>]

Sai com 1 quando há erro e 0 quando só há avisos ou nada. Guia: docs/manual_exportacao_legado.md.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
import sys
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

LIMITE_CAMPO_CSV = 16 * 1024 * 1024
MAX_BYTES_ANEXO = 20 * 1024 * 1024
MAX_BYTES_ANEXO_GRANDE = 100 * 1024 * 1024
EXTENSOES_GRANDES = frozenset({".mp4", ".rar", ".stl"})
EXTENSOES_PERMITIDAS = frozenset(
    {
        ".bmp",
        ".csv",
        ".dcm",
        ".doc",
        ".docx",
        ".gif",
        ".heic",
        ".heif",
        ".jpeg",
        ".jpg",
        ".mp4",
        ".ods",
        ".odt",
        ".pdf",
        ".png",
        ".rar",
        ".rtf",
        ".stl",
        ".tif",
        ".tiff",
        ".txt",
        ".webp",
        ".xls",
        ".xlsx",
        ".zip",
    }
)
ARQUIVO_DE_PARA = "00_profissionais.csv"
CABECALHOS: dict[str, list[str]] = {
    "01_pessoas.csv": [
        "id_legado",
        "cpf",
        "nome_completo",
        "data_nascimento",
        "sexo",
        "email",
        "telefone",
        "cep",
        "logradouro",
        "numero",
        "complemento",
        "bairro",
        "cidade",
        "estado",
    ],
    "02_pacientes.csv": ["id_legado", "pessoa_id_legado", "codigo_legado", "observacoes"],
    "03_servicos.csv": ["codigo", "descricao"],
    "04_agendamentos.csv": [
        "id_legado",
        "usuario_id_legado",
        "paciente_id_legado",
        "data_hora_inicio",
        "data_hora_fim",
        "observacoes",
        "status",
        "operadora_id_legado",
    ],
    "05_agendamento_servicos.csv": ["agendamento_id_legado", "servico_codigo", "quantidade", "valor_unitario"],
    "06_agendamento_anexos.csv": ["agendamento_id_legado", "arquivo_origem", "nome_original"],
    "07_prontuarios.csv": [
        "id_legado",
        "agendamento_id_legado",
        "paciente_id_legado",
        "conteudo",
        "data_atendimento",
        "hora_inicio",
        "hora_fim",
    ],
    "08_documentos.csv": [
        "id_legado",
        "usuario_id_legado",
        "pessoa_id_legado",
        "titulo",
        "tipos_compativeis",
        "conteudo",
        "data_hora_emissao",
    ],
    "09_operadoras.csv": ["id_legado", "nome"],
    "10_paciente_anexos.csv": [
        "paciente_id_legado",
        "usuario_id_legado",
        "data_aquisicao",
        "arquivo_origem",
        "nome_original",
    ],
}
# (arquivo, coluna, arquivo de origem da chave, coluna da chave, severidade)
REFERENCIAS: list[tuple[str, str, str, str, str]] = [
    ("02_pacientes.csv", "pessoa_id_legado", "01_pessoas.csv", "id_legado", "erro"),
    ("04_agendamentos.csv", "paciente_id_legado", "02_pacientes.csv", "id_legado", "erro"),
    ("04_agendamentos.csv", "operadora_id_legado", "09_operadoras.csv", "id_legado", "erro"),
    ("05_agendamento_servicos.csv", "agendamento_id_legado", "04_agendamentos.csv", "id_legado", "erro"),
    ("05_agendamento_servicos.csv", "servico_codigo", "03_servicos.csv", "codigo", "aviso"),
    ("06_agendamento_anexos.csv", "agendamento_id_legado", "04_agendamentos.csv", "id_legado", "erro"),
    ("07_prontuarios.csv", "agendamento_id_legado", "04_agendamentos.csv", "id_legado", "erro"),
    ("07_prontuarios.csv", "paciente_id_legado", "02_pacientes.csv", "id_legado", "erro"),
    ("08_documentos.csv", "pessoa_id_legado", "01_pessoas.csv", "id_legado", "erro"),
    ("10_paciente_anexos.csv", "paciente_id_legado", "02_pacientes.csv", "id_legado", "erro"),
]
ARQUIVOS_COM_ANEXO = ("06_agendamento_anexos.csv", "10_paciente_anexos.csv")
ARQUIVOS_COM_PROFISSIONAL = ("04_agendamentos.csv", "08_documentos.csv", "10_paciente_anexos.csv")
_MARCA_UTF8 = 0x800
_TIPO_FORA = "Arquivo fora da subpasta anexos/ do pacote (caminho absoluto ou com '..' não é aceito)"
_TIPO_BARRA_INVERTIDA = "Use / para separar pastas em arquivo_origem (a barra invertida não é aceita)"
_TIPO_AUSENTE = "Arquivo não encontrado na subpasta anexos/ do pacote"
_TIPO_PARECIDO = (
    "Arquivo não encontrado na subpasta anexos/ do pacote — existe outro com diferença de maiúsculas ou acentos"
)
_TIPO_ANEXOS_NAO_CITADOS = (
    "Há arquivos em anexos/ que nenhum CSV cita — o servidor não os importa; "
    "gere o pacote sem eles ou use --sem-anexos-nao-citados"
)
_TIPO_EXTENSAO = "Extensão do arquivo não está na allowlist de tipos permitidos"
_TIPO_TAMANHO = "Arquivo excede o limite de 20 MB"
_TIPO_TAMANHO_GRANDE = "Arquivo excede o limite de 100 MB"
_TIPO_SEM_MARCA_UTF8 = (
    "Nome de arquivo com acento gravado no .zip sem a marca UTF-8 — o servidor lê outro nome; "
    "compacte com 7-Zip ou use nomes sem acento em anexos/"
)
_TIPO_PESSOA_REPETIDA = "pessoa_id_legado repetido no arquivo — uma pessoa só pode ter um registro de paciente"
_TIPO_FIM_ANTES_DO_INICIO = "data_hora_fim deve ser posterior a data_hora_inicio"
_TIPO_OBRIGATORIO = "Campo obrigatório ausente"
_TIPO_ID_DUPLICADO = "id_legado duplicado no arquivo"
_TIPO_DATA_INVALIDA = "Data inválida — use AAAA-MM-DD HH:MM:SS com data real"
_RE_DATA_HORA = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_RE_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIPO_DATA = "Data inválida — use AAAA-MM-DD"
_TIPO_DATA_HORA = "Data inválida — use AAAA-MM-DD HH:MM:SS"
_TIPO_DATA_AQUISICAO = "data_aquisicao ausente ou fora do formato YYYY-MM-DD"
ARQUIVOS_COM_ID_LEGADO = ("01_pessoas.csv", "07_prontuarios.csv", "08_documentos.csv", "09_operadoras.csv")
# arquivo: (coluna, tipo com a data vazia ou None quando ela é opcional, tipo com a data inválida)
DATAS: dict[str, tuple[str, str | None, str]] = {
    "01_pessoas.csv": ("data_nascimento", None, _TIPO_DATA),
    "07_prontuarios.csv": ("data_atendimento", _TIPO_OBRIGATORIO, _TIPO_DATA),
    "08_documentos.csv": ("data_hora_emissao", _TIPO_OBRIGATORIO, _TIPO_DATA_HORA),
    "10_paciente_anexos.csv": ("data_aquisicao", _TIPO_DATA_AQUISICAO, _TIPO_DATA_AQUISICAO),
}
LIMITE_PESSOAS_POR_TELEFONE = 5
_TIPO_TELEFONE_REPETIDO = "Telefone em mais de 5 cadastros do pacote — importado sem telefone"
_RE_HTML_ENTRE_ASPAS = re.compile(r"\s*'(<.*>)'\s*", re.DOTALL)
_TIPO_HTML_ENTRE_ASPAS = "Conteúdo HTML entre aspas simples — aspas removidas"
_ARQUIVOS_COM_CONTEUDO = ("07_prontuarios.csv", "08_documentos.csv")

_Linhas = list[tuple[int, int, dict[str, str]]]
_OPCAO_COPIA = "--sem-anexos-nao-citados"
_USO = f"Uso: python pre_validar_pacote_implantacao.py <pacote.zip | pasta do pacote> [{_OPCAO_COPIA} <novo.zip>]"
_BLOCO_COPIA = 1024 * 1024

csv.field_size_limit(LIMITE_CAMPO_CSV)


@dataclass
class Problema:
    severidade: str
    arquivo: str
    tipo: str
    registro: int | None = None
    linha: int | None = None
    campo: str | None = None
    chave: str | None = None


class _Fonte:
    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self.tamanhos: dict[str, int] = {}
        self.sem_marca_utf8 = 0
        if caminho.is_dir():
            for item in sorted(caminho.rglob("*")):
                if item.is_file():
                    self.tamanhos[item.relative_to(caminho).as_posix()] = item.stat().st_size
            return
        with zipfile.ZipFile(caminho) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                self.tamanhos[info.filename] = info.file_size
                if not info.flag_bits & _MARCA_UTF8 and not info.filename.isascii():
                    self.sem_marca_utf8 += 1

    def ler(self, nome: str) -> bytes:
        if self.caminho.is_dir():
            return (self.caminho / nome).read_bytes()
        with zipfile.ZipFile(self.caminho) as zf:
            return zf.read(nome)


def _normalizar(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()


def _prefixo_da_raiz(fonte: _Fonte, problemas: list[Problema]) -> str:
    nomes = set(fonte.tamanhos)
    if all(nome in nomes for nome in CABECALHOS):
        return ""
    pastas = sorted({nome.split("/", 1)[0] for nome in nomes if "/" in nome})
    for pasta in pastas:
        if all(f"{pasta}/{nome}" in nomes for nome in CABECALHOS):
            tipo = "Os arquivos estão dentro de uma pasta no .zip — compacte o conteúdo da pasta, não a pasta"
            problemas.append(Problema("erro", "(pacote)", tipo))
            return f"{pasta}/"
    for nome in CABECALHOS:
        if nome not in nomes:
            problemas.append(Problema("erro", nome, "Arquivo obrigatório ausente na raiz do pacote"))
    return ""


def _chave(valor: str | None) -> str | None:
    return (valor or "").strip() or None


def _ler_csv(fonte: _Fonte, prefixo: str, nome: str, problemas: list[Problema]) -> _Linhas | None:
    if prefixo + nome not in fonte.tamanhos:
        return None
    try:
        texto = fonte.ler(prefixo + nome).decode("utf-8-sig")
    except UnicodeDecodeError:
        problemas.append(Problema("erro", nome, "Arquivo não está em UTF-8 — salve de novo como CSV UTF-8"))
        return None
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    registros: list[tuple[int, list[str]]] = []
    inicio = 1
    try:
        for registro in leitor:
            registros.append((inicio, registro))
            inicio = leitor.line_num + 1
    except csv.Error as exc:
        if "field larger than field limit" in str(exc):
            tipo = "Campo maior que o limite de 16 MB"
        else:
            tipo = "CSV malformado (aspas sem fechar ou caractere inválido)"
        problemas.append(Problema("erro", nome, tipo, registro=len(registros) + 1, linha=inicio))
        return None
    if not registros:
        problemas.append(Problema("erro", nome, "Arquivo vazio (falta o cabeçalho)"))
        return None
    esperado = CABECALHOS[nome]
    if [coluna.strip() for coluna in registros[0][1]] != esperado:
        problemas.append(Problema("erro", nome, "Cabeçalho diferente do layout", registro=1, linha=1))
        return None
    linhas: _Linhas = []
    for numero, (linha_fisica, registro) in enumerate(registros[1:], start=2):
        if not registro or all(not valor.strip() for valor in registro):
            continue
        if len(registro) != len(esperado):
            tipo = "Número de colunas diferente do cabeçalho — campo com ';' precisa estar entre aspas"
            chave = _chave(registro[0])
            problemas.append(Problema("erro", nome, tipo, registro=numero, linha=linha_fisica, chave=chave))
            continue
        linhas.append((numero, linha_fisica, dict(zip(esperado, registro, strict=True))))
    return linhas


def _conferir_referencias(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    for arquivo, coluna, origem, chave, severidade in REFERENCIAS:
        if dados[arquivo] is None or dados[origem] is None:
            continue
        existentes = {linha[chave].strip() for _numero, _fisica, linha in dados[origem]}
        for numero, fisica, linha in dados[arquivo]:
            valor = linha[coluna].strip()
            if valor and valor not in existentes:
                tipo = f"{coluna} não encontrado em {origem}"
                if severidade == "aviso":
                    tipo += " — só passa se o serviço já existir no QiON"
                chave = _chave(linha[CABECALHOS[arquivo][0]])
                problemas.append(
                    Problema(severidade, arquivo, tipo, registro=numero, linha=fisica, campo=coluna, chave=chave)
                )


def _data_hora_valida(valor: str) -> bool:
    if _RE_DATA_HORA.fullmatch(valor) is None:
        return False
    try:
        datetime.strptime(valor, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return True


def _data_valida(valor: str) -> bool:
    if _RE_DATA.fullmatch(valor) is None:
        return False
    try:
        datetime.strptime(valor, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _problema_da_data(arquivo: str, linha: dict[str, str]) -> tuple[str | None, str]:
    coluna, tipo_vazia, tipo_invalida = DATAS[arquivo]
    valor = linha[coluna].strip()
    if not valor:
        return tipo_vazia, coluna
    valida = _data_hora_valida(valor) if tipo_invalida == _TIPO_DATA_HORA else _data_valida(valor)
    return (None if valida else tipo_invalida), coluna


def _conferir_ids_e_datas(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    for arquivo in (*ARQUIVOS_COM_ID_LEGADO, "10_paciente_anexos.csv"):
        vistos: set[str] = set()
        for numero, fisica, linha in dados[arquivo] or []:
            tipo, campo = None, ""
            if arquivo in ARQUIVOS_COM_ID_LEGADO:
                id_legado = linha["id_legado"].strip()
                if not id_legado:
                    tipo, campo = _TIPO_OBRIGATORIO, "id_legado"
                elif id_legado in vistos:
                    tipo, campo = _TIPO_ID_DUPLICADO, "id_legado"
                vistos.add(id_legado)
            if tipo is None and arquivo in DATAS:
                tipo, campo = _problema_da_data(arquivo, linha)
            if tipo:
                chave = _chave(linha[CABECALHOS[arquivo][0]])
                problemas.append(
                    Problema("erro", arquivo, tipo, registro=numero, linha=fisica, campo=campo, chave=chave)
                )


def _conferir_pacientes(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    arquivo = "02_pacientes.csv"
    pessoas = None
    if dados["01_pessoas.csv"] is not None:
        pessoas = {linha["id_legado"].strip() for _numero, _fisica, linha in dados["01_pessoas.csv"]}
    vistas: set[str] = set()
    for numero, fisica, linha in dados[arquivo] or []:
        pessoa = linha["pessoa_id_legado"].strip()
        if not linha["id_legado"].strip():
            tipo = _TIPO_OBRIGATORIO
            chave = _chave(linha["id_legado"])
            problemas.append(
                Problema("erro", arquivo, tipo, registro=numero, linha=fisica, campo="id_legado", chave=chave)
            )
            continue
        if not pessoa or (pessoas is not None and pessoa not in pessoas):
            continue
        if pessoa in vistas:
            tipo = _TIPO_PESSOA_REPETIDA
            chave = _chave(linha["id_legado"])
            problemas.append(
                Problema("erro", arquivo, tipo, registro=numero, linha=fisica, campo="pessoa_id_legado", chave=chave)
            )
            continue
        vistas.add(pessoa)


def _problema_do_agendamento(linha: dict[str, str]) -> tuple[str | None, str]:
    if not linha["id_legado"].strip():
        return _TIPO_OBRIGATORIO, "id_legado"
    if not linha["usuario_id_legado"].strip() or not linha["paciente_id_legado"].strip():
        return None, ""
    inicio = linha["data_hora_inicio"].strip()
    fim = linha["data_hora_fim"].strip()
    if not _data_hora_valida(inicio):
        return _TIPO_DATA_INVALIDA, "data_hora_inicio"
    if not _data_hora_valida(fim):
        return _TIPO_DATA_INVALIDA, "data_hora_fim"
    if inicio >= fim:
        return _TIPO_FIM_ANTES_DO_INICIO, "data_hora_fim"
    return None, ""


def _conferir_agendamentos(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    arquivo = "04_agendamentos.csv"
    ids_vistos: set[str] = set()
    for numero, fisica, linha in dados[arquivo] or []:
        id_legado = linha["id_legado"].strip()
        if id_legado in ids_vistos:
            tipo, campo = _TIPO_ID_DUPLICADO, "id_legado"
        else:
            if id_legado:
                ids_vistos.add(id_legado)
            tipo, campo = _problema_do_agendamento(linha)
        if tipo:
            chave = _chave(id_legado)
            problemas.append(Problema("erro", arquivo, tipo, registro=numero, linha=fisica, campo=campo, chave=chave))


def _chave_telefone(valor: str) -> str:
    digitos = re.sub(r"\D", "", valor)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = f"{digitos[:2]}9{digitos[2:]}"
    return digitos


def _conferir_telefones(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    arquivo = "01_pessoas.csv"
    linhas = dados[arquivo] or []
    chaves = [_chave_telefone(linha["telefone"]) for _numero, _fisica, linha in linhas]
    total = Counter(chave for chave in chaves if chave)
    for (numero, fisica, linha), chave in zip(linhas, chaves, strict=True):
        if chave and total[chave] > LIMITE_PESSOAS_POR_TELEFONE:
            id_legado = _chave(linha["id_legado"])
            problemas.append(
                Problema(
                    "aviso",
                    arquivo,
                    _TIPO_TELEFONE_REPETIDO,
                    registro=numero,
                    linha=fisica,
                    campo="telefone",
                    chave=id_legado,
                )
            )


def _conferir_conteudo_entre_aspas(dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    for arquivo in _ARQUIVOS_COM_CONTEUDO:
        for numero, fisica, linha in dados[arquivo] or []:
            if _RE_HTML_ENTRE_ASPAS.fullmatch(linha["conteudo"]):
                chave = _chave(linha["id_legado"])
                problemas.append(
                    Problema(
                        "aviso",
                        arquivo,
                        _TIPO_HTML_ENTRE_ASPAS,
                        registro=numero,
                        linha=fisica,
                        campo="conteudo",
                        chave=chave,
                    )
                )


def _problema_do_anexo(linha: dict, anexos: dict[str, int], parecidos: set[str]) -> tuple[str | None, str]:
    origem = linha["arquivo_origem"].strip()
    nome_original = linha["nome_original"].strip() or origem
    if not origem:
        return _TIPO_OBRIGATORIO, "arquivo_origem"
    caminho = PureWindowsPath(origem)
    if caminho.is_absolute() or caminho.drive or PurePosixPath(origem).is_absolute() or ".." in caminho.parts:
        return _TIPO_FORA, "arquivo_origem"
    if "\\" in origem:
        return _TIPO_BARRA_INVERTIDA, "arquivo_origem"
    if origem not in anexos:
        return (_TIPO_PARECIDO if _normalizar(origem) in parecidos else _TIPO_AUSENTE), "arquivo_origem"
    extensao = PurePosixPath(nome_original).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        return _TIPO_EXTENSAO, "nome_original"
    if extensao in EXTENSOES_GRANDES:
        if anexos[origem] > MAX_BYTES_ANEXO_GRANDE:
            return _TIPO_TAMANHO_GRANDE, "arquivo_origem"
    elif anexos[origem] > MAX_BYTES_ANEXO:
        return _TIPO_TAMANHO, "arquivo_origem"
    return None, ""


def _anexos_do_pacote(fonte: _Fonte, prefixo: str) -> dict[str, int]:
    raiz = f"{prefixo}anexos/"
    return {nome[len(raiz) :]: tamanho for nome, tamanho in fonte.tamanhos.items() if nome.startswith(raiz)}


def anexos_nao_citados(anexos: dict[str, int], citados: set[str]) -> dict[str, int]:
    parecidos = {_normalizar(nome) for nome in citados}
    return {
        nome: tamanho for nome, tamanho in anexos.items() if nome not in citados and _normalizar(nome) not in parecidos
    }


def _conferir_anexos(fonte: _Fonte, prefixo: str, dados: dict[str, _Linhas | None], problemas: list[Problema]) -> None:
    anexos = _anexos_do_pacote(fonte, prefixo)
    parecidos = {_normalizar(nome) for nome in anexos}
    for arquivo in ARQUIVOS_COM_ANEXO:
        for numero, fisica, linha in dados[arquivo] or []:
            tipo, campo = _problema_do_anexo(linha, anexos, parecidos)
            if tipo:
                chave = _chave(linha[CABECALHOS[arquivo][0]])
                problemas.append(
                    Problema("erro", arquivo, tipo, registro=numero, linha=fisica, campo=campo, chave=chave)
                )


def _conferir_anexos_nao_citados(
    fonte: _Fonte, prefixo: str, dados: dict[str, _Linhas | None], problemas: list[Problema]
) -> dict[str, int] | None:
    if any(dados[arquivo] is None for arquivo in ARQUIVOS_COM_ANEXO):
        return None
    citados = {linha["arquivo_origem"].strip() for arquivo in ARQUIVOS_COM_ANEXO for _n, _f, linha in dados[arquivo]}
    sobras = anexos_nao_citados(_anexos_do_pacote(fonte, prefixo), citados)
    if sobras:
        problemas.append(Problema("aviso", "(pacote)", _TIPO_ANEXOS_NAO_CITADOS))
    return sobras


def validar(caminho: Path) -> tuple[list[Problema], dict]:
    problemas: list[Problema] = []
    fonte = _Fonte(caminho)
    if fonte.sem_marca_utf8:
        problemas.append(Problema("aviso", "(pacote)", _TIPO_SEM_MARCA_UTF8))
    prefixo = _prefixo_da_raiz(fonte, problemas)
    if prefixo + ARQUIVO_DE_PARA in fonte.tamanhos:
        tipo = "No envio pela tela este arquivo é gerado pelo DE-PARA e substitui o que veio no pacote"
        problemas.append(Problema("aviso", ARQUIVO_DE_PARA, tipo))
    dados = {nome: _ler_csv(fonte, prefixo, nome, problemas) for nome in CABECALHOS}
    profissionais = {
        linha["usuario_id_legado"].strip()
        for nome in ARQUIVOS_COM_PROFISSIONAL
        for _numero, _fisica, linha in dados[nome] or []
        if linha["usuario_id_legado"].strip()
    }
    _conferir_referencias(dados, problemas)
    _conferir_pacientes(dados, problemas)
    _conferir_agendamentos(dados, problemas)
    _conferir_ids_e_datas(dados, problemas)
    _conferir_telefones(dados, problemas)
    _conferir_conteudo_entre_aspas(dados, problemas)
    _conferir_anexos(fonte, prefixo, dados, problemas)
    sobras = _conferir_anexos_nao_citados(fonte, prefixo, dados, problemas)
    resumo = {
        "registros": {nome: len(linhas) for nome, linhas in dados.items() if linhas is not None},
        "profissionais": len(profissionais),
        "sem_marca_utf8": fonte.sem_marca_utf8,
        "anexos_nao_citados": None if sobras is None else (len(sobras), sum(sobras.values())),
        "prefixo": prefixo,
        "nomes_anexos_nao_citados": None if sobras is None else {f"{prefixo}anexos/{nome}" for nome in sobras},
    }
    return problemas, resumo


def _sha256(caminho: Path) -> str:
    hasher = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            hasher.update(bloco)
    return hasher.hexdigest()


def _gravar_copia(origem: Path, destino: Path, fora: set[str]) -> None:
    parcial = destino.with_name(destino.name + ".parcial")
    try:
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as saida:
            if origem.is_dir():
                for item in sorted(origem.rglob("*")):
                    nome = item.relative_to(origem).as_posix()
                    if item.is_file() and nome not in fora:
                        _copiar_entrada(item.open("rb"), zipfile.ZipInfo.from_file(item, nome), saida)
            else:
                with zipfile.ZipFile(origem) as entrada:
                    for info in entrada.infolist():
                        if not info.is_dir() and info.filename not in fora:
                            novo = zipfile.ZipInfo(info.filename, info.date_time)
                            _copiar_entrada(entrada.open(info), novo, saida)
        parcial.replace(destino)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise


def _copiar_entrada(origem, info: zipfile.ZipInfo, saida: zipfile.ZipFile) -> None:
    info.compress_type = zipfile.ZIP_DEFLATED
    with origem, saida.open(info, "w", force_zip64=True) as destino:
        shutil.copyfileobj(origem, destino, _BLOCO_COPIA)


def _motivo_sem_copia(resumo: dict) -> str | None:
    if resumo["prefixo"]:
        return "os arquivos do pacote estão dentro de uma pasta no .zip; compacte o conteúdo da pasta"
    if resumo["nomes_anexos_nao_citados"] is None:
        return "o 06 ou o 10 não pôde ser lido, então não dá para saber quais anexos nenhum CSV cita"
    return None


def _recusa_destino(caminho: Path, destino: Path) -> str | None:
    if destino.suffix.lower() != ".zip":
        return "O arquivo de saída precisa terminar em .zip."
    if destino.exists():
        return "O arquivo de saída já existe; escolha outro nome."
    if caminho.is_dir() and caminho.resolve() in destino.resolve().parents:
        return "O arquivo de saída fica dentro da pasta do pacote; grave fora dela."
    return None


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    if len(argumentos) not in (1, 3) or (len(argumentos) == 3 and argumentos[1] != _OPCAO_COPIA):
        print(_USO)
        return 2
    caminho = Path(argumentos[0])
    destino = Path(argumentos[2]) if len(argumentos) == 3 else None
    if not caminho.exists():
        print("Caminho não encontrado.")
        return 2
    if caminho.is_file() and not zipfile.is_zipfile(caminho):
        print("O arquivo informado não é um .zip válido.")
        return 2
    recusa = _recusa_destino(caminho, destino) if destino else None
    if recusa:
        print(recusa)
        return 2
    problemas, resumo = validar(caminho)
    if caminho.is_file():
        print(f"Pacote: {caminho.stat().st_size} bytes; sha256 {_sha256(caminho)}")
    for nome, total in resumo["registros"].items():
        print(f"{nome}: {total} registro(s) de dados")
    print(f"Chaves de profissional em 04, 08 e 10: {resumo['profissionais']} (cada uma precisa de um usuário)")
    sobras = resumo["anexos_nao_citados"]
    if sobras is None:
        print("Anexos em anexos/ que nenhum CSV cita: não conferido (06 ou 10 sem leitura)")
    else:
        print(f"Anexos em anexos/ que nenhum CSV cita: {sobras[0]} arquivo(s), {sobras[1]} bytes")
    print("severidade;arquivo;registro;linha_fisica;campo;chave;tipo")
    for p in problemas:
        registro, linha, campo, chave = p.registro or "", p.linha or "", p.campo or "", p.chave or ""
        print(f"{p.severidade};{p.arquivo};{registro};{linha};{campo};{chave};{p.tipo}")
    erros = sum(1 for p in problemas if p.severidade == "erro")
    print(f"Resultado: {erros} erro(s), {len(problemas) - erros} aviso(s).")
    if destino is not None:
        motivo = _motivo_sem_copia(resumo)
        if motivo:
            print(f"Cópia não gravada: {motivo}.")
            return 1
        _gravar_copia(caminho, destino, resumo["nomes_anexos_nao_citados"])
        print(
            f"Cópia sem anexos não citados: {sobras[0]} arquivo(s) e {sobras[1]} bytes de anexos/ fora; "
            f"{destino.stat().st_size} bytes; sha256 {_sha256(destino)}"
        )
    return 1 if erros else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
