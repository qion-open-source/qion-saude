import re
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

from app.services.arquivos_util import _MIME_IMAGEM_PIL, MAX_BYTES_POR_ARQUIVO, abrir_imagem, validar_assinatura
from app.sync.paths_frozen import pasta_quion

CONTEXTOS_VALIDOS = {"prontuarios", "prontuario_modelos", "pop_modelos", "documentos", "documento_modelos"}

NOME_ARQUIVO_RE = re.compile(r"^[0-9a-f]{32}\.webp$")

_LARGURA_MAXIMA = 1200


class ArquivoMuitoGrande(ValueError):
    pass


def pasta_contexto(contexto: str) -> Path:
    return pasta_quion() / "uploads_editor" / contexto


def _achatar_fundo_branco(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        fundo = Image.new("RGB", img.size, (255, 255, 255))
        fundo.paste(img, mask=img.split()[3])
        return fundo
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def processar_upload(contexto: str, conteudo: bytes, mime: str) -> str:
    """Valida, converte para WebP <= 1200px e grava em disco. Retorna o nome do arquivo salvo."""
    if mime not in _MIME_IMAGEM_PIL:
        raise ValueError(f"Tipo de arquivo não permitido: {mime}")
    if len(conteudo) > MAX_BYTES_POR_ARQUIVO:
        raise ArquivoMuitoGrande("Arquivo excede o limite de 20 MB")
    validar_assinatura(conteudo, mime)

    img = abrir_imagem(conteudo)
    img = ImageOps.exif_transpose(img)
    if img.width > _LARGURA_MAXIMA:
        nova_altura = round(img.height * (_LARGURA_MAXIMA / img.width))
        img = img.resize((_LARGURA_MAXIMA, nova_altura), Image.Resampling.LANCZOS)
    img = _achatar_fundo_branco(img)

    pasta = pasta_contexto(contexto)
    pasta.mkdir(parents=True, exist_ok=True)
    nome_arquivo = uuid4().hex + ".webp"
    tmp = pasta / (nome_arquivo + ".tmp")
    img.save(tmp, "WEBP", quality=80, optimize=True)
    tmp.rename(pasta / nome_arquivo)
    return nome_arquivo


def resolver_caminho(contexto: str, nome_arquivo: str) -> Path | None:
    if contexto not in CONTEXTOS_VALIDOS or not NOME_ARQUIVO_RE.match(nome_arquivo):
        return None
    caminho = pasta_contexto(contexto) / nome_arquivo
    return caminho if caminho.exists() else None
