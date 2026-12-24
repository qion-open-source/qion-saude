import io
import logging
from pathlib import Path
from uuid import uuid4

import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()

_log = logging.getLogger(__name__)

MIME_PERMITIDOS: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/plain": ".txt",
    "application/msword": ".doc",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/rtf": ".rtf",
    "text/csv": ".csv",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "image/heic": ".heic",
    "image/heif": ".heic",
    "application/dicom": ".dcm",
    "application/zip": ".zip",
    "model/stl": ".stl",
    "application/vnd.rar": ".rar",
    "video/mp4": ".mp4",
}
# image/svg+xml deliberadamente fora da allowlist — risco de XSS armazenado
# sem ganho clínico correspondente; não adicionar sem nova decisão explícita.

# Mapa extensão (grafia de origem) -> MIME, para consumidores sem Content-Type confiável
# (ex.: pacote de implantação, que só traz o nome do arquivo — ver
# app/services/implantacao/loader_agendamento_anexos.py). Derivado de MIME_PERMITIDOS
# (extensão canônica de gravação) e ampliado com as extensões-alias homologadas em
# docs/parecer_tecnico_extensoes_arquivos.md §3 (grafia alternativa aceita na entrada,
# nunca a extensão gravada em disco).
EXTENSAO_PARA_MIME: dict[str, str] = {}
for _mime, _ext in MIME_PERMITIDOS.items():
    EXTENSAO_PARA_MIME.setdefault(_ext, _mime)
EXTENSAO_PARA_MIME.update(
    {
        ".jpeg": "image/jpeg",
        ".tif": "image/tiff",
        ".heif": "image/heif",
    }
)

MAX_BYTES_POR_ARQUIVO = 20 * 1024 * 1024
# Modelo 3D, RAR e vídeo passam de 20 MB; a nginx dos modelos de deploy/ aceita até 110M por envio.
MAX_BYTES_ARQUIVO_GRANDE = 100 * 1024 * 1024
MIMES_ARQUIVO_GRANDE = frozenset({"model/stl", "application/vnd.rar", "video/mp4"})
# A Cloudflare recusa o pedido inteiro acima de 104.857.600 bytes (medido em 22/11/2026); 64 KiB sobram ao formulário.
MAX_BYTES_POR_ENVIO = 100 * 1024 * 1024 - 64 * 1024
# Logomarca, assinatura e imagens da instalação: o servidor e o navegador leem daqui (item 24.106).
MAX_BYTES_IMAGEM = 2 * 1024 * 1024
# Um certificado A1 tem poucos KB; o limite barra o arquivo errado antes de abri-lo (item 24.106).
MAX_BYTES_CERTIFICADO = 1024 * 1024
# Item 25.4: um PNG de cor lisa com poucos KB pode pedir centenas de MB ao ser aberto; o Image.open só lê o
# cabeçalho, e a conta de pixels vem antes de decodificar. 64 milhões cobrem a foto de 50 MP de celular.
MAX_PIXELS_IMAGEM = 64_000_000


class ImagemGrandeDemais(ValueError):
    pass


# Tipos image/* validados abrindo o conteúdo com Pillow (mesmo padrão de
# profissional.py/pessoas_juridicas.py), em vez de assinatura de bytes fixa.
_MIME_IMAGEM_PIL = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/bmp",
    "image/tiff",
    "image/heic",
    "image/heif",
}

# Assinatura de bytes inicial (magic number) para tipos não-imagem — dispensa
# dependência de python-magic/libmagic. text/plain e text/csv não têm
# assinatura binária confiável e por isso ficam de fora deste dicionário.
_ASSINATURAS_BYTES: dict[str, bytes] = {
    "application/pdf": b"%PDF-",
    "application/zip": b"PK\x03\x04",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": b"PK\x03\x04",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": b"PK\x03\x04",
    "application/vnd.oasis.opendocument.text": b"PK\x03\x04",
    "application/vnd.oasis.opendocument.spreadsheet": b"PK\x03\x04",
    "application/msword": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    "application/vnd.ms-excel": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    "application/rtf": b"{\\rtf",
    "application/vnd.rar": b"Rar!\x1a\x07",
}

# Tipos que exigem prévia .webp para a Galeria (navegador não decodifica nativamente).
MIMES_PREVIEW = {"image/tiff", "image/heic", "image/heif"}


def resolver_mime(content_type: str, nome_original: str) -> str:
    if content_type in MIME_PERMITIDOS:
        return content_type
    # Content-Type do navegador não é confiável para tipos sem associação de MIME
    # no SO (.dcm) ou com alias divergente por SO (.zip como application/x-zip-compressed
    # no Windows) — cai para a extensão do nome original quando o Content-Type não bate.
    extensao = Path(nome_original).suffix.lower()
    return EXTENSAO_PARA_MIME.get(extensao, content_type)


def limites_envio_navegador() -> dict:
    return {
        "max_arquivo": MAX_BYTES_POR_ARQUIVO,
        "max_grande": MAX_BYTES_ARQUIVO_GRANDE,
        "max_envio": MAX_BYTES_POR_ENVIO,
        "extensoes_grandes": ",".join(sorted(MIME_PERMITIDOS[mime] for mime in MIMES_ARQUIVO_GRANDE)),
    }


def limites_arquivo_unico() -> dict:
    return {"imagem": MAX_BYTES_IMAGEM, "certificado": MAX_BYTES_CERTIFICADO}


