import io

import pytest
from PIL import Image

from app.services import arquivos_util as util


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color="red").save(buf, "PNG")
    return buf.getvalue()


def test_salvar_bytes_tipo_nao_permitido_rejeita(tmp_path):
    with pytest.raises(ValueError, match="não permitido"):
        util.salvar_bytes(b"conteudo", "application/x-msdownload", "arquivo.exe", tmp_path)


def test_salvar_bytes_excede_limite_rejeita(tmp_path, monkeypatch):
    monkeypatch.setattr(util, "MAX_BYTES_POR_ARQUIVO", 4)
    with pytest.raises(ValueError, match="excede o limite"):
        util.salvar_bytes(b"conteudo grande", "text/plain", "grande.txt", tmp_path)


def test_salvar_bytes_assinatura_invalida_rejeita(tmp_path):
    with pytest.raises(ValueError, match="não corresponde ao tipo"):
        util.salvar_bytes(b"nao e um pdf de verdade", "application/pdf", "falso.pdf", tmp_path)


def test_salvar_bytes_grava_arquivo_com_extensao_correta(tmp_path):
    resultado = util.salvar_bytes(b"conteudo texto", "text/plain", "notas.txt", tmp_path)
    assert resultado["caminho_arquivo"].endswith(".txt")
    assert resultado["mime_type"] == "text/plain"
    assert resultado["tamanho_bytes"] == len(b"conteudo texto")
    assert (tmp_path / resultado["nome_arquivo_armazenado"]).exists()


def test_salvar_bytes_sem_preview_para_tipo_comum(tmp_path):
    resultado = util.salvar_bytes(_png_bytes(), "image/png", "foto.png", tmp_path)
    assert resultado["caminho_preview"] is None


def test_salvar_bytes_tiff_gera_preview_webp(tmp_path):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color="blue").save(buf, "TIFF")
    resultado = util.salvar_bytes(buf.getvalue(), "image/tiff", "scan.tiff", tmp_path)
    assert resultado["caminho_preview"] is not None
    assert resultado["caminho_preview"].endswith(".webp")
    assert (tmp_path / resultado["caminho_preview"].split("\\")[-1].split("/")[-1]).exists()


def test_salvar_bytes_imagem_corrompida_rejeitada(tmp_path):
    with pytest.raises(ValueError, match="inválida|corrompido"):
        util.salvar_bytes(b"nao e uma imagem", "image/png", "falsa.png", tmp_path)


@pytest.mark.parametrize(
    "extensao, mime_esperado",
    [
        (".jpg", "image/jpeg"),
        (".jpeg", "image/jpeg"),
        (".tiff", "image/tiff"),
        (".tif", "image/tiff"),
        (".heic", "image/heic"),
        (".heif", "image/heif"),
        (".pdf", "application/pdf"),
        (".stl", "model/stl"),
        (".rar", "application/vnd.rar"),
        (".mp4", "video/mp4"),
    ],
)
def test_extensao_para_mime_cobre_canonicas_e_aliases(extensao, mime_esperado):
    assert util.EXTENSAO_PARA_MIME[extensao] == mime_esperado


def test_extensao_para_mime_nao_inclui_extensao_fora_da_allowlist():
    assert ".exe" not in util.EXTENSAO_PARA_MIME
    assert ".svg" not in util.EXTENSAO_PARA_MIME


# ── resolver_mime ────────────────────────────────────────────────────────────


def test_resolver_mime_content_type_reconhecido_retorna_inalterado():
    assert util.resolver_mime("application/pdf", "arquivo.txt") == "application/pdf"


def test_resolver_mime_dcm_com_content_type_vazio_resolve_por_extensao():
    assert util.resolver_mime("", "exame.dcm") == "application/dicom"


def test_resolver_mime_dcm_com_content_type_octet_stream_resolve_por_extensao():
    assert util.resolver_mime("application/octet-stream", "exame.DCM") == "application/dicom"


def test_resolver_mime_zip_com_content_type_alias_windows_resolve_por_extensao():
    assert util.resolver_mime("application/x-zip-compressed", "pacote.zip") == "application/zip"


