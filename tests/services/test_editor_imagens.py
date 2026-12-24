import io

import pytest
from PIL import Image

from app.services import editor_imagens as svc


def _png_bytes(size=(4, 4), color="red", mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color=color).save(buf, "PNG")
    return buf.getvalue()


def _jpeg_bytes(size=(4, 4)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color="blue").save(buf, "JPEG")
    return buf.getvalue()


def _png_largo_bytes(largura=2000, altura=1000) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (largura, altura), color="green").save(buf, "PNG")
    return buf.getvalue()


def _png_transparente_bytes(size=(4, 4)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGBA", size, color=(255, 0, 0, 0))
    img.save(buf, "PNG")
    return buf.getvalue()


def _gif_animado_bytes() -> bytes:
    buf = io.BytesIO()
    quadro1 = Image.new("RGB", (4, 4), color="red")
    quadro2 = Image.new("RGB", (4, 4), color="blue")
    quadro1.save(buf, "GIF", save_all=True, append_images=[quadro2])
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _pasta_quion_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "pasta_quion", lambda: tmp_path)
    return tmp_path


def test_processar_upload_png_grava_webp(tmp_path):
    nome = svc.processar_upload("prontuarios", _png_bytes(), "image/png")
    assert nome.endswith(".webp")
    assert svc.NOME_ARQUIVO_RE.match(nome)
    caminho = tmp_path / "uploads_editor" / "prontuarios" / nome
    assert caminho.exists()
    with Image.open(caminho) as img:
        assert img.format == "WEBP"


def test_processar_upload_redimensiona_acima_de_1200px(tmp_path):
    nome = svc.processar_upload("documentos", _png_largo_bytes(2000, 1000), "image/png")
    caminho = tmp_path / "uploads_editor" / "documentos" / nome
    with Image.open(caminho) as img:
        assert img.width == 1200
        assert img.height == 600


def test_processar_upload_achata_transparencia_em_branco(tmp_path):
    nome = svc.processar_upload("pop_modelos", _png_transparente_bytes(), "image/png")
    caminho = tmp_path / "uploads_editor" / "pop_modelos" / nome
    with Image.open(caminho) as img:
        assert img.mode == "RGB"
        assert img.getpixel((0, 0)) == (255, 255, 255)


def test_processar_upload_gif_animado_persiste_apenas_primeiro_quadro(tmp_path):
    nome = svc.processar_upload("documentos", _gif_animado_bytes(), "image/gif")
    caminho = tmp_path / "uploads_editor" / "documentos" / nome
    with Image.open(caminho) as img:
        assert img.format == "WEBP"
        r, g, b = img.getpixel((0, 0))
        assert r > 200 and b < 50  # quadro 1 (vermelho), não o 2º (azul) — tolera ruído do WEBP q80


def test_processar_upload_jpeg_aceito(tmp_path):
    nome = svc.processar_upload("documento_modelos", _jpeg_bytes(), "image/jpeg")
    assert (tmp_path / "uploads_editor" / "documento_modelos" / nome).exists()


def test_processar_upload_mime_fora_da_allowlist_rejeita():
    with pytest.raises(ValueError, match="não permitido"):
        svc.processar_upload("prontuarios", b"<svg></svg>", "image/svg+xml")


def test_processar_upload_tamanho_excedido_rejeita(monkeypatch):
    monkeypatch.setattr(svc, "MAX_BYTES_POR_ARQUIVO", 4)
    with pytest.raises(svc.ArquivoMuitoGrande):
        svc.processar_upload("prontuarios", _png_bytes(), "image/png")


def test_processar_upload_conteudo_invalido_rejeita():
    with pytest.raises(ValueError, match="inválid|corrompid"):
        svc.processar_upload("prontuarios", b"nao e uma imagem", "image/png")


def test_resolver_caminho_contexto_desconhecido_retorna_none(tmp_path):
    nome = svc.processar_upload("prontuarios", _png_bytes(), "image/png")
    assert svc.resolver_caminho("contexto_invalido", nome) is None


def test_resolver_caminho_nome_fora_da_regex_retorna_none():
    assert svc.resolver_caminho("prontuarios", "../../etc/passwd") is None
    assert svc.resolver_caminho("prontuarios", "abc.webp") is None


def test_resolver_caminho_arquivo_inexistente_retorna_none():
    assert svc.resolver_caminho("prontuarios", "a" * 32 + ".webp") is None


def test_resolver_caminho_arquivo_existente_retorna_path(tmp_path):
    nome = svc.processar_upload("prontuarios", _png_bytes(), "image/png")
    caminho = svc.resolver_caminho("prontuarios", nome)
    assert caminho is not None
    assert caminho.exists()
