#!/usr/bin/env python3
"""
Extensão dos anexos pelo conteúdo no pacote de implantação (migração de sistema legado).

Roda na máquina da operação QiON, antes do envio. O servidor tira o tipo do anexo da extensão de
nome_original (vazio = arquivo_origem) e depois confere o conteúdo (app/services/arquivos_util.py):
anexo sem extensão ou com extensão fora da lista (.jfif, por exemplo) é recusado, e trocar a
extensão às cegas troca um erro por outro. Para cada anexo do 06 e do 10, o script lê os primeiros
bytes do arquivo e:
- mantém a linha quando o servidor já a aceita (extensão da lista e conteúdo compatível com ela);
- grava em nome_original a extensão do tipo reconhecido, quando ele está na lista (foto.jfif vira
  foto.jpg; nome sem extensão ganha a extensão no fim);
- tira a linha do CSV quando o conteúdo não é de um tipo da lista (vídeo .mov, .7z, .pptx, texto sem
  extensão, .stl ou .mp4 que não confere): o anexo fica fora da importação.
O .stl e o .mp4 só valem com a extensão certa: o STL não tem marca fixa e o vídeo tem a mesma marca
(ftyp) de outros formatos. Ficam como estão, para o pré-validador ou o servidor acusarem: arquivo
ausente ou fora de anexos/, acima do limite (100 MB para .stl, .rar e .mp4; 20 MB para os outros), e
extensão de imagem com conteúdo que o script não reconhece (o servidor abre a imagem com o Pillow,
que lê mais formatos).

Não altera o pacote nem os arquivos de anexos/. Grava numa pasta de saída nova os dois CSV (registro
que não mudou sai byte a byte igual) e extensoes_anexos.csv, a lista do que mudou, saiu ou não foi
conferido, com arquivo_origem: fica só na máquina da operação. Na tela, só contagens e extensões.
Usa só a biblioteca padrão (Python 3.10 ou mais novo), para rodar fora do repositório. As extensões,
as assinaturas e os cabeçalhos copiam o servidor; tests/scripts/test_corrigir_extensao_anexos_pacote.py
falha se divergirem.

Uso:
    python corrigir_extensao_anexos_pacote.py <pacote.zip | pasta do pacote> <pasta de saída nova>

Sai com 0 quando grava, 1 quando recusa o pacote (nada gravado) e 2 com argumento inválido. Guia:
docs/runbook_importacao_legado.md §4.
"""

from __future__ import annotations

import csv
import io
import sys
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

MAX_BYTES_ANEXO = 20 * 1024 * 1024
MAX_BYTES_ANEXO_GRANDE = 100 * 1024 * 1024
GRANDES = frozenset({".mp4", ".rar", ".stl"})
LIMITE_CAMPO_CSV = 16 * 1024 * 1024
CABECALHOS: dict[str, list[str]] = {
    "06_agendamento_anexos.csv": ["agendamento_id_legado", "arquivo_origem", "nome_original"],
    "10_paciente_anexos.csv": [
        "paciente_id_legado",
        "usuario_id_legado",
        "data_aquisicao",
        "arquivo_origem",
        "nome_original",
    ],
}
ARQUIVO_RELATORIO = "extensoes_anexos.csv"
IMAGENS = frozenset({".bmp", ".gif", ".heic", ".heif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"})
SEM_ASSINATURA = frozenset({".csv", ".txt"})
DICOM = ".dcm"
STL = ".stl"
MP4 = ".mp4"
ASSINATURAS: dict[str, bytes] = {
    ".pdf": b"%PDF-",
    ".zip": b"PK\x03\x04",
    ".docx": b"PK\x03\x04",
    ".xlsx": b"PK\x03\x04",
    ".odt": b"PK\x03\x04",
    ".ods": b"PK\x03\x04",
    ".doc": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    ".xls": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    ".rtf": b"{\\rtf",
    ".rar": b"Rar!\x1a\x07",
}
EXTENSOES_PERMITIDAS = IMAGENS | SEM_ASSINATURA | {DICOM, STL, MP4} | frozenset(ASSINATURAS)
_ALIAS_JPEG = frozenset({".jfi", ".jfif", ".jpe", ".pjp", ".pjpeg"})
_FORA_CONHECIDAS = frozenset({".7z", ".avi", ".mov", ".ppt", ".pptx"})
_MARCAS_HEIC = frozenset({b"heic", b"heim", b"heis", b"heix", b"hevc", b"hevx"})
_TAMANHOS_DIB_BMP = frozenset({12, 40, 52, 56, 64, 108, 124})
_ODF = {
    b"application/vnd.oasis.opendocument.text": ".odt",
    b"application/vnd.oasis.opendocument.spreadsheet": ".ods",
}
_OOXML = {"word/": ".docx", "xl/": ".xlsx"}
_BYTES_INICIO = 4096
_ERROS_ZIP = (zipfile.BadZipFile, zlib.error, OSError, EOFError, RuntimeError, NotImplementedError)