def test_resolver_mime_extensao_fora_da_allowlist_retorna_content_type_original():
    assert util.resolver_mime("application/x-msdownload", "virus.exe") == "application/x-msdownload"


# ── STL, RAR e MP4 (item 24.85) ──────────────────────────────────────────────

_STL_TEXTO = b"solid arcada\n  facet normal 0 0 1\n  endfacet\nendsolid arcada\n"
_STL_BINARIO = b"\x00" * 80 + (2).to_bytes(4, "little") + b"\x00" * 100
_STL_MESHMIXER = b"exportado pelo Meshmixer".ljust(80, b" ") + (1).to_bytes(4, "little") + b"\x00" * 150
_RAR_V4 = b"Rar!\x1a\x07\x00" + b"\x00" * 20
_RAR_V5 = b"Rar!\x1a\x07\x01\x00" + b"\x00" * 20
_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 20


@pytest.mark.parametrize(
    ("conteudo", "mime", "extensao"),
    [
        (_STL_TEXTO, "model/stl", ".stl"),
        (_STL_BINARIO, "model/stl", ".stl"),
        (_STL_MESHMIXER, "model/stl", ".stl"),
        (_RAR_V4, "application/vnd.rar", ".rar"),
        (_RAR_V5, "application/vnd.rar", ".rar"),
        (_MP4, "video/mp4", ".mp4"),
    ],
)
def test_salvar_bytes_aceita_stl_rar_e_mp4_sem_previa(tmp_path, conteudo, mime, extensao):
    resultado = util.salvar_bytes(conteudo, mime, "original" + extensao, tmp_path)
    assert resultado["nome_arquivo_armazenado"].endswith(extensao)
    assert resultado["caminho_preview"] is None
    assert (tmp_path / resultado["nome_arquivo_armazenado"]).read_bytes() == conteudo


@pytest.mark.parametrize(
    ("conteudo", "mime", "mensagem"),
    [
        (b"curto", "model/stl", "STL inválido"),
        (b"\x00" * 80 + (3).to_bytes(4, "little") + b"\x00" * 100, "model/stl", "STL inválido"),
        (b"PK\x03\x04 nao e rar", "application/vnd.rar", "não corresponde ao tipo"),
        (b"\x00\x00\x00\x18moovisom", "video/mp4", "MP4 inválido"),
    ],
)
def test_salvar_bytes_recusa_stl_rar_e_mp4_com_conteudo_errado(tmp_path, conteudo, mime, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        util.salvar_bytes(conteudo, mime, "arquivo", tmp_path)


def test_limite_de_100_mb_so_para_stl_rar_e_mp4(tmp_path, monkeypatch):
    monkeypatch.setattr(util, "MAX_BYTES_POR_ARQUIVO", 10)
    monkeypatch.setattr(util, "MAX_BYTES_ARQUIVO_GRANDE", 200)
    assert util.salvar_bytes(_STL_BINARIO, "model/stl", "a.stl", tmp_path)["tamanho_bytes"] == 184
    assert util.validar_apenas(_MP4, "video/mp4", "v.mp4")["tamanho_bytes"] == len(_MP4)
    with pytest.raises(ValueError, match="excede o limite de 100 MB"):
        util.validar_apenas(_RAR_V5 + b"\x00" * 200, "application/vnd.rar", "grande.rar")
    with pytest.raises(ValueError, match="excede o limite de 20 MB"):
        util.validar_apenas(b"%PDF-1.4 maior que dez", "application/pdf", "laudo.pdf")


def test_limites_reais_e_tipos_grandes():
    assert util.MAX_BYTES_POR_ARQUIVO == 20 * 1024 * 1024
    assert util.MAX_BYTES_ARQUIVO_GRANDE == 100 * 1024 * 1024
    assert {util.MIME_PERMITIDOS[mime] for mime in util.MIMES_ARQUIVO_GRANDE} == {".stl", ".rar", ".mp4"}


@pytest.mark.parametrize(
    ("content_type", "nome", "mime_esperado"),
    [
        ("application/vnd.ms-pki.stl", "arcada.stl", "model/stl"),
        ("application/octet-stream", "arcada.STL", "model/stl"),
        ("application/x-rar-compressed", "modelos.rar", "application/vnd.rar"),
        ("", "video.MP4", "video/mp4"),
        ("video/mp4", "video.mp4", "video/mp4"),
    ],
)
def test_resolver_mime_stl_rar_e_mp4(content_type, nome, mime_esperado):
    assert util.resolver_mime(content_type, nome) == mime_esperado


def _imagem_bytes(formato: str) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (4, 4), color="red")
    if formato == "MPO":
        img.save(buf, "MPO", save_all=True, append_images=[Image.new("RGB", (2, 2))])
    else:
        img.save(buf, formato)
    return buf.getvalue()