def _limite(mime: str) -> tuple[int, str]:
    if mime in MIMES_ARQUIVO_GRANDE:
        return MAX_BYTES_ARQUIVO_GRANDE, "100 MB"
    return MAX_BYTES_POR_ARQUIVO, "20 MB"


# STL não tem marca fixa: texto começa com "solid"; binário tem 80 bytes de cabeçalho e a contagem de triângulos.
def _stl_valido(conteudo: bytes) -> bool:
    if conteudo[:256].lstrip()[:5].lower() == b"solid":
        return True
    if len(conteudo) < 84:
        return False
    return 84 + 50 * int.from_bytes(conteudo[80:84], "little") <= len(conteudo)


def abrir_imagem(conteudo: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(conteudo))
    if img.width * img.height > MAX_PIXELS_IMAGEM:
        limite = MAX_PIXELS_IMAGEM // 1_000_000
        raise ImagemGrandeDemais(f"A imagem passa de {limite} megapixels. Reduza o tamanho e envie de novo.")
    return img


def validar_assinatura(conteudo: bytes, mime: str) -> None:
    if mime in _MIME_IMAGEM_PIL:
        try:
            abrir_imagem(conteudo).load()
        except ImagemGrandeDemais:
            raise
        except Exception as e:
            raise ValueError("Arquivo de imagem inválido ou corrompido.") from e
    elif mime == "application/dicom":
        if len(conteudo) < 132 or conteudo[128:132] != b"DICM":
            raise ValueError("Arquivo DICOM inválido.")
    elif mime == "model/stl":
        if not _stl_valido(conteudo):
            raise ValueError("Arquivo STL inválido.")
    elif mime == "video/mp4":
        if conteudo[4:8] != b"ftyp":
            raise ValueError("Arquivo MP4 inválido.")
    elif mime in _ASSINATURAS_BYTES:
        if not conteudo.startswith(_ASSINATURAS_BYTES[mime]):
            raise ValueError("Conteúdo do arquivo não corresponde ao tipo declarado.")


# Assinatura e logomarca valem pelo formato que o Pillow lê; JPEG de celular com 2 imagens abre como MPO.
_EXTENSAO_POR_FORMATO = {"JPEG": "jpg", "MPO": "jpg", "PNG": "png", "WEBP": "webp"}


def extensao_da_imagem(conteudo: bytes, max_bytes: int) -> str:
    if len(conteudo) > max_bytes:
        raise ValueError(f"Imagem muito grande. Máximo {max_bytes // (1024 * 1024)} MB.")
    try:
        img = abrir_imagem(conteudo)
        formato = img.format
        img.load()
    except ImagemGrandeDemais:
        raise
    except Exception as e:
        raise ValueError("Arquivo de imagem inválido.") from e
    if formato not in _EXTENSAO_POR_FORMATO:
        raise ValueError("Formato não suportado. Use JPEG, PNG ou WebP.")
    return _EXTENSAO_POR_FORMATO[formato]


def gerar_preview_webp(conteudo: bytes, pasta_destino: Path) -> str | None:
    try:
        img = abrir_imagem(conteudo).convert("RGB")
        nome_preview = uuid4().hex + ".webp"
        caminho_preview = pasta_destino / nome_preview
        img.save(caminho_preview, "WEBP")
        return str(caminho_preview)
    except Exception:
        _log.warning("Falha ao gerar prévia de imagem para a Galeria", exc_info=True)
        return None


# Item 24.6: a importação confere o tamanho pelo disco, antes de carregar o anexo na memória.
def conferir_tamanho(tamanho: int, mime: str, nome_original: str) -> None:
    limite, rotulo = _limite(mime)
    if tamanho > limite:
        raise ValueError(f"Arquivo '{nome_original}' excede o limite de {rotulo}")


def validar_apenas(conteudo: bytes, mime: str, nome_original: str) -> dict:
    """Mesmas checagens de salvar_bytes (allowlist, tamanho, assinatura real), sem gravar em disco.

    Usado pelo --dry-run da implantação: valida o anexo sem tocar o disco.
    """
    if mime not in MIME_PERMITIDOS:
        raise ValueError(f"Tipo de arquivo não permitido: {mime}")
    conferir_tamanho(len(conteudo), mime, nome_original)
    validar_assinatura(conteudo, mime)
    return {"mime_type": mime, "tamanho_bytes": len(conteudo)}


def salvar_bytes(conteudo: bytes, mime: str, nome_original: str, pasta_destino: Path) -> dict:
    if mime not in MIME_PERMITIDOS:
        raise ValueError(f"Tipo de arquivo não permitido: {mime}")
    conferir_tamanho(len(conteudo), mime, nome_original)
    validar_assinatura(conteudo, mime)

    pasta_destino.mkdir(parents=True, exist_ok=True)
    ext = MIME_PERMITIDOS[mime]
    nome_armazenado = uuid4().hex + ext
    tmp = pasta_destino / (nome_armazenado + ".tmp")
    tmp.write_bytes(conteudo)
    tmp.rename(pasta_destino / nome_armazenado)
    caminho = str(pasta_destino / nome_armazenado)
    caminho_preview = gerar_preview_webp(conteudo, pasta_destino) if mime in MIMES_PREVIEW else None

    return {
        "nome_arquivo_armazenado": nome_armazenado,
        "caminho_arquivo": caminho,
        "caminho_preview": caminho_preview,
        "mime_type": mime,
        "tamanho_bytes": len(conteudo),
    }