csv.field_size_limit(LIMITE_CAMPO_CSV)


class Recusa(ValueError):
    pass


@dataclass
class Mudanca:
    arquivo: str
    registro: int
    linha: int
    situacao: str
    extensao_antes: str
    extensao_nova: str
    motivo: str
    arquivo_origem: str


def _entrada_ole(nome: str) -> bytes:
    campo = (nome.encode("utf-16-le") + b"\x00\x00").ljust(64, b"\x00")
    return campo + ((len(nome) + 1) * 2).to_bytes(2, "little")


_OLE_TEXTO = _entrada_ole("WordDocument")
_OLE_PLANILHA = (_entrada_ole("Workbook"), _entrada_ole("Book"))


class _Pacote:
    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self.tamanhos: dict[str, int] = {}
        self.zip: zipfile.ZipFile | None = None
        if caminho.is_dir():
            for item in sorted(caminho.rglob("*")):
                if item.is_file():
                    self.tamanhos[item.relative_to(caminho).as_posix()] = item.stat().st_size
            return
        self.zip = zipfile.ZipFile(caminho)
        for info in self.zip.infolist():
            if not info.is_dir():
                self.tamanhos[info.filename] = info.file_size

    def ler(self, nome: str, limite: int | None = None) -> bytes:
        if self.zip is None:
            with (self.caminho / nome).open("rb") as arquivo:
                return arquivo.read() if limite is None else arquivo.read(limite)
        with self.zip.open(nome) as arquivo:
            return arquivo.read() if limite is None else arquivo.read(limite)

    def fechar(self) -> None:
        if self.zip is not None:
            self.zip.close()


def _marcas_ftyp(inicio: bytes) -> list[bytes]:
    fim = min(int.from_bytes(inicio[:4], "big"), len(inicio))
    return [inicio[8:12]] + [inicio[i : i + 4] for i in range(16, fim - 3, 4)]