@pytest.mark.parametrize(("formato", "extensao"), [("PNG", "png"), ("JPEG", "jpg"), ("MPO", "jpg"), ("WEBP", "webp")])
def test_extensao_da_imagem_vem_do_conteudo(formato, extensao):
    assert util.extensao_da_imagem(_imagem_bytes(formato), 2 * 1024 * 1024) == extensao


def test_extensao_da_imagem_recusa_formato_fora_da_lista():
    with pytest.raises(ValueError, match="Formato não suportado"):
        util.extensao_da_imagem(_imagem_bytes("GIF"), 2 * 1024 * 1024)


def test_extensao_da_imagem_recusa_arquivo_que_nao_e_imagem():
    with pytest.raises(ValueError, match="Arquivo de imagem inválido"):
        util.extensao_da_imagem(b"%PDF-1.4", 2 * 1024 * 1024)


def test_extensao_da_imagem_recusa_acima_do_limite():
    with pytest.raises(ValueError, match="Imagem muito grande. Máximo 2 MB."):
        util.extensao_da_imagem(_imagem_bytes("PNG") + b"x" * (2 * 1024 * 1024), 2 * 1024 * 1024)


def test_conferir_tamanho_recusa_pelo_tamanho_sem_ler_o_arquivo(monkeypatch):
    monkeypatch.setattr(util, "MAX_BYTES_POR_ARQUIVO", 5)

    util.conferir_tamanho(5, "application/pdf", "exame.pdf")
    with pytest.raises(ValueError, match="excede o limite de 20 MB"):
        util.conferir_tamanho(6, "application/pdf", "exame.pdf")


# Item 25.4: a conta de pixels vem do cabeçalho, antes de decodificar a imagem.
def test_limite_de_pixels_e_64_milhoes():
    assert util.MAX_PIXELS_IMAGEM == 64_000_000


def test_validar_assinatura_recusa_imagem_acima_do_limite_de_pixels(monkeypatch):
    monkeypatch.setattr(util, "MAX_PIXELS_IMAGEM", 15, raising=False)

    with pytest.raises(ValueError, match="megapixels"):
        util.validar_assinatura(_png_bytes(), "image/png")


# Item 19.178: com o limite verdadeiro. A imagem de 1 bit tem 100 megapixels em cerca de 12 KB, abaixo dos cerca de
# 179 megapixels em que o próprio Pillow já recusa (acima de cerca de 89 megapixels ele só avisa).
@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_validar_assinatura_recusa_imagem_real_acima_de_64_megapixels():
    saida = io.BytesIO()
    Image.new("1", (10_000, 10_000)).save(saida, format="PNG")

    with pytest.raises(ValueError, match="64 megapixels"):
        util.validar_assinatura(saida.getvalue(), "image/png")


def test_extensao_da_imagem_recusa_imagem_acima_do_limite_de_pixels(monkeypatch):
    monkeypatch.setattr(util, "MAX_PIXELS_IMAGEM", 15, raising=False)

    with pytest.raises(ValueError, match="megapixels"):
        util.extensao_da_imagem(_png_bytes(), util.MAX_BYTES_IMAGEM)


def test_previa_nao_abre_imagem_acima_do_limite_de_pixels(tmp_path, monkeypatch):
    monkeypatch.setattr(util, "MAX_PIXELS_IMAGEM", 15, raising=False)

    assert util.gerar_preview_webp(_png_bytes(), tmp_path) is None
    assert list(tmp_path.iterdir()) == []