def tipo_imagem(inicio: bytes) -> str | None:
    if inicio.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if inicio[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"WEBP":
        return ".webp"
    if inicio[:4] in (b"II*\x00", b"MM\x00*"):
        return ".tiff"
    dib = int.from_bytes(inicio[14:18], "little")
    if inicio[:2] == b"BM" and inicio[6:10] == b"\x00\x00\x00\x00" and dib in _TAMANHOS_DIB_BMP:
        return ".bmp"
    if inicio[4:8] == b"ftyp" and any(marca in _MARCAS_HEIC for marca in _marcas_ftyp(inicio)):
        return ".heic"
    return None


def _tipo_zip(conteudo: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as zf:
            nomes = zf.namelist()
            if "mimetype" in nomes:
                return _ODF.get(zf.read("mimetype").strip())
    except _ERROS_ZIP:
        return None
    if "[Content_Types].xml" in nomes:
        for prefixo, extensao in _OOXML.items():
            if any(nome.startswith(prefixo) for nome in nomes):
                return extensao
        return None
    return ".zip"


def _tipo_ole(conteudo: bytes) -> str | None:
    texto = _OLE_TEXTO in conteudo
    planilha = any(entrada in conteudo for entrada in _OLE_PLANILHA)
    if texto == planilha:
        return None
    return ".doc" if texto else ".xls"


def detectar(pacote: _Pacote, nome: str, inicio: bytes) -> str | None:
    imagem = tipo_imagem(inicio)
    if imagem:
        return imagem
    if inicio.startswith(ASSINATURAS[".pdf"]):
        return ".pdf"
    if inicio.startswith(ASSINATURAS[".rtf"]):
        return ".rtf"
    if inicio[128:132] == b"DICM":
        return DICOM
    if inicio.startswith(ASSINATURAS[".rar"]):
        return ".rar"
    if inicio.startswith(ASSINATURAS[".zip"]):
        return _tipo_zip(pacote.ler(nome))
    if inicio.startswith(ASSINATURAS[".doc"]):
        return _tipo_ole(pacote.ler(nome))
    return None


def stl_valido(inicio: bytes, tamanho: int) -> bool:
    if inicio[:256].lstrip()[:5].lower() == b"solid":
        return True
    if tamanho < 84 or len(inicio) < 84:
        return False
    return 84 + 50 * int.from_bytes(inicio[80:84], "little") <= tamanho


def _compativel(extensao: str, inicio: bytes, tamanho: int) -> bool:
    if extensao in SEM_ASSINATURA:
        return True
    if extensao in IMAGENS:
        return tipo_imagem(inicio) is not None
    if extensao == DICOM:
        return inicio[128:132] == b"DICM"
    if extensao == STL:
        return stl_valido(inicio, tamanho)
    if extensao == MP4:
        return inicio[4:8] == b"ftyp"
    return inicio.startswith(ASSINATURAS[extensao])


def nome_corrigido(nome: str, extensao_nova: str) -> str:
    sufixo = PurePosixPath(nome).suffix
    if sufixo and (sufixo.lower() in EXTENSOES_PERMITIDAS or sufixo.lower() in _ALIAS_JPEG):
        return nome[: -len(sufixo)] + extensao_nova
    return nome + extensao_nova


def _caminho_aceito(origem: str) -> bool:
    caminho = PureWindowsPath(origem)
    if caminho.is_absolute() or caminho.drive or PurePosixPath(origem).is_absolute() or ".." in caminho.parts:
        return False
    return "\\" not in origem


def _registros(texto: str, nome: str) -> list[tuple[int, int, list[str], str]]:
    fisicas = io.StringIO(texto).readlines()
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    registros: list[tuple[int, int, list[str], str]] = []
    inicio = 1
    try:
        for registro in leitor:
            bruto = "".join(fisicas[inicio - 1 : leitor.line_num])
            registros.append((len(registros) + 1, inicio, registro, bruto))
            inicio = leitor.line_num + 1
    except csv.Error as exc:
        raise Recusa(f"{nome}: CSV malformado no registro {len(registros) + 1}") from exc
    return registros


def _ler_csv(pacote: _Pacote, nome: str) -> tuple[bool, list[tuple[int, int, list[str], str]]]:
    if nome not in pacote.tamanhos:
        raise Recusa(f"{nome}: ausente na raiz do pacote")
    conteudo = pacote.ler(nome)
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Recusa(f"{nome}: não está em UTF-8") from exc
    registros = _registros(texto, nome)
    esperado = CABECALHOS[nome]
    if not registros or [coluna.strip() for coluna in registros[0][2]] != esperado:
        raise Recusa(f"{nome}: cabeçalho diferente do layout")
    for numero, _fisica, registro, _bruto in registros[1:]:
        vazio = not registro or all(not valor.strip() for valor in registro)
        if not vazio and len(registro) != len(esperado):
            raise Recusa(f"{nome}: número de colunas diferente do cabeçalho no registro {numero}")
    return conteudo.startswith(b"\xef\xbb\xbf"), registros


def _terminador(bruto: str) -> str:
    if bruto.endswith("\r\n"):
        return "\r\n"
    return "\n" if bruto.endswith("\n") else ""


def _classificar(pacote: _Pacote, linha: dict[str, str]) -> tuple[str, str, str, str]:
    origem = linha["arquivo_origem"].strip()
    nome = linha["nome_original"].strip() or origem
    extensao = PurePosixPath(nome).suffix.lower()
    caminho = f"anexos/{origem}"
    if not origem or not _caminho_aceito(origem) or caminho not in pacote.tamanhos:
        return "nao_conferido", extensao, "", "arquivo ausente ou fora de anexos/"
    tamanho = pacote.tamanhos[caminho]
    if tamanho > MAX_BYTES_ANEXO_GRANDE:
        return "nao_conferido", extensao, "", "acima de 100 MB"
    if tamanho > MAX_BYTES_ANEXO and extensao not in GRANDES:
        return "nao_conferido", extensao, "", "acima de 20 MB"
    inicio = pacote.ler(caminho, _BYTES_INICIO)
    if extensao in EXTENSOES_PERMITIDAS and _compativel(extensao, inicio, tamanho):
        return "mantido", extensao, "", ""
    nova = detectar(pacote, caminho, inicio)
    if nova and tamanho > MAX_BYTES_ANEXO and nova not in GRANDES:
        return "nao_conferido", extensao, "", "acima de 20 MB"
    if nova:
        return "corrigido", extensao, nova, ""
    if extensao in IMAGENS:
        return "nao_conferido", extensao, "", "imagem que o servidor confere ao abrir"
    return "fora", extensao, "", "conteúdo de tipo fora da lista"


def corrigir(caminho: Path) -> tuple[dict[str, bytes], list[Mudanca], dict[str, Counter]]:
    pacote = _Pacote(caminho)
    try:
        lidos = {nome: _ler_csv(pacote, nome) for nome in CABECALHOS}
        saidas: dict[str, bytes] = {}
        mudancas: list[Mudanca] = []
        contagens: dict[str, Counter] = {}
        for nome, (com_marca, registros) in lidos.items():
            esperado = CABECALHOS[nome]
            pedacos = [registros[0][3]]
            contagem: Counter = Counter()
            for numero, fisica, registro, bruto in registros[1:]:
                if not registro or all(not valor.strip() for valor in registro):
                    pedacos.append(bruto)
                    continue
                linha = dict(zip(esperado, registro, strict=True))
                situacao, antes, nova, motivo = _classificar(pacote, linha)
                contagem[situacao] += 1
                if situacao != "mantido":
                    origem = linha["arquivo_origem"].strip()
                    mudancas.append(Mudanca(nome, numero, fisica, situacao, antes, nova, motivo, origem))
                if situacao == "fora":
                    continue
                if situacao != "corrigido":
                    pedacos.append(bruto)
                    continue
                base = linha["nome_original"].strip() or PurePosixPath(linha["arquivo_origem"].strip()).name
                valores = list(registro)
                valores[esperado.index("nome_original")] = nome_corrigido(base, nova)
                buffer = io.StringIO()
                csv.writer(buffer, delimiter=";", lineterminator=_terminador(bruto)).writerow(valores)
                pedacos.append(buffer.getvalue())
            marca = b"\xef\xbb\xbf" if com_marca else b""
            saidas[nome] = marca + "".join(pedacos).encode("utf-8")
            contagens[nome] = contagem
        return saidas, mudancas, contagens
    finally:
        pacote.fechar()


def _rotulo(extensao: str) -> str:
    if not extensao:
        return "(sem extensão)"
    conhecidas = EXTENSOES_PERMITIDAS | _ALIAS_JPEG | _FORA_CONHECIDAS
    return extensao if extensao in conhecidas else "(outra)"


def _relatorio(mudancas: list[Mudanca]) -> bytes:
    buffer = io.StringIO()
    escritor = csv.writer(buffer, delimiter=";", lineterminator="\n")
    colunas = ["arquivo", "registro", "linha_fisica", "situacao", "extensao_antes", "extensao_nova", "motivo"]
    escritor.writerow([*colunas, "arquivo_origem"])
    for m in mudancas:
        valores = [m.arquivo, m.registro, m.linha, m.situacao, m.extensao_antes, m.extensao_nova, m.motivo]
        escritor.writerow([*valores, m.arquivo_origem])
    return buffer.getvalue().encode("utf-8-sig")


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    if len(argumentos) != 2:
        print("Uso: python corrigir_extensao_anexos_pacote.py <pacote.zip | pasta do pacote> <pasta de saída nova>")
        return 2
    caminho, saida = Path(argumentos[0]), Path(argumentos[1])
    if not caminho.exists():
        print("Pacote não encontrado.")
        return 2
    if caminho.is_file() and not zipfile.is_zipfile(caminho):
        print("O arquivo informado não é um .zip válido.")
        return 2
    if saida.exists():
        print("A pasta de saída já existe: informe uma pasta nova.")
        return 2
    try:
        saidas, mudancas, contagens = corrigir(caminho)
    except Recusa as exc:
        print(f"Recusado, nada gravado: {exc}. Rode o pré-validador e corrija antes.")
        return 1
    saida.mkdir(parents=True)
    for nome, conteudo in saidas.items():
        (saida / nome).write_bytes(conteudo)
    (saida / ARQUIVO_RELATORIO).write_bytes(_relatorio(mudancas))
    for nome, contagem in contagens.items():
        resumo = ", ".join(f"{s} {contagem[s]}" for s in ("mantido", "corrigido", "fora", "nao_conferido"))
        print(f"{nome}: {sum(contagem.values())} registro(s) de dados; {resumo}")
    print("situacao;arquivo;extensao_antes;extensao_nova;quantidade")
    agrupado = Counter((m.situacao, m.arquivo, _rotulo(m.extensao_antes), m.extensao_nova) for m in mudancas)
    for (situacao, nome, antes, nova), total in sorted(agrupado.items()):
        print(f"{situacao};{nome};{antes};{nova};{total}")
    print(f"Gravado na pasta de saída: {', '.join([*saidas, ARQUIVO_RELATORIO])}.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
