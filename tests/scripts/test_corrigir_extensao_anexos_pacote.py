import importlib
import io
import zipfile

import pytest
from PIL import Image

from app.services import arquivos_util
from app.services.implantacao import loader_agendamento_anexos, loader_paciente_anexos

_CAB_06 = b"agendamento_id_legado;arquivo_origem;nome_original\n"
_CAB_10 = b"paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original\n"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def _modulo():
    return importlib.import_module("scripts.corrigir_extensao_anexos_pacote")


def _imagem(formato: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(buffer, format=formato)
    return buffer.getvalue()


def _zip_bytes(arquivos: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    return buffer.getvalue()


def _entrada_ole(nome: str) -> bytes:
    return (nome.encode("utf-16-le") + b"\x00\x00").ljust(64, b"\x00") + ((len(nome) + 1) * 2).to_bytes(2, "little")


def _amostras() -> dict[str, bytes]:
    return {
        ".jpg": _imagem("JPEG"),
        ".png": _imagem("PNG"),
        ".gif": _imagem("GIF"),
        ".webp": _imagem("WEBP"),
        ".tiff": _imagem("TIFF"),
        ".bmp": _imagem("BMP"),
        ".heic": _imagem("HEIF"),
        ".pdf": b"%PDF-1.4 ficticio",
        ".rtf": b"{\\rtf1 ficticio}",
        ".dcm": b"\x00" * 128 + b"DICM" + b"\x00" * 16,
        ".docx": _zip_bytes({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w/>"}),
        ".xlsx": _zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<x/>"}),
        ".odt": _zip_bytes({"mimetype": b"application/vnd.oasis.opendocument.text", "content.xml": b"<o/>"}),
        ".ods": _zip_bytes({"mimetype": b"application/vnd.oasis.opendocument.spreadsheet", "content.xml": b"<o/>"}),
        ".zip": _zip_bytes({"exame/laudo.txt": b"ficticio"}),
        ".doc": _OLE + _entrada_ole("WordDocument"),
        ".xls": _OLE + _entrada_ole("Workbook"),
        ".rar": b"Rar!\x1a\x07\x01\x00ficticio",
    }


def _pacote(tmp_path, linhas_06: bytes, linhas_10: bytes, anexos: dict[str, bytes], como_zip: bool = True):
    arquivos = {"06_agendamento_anexos.csv": _CAB_06 + linhas_06, "10_paciente_anexos.csv": _CAB_10 + linhas_10}
    arquivos.update({f"anexos/{nome}": conteudo for nome, conteudo in anexos.items()})
    if como_zip:
        caminho = tmp_path / "pacote.zip"
        caminho.write_bytes(_zip_bytes(arquivos))
        return caminho
    pasta = tmp_path / "pacote"
    for nome, conteudo in arquivos.items():
        destino = pasta / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)
    return pasta


def _situacoes(mudancas):
    return [(m.arquivo, m.registro, m.situacao, m.extensao_antes, m.extensao_nova) for m in mudancas]


def test_jfif_vira_jpg_e_o_resto_do_arquivo_fica_byte_a_byte(tmp_path):
    mod = _modulo()
    linhas_06 = b'"100";"100/exame.pdf";"exame.pdf"\r\n101;101/foto.jfif;Foto da face.jfif\r\n'
    caminho = _pacote(tmp_path, linhas_06, b"", {"100/exame.pdf": b"%PDF-1.4", "101/foto.jfif": _imagem("JPEG")})
    saidas, mudancas, contagens = mod.corrigir(caminho)
    esperado = _CAB_06 + b'"100";"100/exame.pdf";"exame.pdf"\r\n101;101/foto.jfif;Foto da face.jpg\r\n'
    assert saidas["06_agendamento_anexos.csv"] == esperado
    assert saidas["10_paciente_anexos.csv"] == _CAB_10
    assert _situacoes(mudancas) == [("06_agendamento_anexos.csv", 3, "corrigido", ".jfif", ".jpg")]
    assert contagens["06_agendamento_anexos.csv"] == {"mantido": 1, "corrigido": 1}


@pytest.mark.parametrize("extensao", list(_amostras()))
def test_sem_extensao_ganha_a_extensao_do_conteudo_e_passa_no_servidor(tmp_path, extensao):
    mod = _modulo()
    conteudo = _amostras()[extensao]
    caminho = _pacote(tmp_path, b"", b"10;;2020-01-01;10/98765;\n", {"10/98765": conteudo})
    saidas, mudancas, _contagens = mod.corrigir(caminho)
    assert saidas["10_paciente_anexos.csv"] == _CAB_10 + f"10;;2020-01-01;10/98765;98765{extensao}\n".encode()
    assert _situacoes(mudancas) == [("10_paciente_anexos.csv", 2, "corrigido", "", extensao)]
    arquivos_util.validar_assinatura(conteudo, arquivos_util.EXTENSAO_PARA_MIME[mudancas[0].extensao_nova])


@pytest.mark.parametrize(
    ("nome_original", "conteudo"),
    [
        (b"video.mov", b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  "),
        (b"imagem.avif", b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1miaf"),
        (b"modelos.7z", b"7z\xbc\xaf\x27\x1c\x00\x04ficticio"),
        (b"arcada.stl", b"curto"),
        (b"video.mp4", b"\x00\x00\x00\x18moovisom"),
        (b"", b"texto sem extensao"),
        (b"apresentacao.pptx", None),
        (b"planilha", _OLE),
    ],
)
def test_conteudo_fora_da_lista_tira_a_linha(tmp_path, nome_original, conteudo):
    mod = _modulo()
    if conteudo is None:
        conteudo = _zip_bytes({"[Content_Types].xml": b"<Types/>", "ppt/presentation.xml": b"<p/>"})
    linhas_06 = b"100;100/1;" + nome_original + b"\n100;100/exame.pdf;exame.pdf\n"
    caminho = _pacote(tmp_path, linhas_06, b"", {"100/1": conteudo, "100/exame.pdf": b"%PDF-1.4"})
    saidas, mudancas, _contagens = mod.corrigir(caminho)
    assert saidas["06_agendamento_anexos.csv"] == _CAB_06 + b"100;100/exame.pdf;exame.pdf\n"
    [mudanca] = mudancas
    assert (mudanca.registro, mudanca.situacao, mudanca.extensao_nova) == (2, "fora", "")


@pytest.mark.parametrize(
    ("nome_original", "conteudo", "nome_esperado"),
    [
        (b"laudo.pdf", "JPEG", b"laudo.jpg"),
        (b"raio x 12.05.2023", "PNG", b"raio x 12.05.2023.png"),
        (b"FOTO.JPG", "PNG", b"FOTO.JPG"),
        (b"notas.txt", None, b"notas.txt"),
        (b"lista.csv", None, b"lista.csv"),
    ],
)
def test_so_troca_o_que_o_servidor_recusa(tmp_path, nome_original, conteudo, nome_esperado):
    mod = _modulo()
    bytes_anexo = _imagem(conteudo) if conteudo else b"linha 1\nlinha 2\n"
    caminho = _pacote(tmp_path, b"100;100/1;" + nome_original + b"\n", b"", {"100/1": bytes_anexo})
    saidas, _mudancas, _contagens = mod.corrigir(caminho)
    assert saidas["06_agendamento_anexos.csv"] == _CAB_06 + b"100;100/1;" + nome_esperado + b"\n"


def test_linhas_que_o_script_nao_confere_ficam_como_estao(tmp_path):
    mod = _modulo()
    grande = b"%PDF-" + b"0" * mod.MAX_BYTES_ANEXO
    linhas_06 = b"100;100/ausente.jpeg;\n100;../fora.pdf;\n100;100/grande.pdf;\n100;100/imagem.tga;x.jpg\n100;;y.pdf\n"
    caminho = _pacote(tmp_path, linhas_06, b"", {"100/grande.pdf": grande, "100/imagem.tga": b"\x00\x00\x02ficticio"})
    saidas, mudancas, contagens = mod.corrigir(caminho)
    assert saidas["06_agendamento_anexos.csv"] == _CAB_06 + linhas_06
    assert [(m.registro, m.situacao, m.motivo) for m in mudancas] == [
        (2, "nao_conferido", "arquivo ausente ou fora de anexos/"),
        (3, "nao_conferido", "arquivo ausente ou fora de anexos/"),
        (4, "nao_conferido", "acima de 20 MB"),
        (5, "nao_conferido", "imagem que o servidor confere ao abrir"),
        (6, "nao_conferido", "arquivo ausente ou fora de anexos/"),
    ]
    assert contagens["06_agendamento_anexos.csv"] == {"nao_conferido": 5}


def test_pasta_e_zip_dao_o_mesmo_resultado_com_marca_utf8(tmp_path):
    mod = _modulo()
    linhas_10 = "10;P1;2020-01-01;10/mão;Radiografia\n".encode()
    anexos = {"10/mão": _imagem("PNG")}
    pasta = _pacote(tmp_path / "a", b"", linhas_10, anexos, como_zip=False)
    (pasta / "10_paciente_anexos.csv").write_bytes(b"\xef\xbb\xbf" + _CAB_10 + linhas_10)
    zip_caminho = tmp_path / "b.zip"
    with zipfile.ZipFile(zip_caminho, "w") as zf:
        for item in sorted(pasta.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(pasta).as_posix())
    resultado_pasta = mod.corrigir(pasta)[0]
    assert resultado_pasta == mod.corrigir(zip_caminho)[0]
    esperado = b"\xef\xbb\xbf" + _CAB_10 + "10;P1;2020-01-01;10/mão;Radiografia.png\n".encode()
    assert resultado_pasta["10_paciente_anexos.csv"] == esperado


def test_main_grava_os_tres_arquivos_e_a_tela_nao_mostra_valores(tmp_path, capsys):
    mod = _modulo()
    linhas_06 = b"100;100/laudo_fulano;laudo_fulano\n100;100/video_fulano.mov;video_fulano.mov\n"
    anexos = {"100/laudo_fulano": b"%PDF-1.4", "100/video_fulano.mov": b"\x00\x00\x00\x14ftypqt  "}
    caminho = _pacote(tmp_path, linhas_06, b"", anexos)
    saida = tmp_path / "saida"
    assert mod.main([str(caminho), str(saida)]) == 0
    assert sorted(p.name for p in saida.iterdir()) == [
        "06_agendamento_anexos.csv",
        "10_paciente_anexos.csv",
        "extensoes_anexos.csv",
    ]
    tela = capsys.readouterr().out
    assert "fulano" not in tela
    assert "06_agendamento_anexos.csv: 2 registro(s) de dados; mantido 0, corrigido 1, fora 1, nao_conferido 0" in tela
    assert "corrigido;06_agendamento_anexos.csv;(sem extensão);.pdf;1" in tela
    assert "fora;06_agendamento_anexos.csv;.mov;;1" in tela
    relatorio = (saida / "extensoes_anexos.csv").read_bytes().decode("utf-8-sig").splitlines()
    assert relatorio == [
        "arquivo;registro;linha_fisica;situacao;extensao_antes;extensao_nova;motivo;arquivo_origem",
        "06_agendamento_anexos.csv;2;2;corrigido;;.pdf;;100/laudo_fulano",
        "06_agendamento_anexos.csv;3;3;fora;.mov;;conteúdo de tipo fora da lista;100/video_fulano.mov",
    ]


def test_extensao_desconhecida_aparece_na_tela_como_outra(tmp_path, capsys):
    mod = _modulo()
    caminho = _pacote(tmp_path, b"100;100/1;Maria.Silva\n", b"", {"100/1": b"texto"})
    assert mod.main([str(caminho), str(tmp_path / "saida")]) == 0
    tela = capsys.readouterr().out
    assert "Silva" not in tela
    assert "fora;06_agendamento_anexos.csv;(outra);;1" in tela


@pytest.mark.parametrize(
    ("csv_06", "trecho"),
    [
        (b"agendamento_id_legado;arquivo_origem\n100;100/1\n", "cabeçalho diferente do layout"),
        (_CAB_06 + b"100;100/1\n", "número de colunas diferente do cabeçalho no registro 2"),
        (_CAB_06 + "100;100/1;Avaliação\n".encode("cp1252"), "não está em UTF-8"),
    ],
)
def test_pacote_com_problema_de_arquivo_e_recusado_sem_gravar(tmp_path, capsys, csv_06, trecho):
    mod = _modulo()
    caminho = _pacote(tmp_path, b"", b"", {}, como_zip=False)
    (caminho / "06_agendamento_anexos.csv").write_bytes(csv_06)
    saida = tmp_path / "saida"
    assert mod.main([str(caminho), str(saida)]) == 1
    assert trecho in capsys.readouterr().out
    assert not saida.exists()


def test_argumentos_invalidos_saem_dois(tmp_path, capsys):
    mod = _modulo()
    caminho = _pacote(tmp_path, b"", b"", {})
    existente = tmp_path / "existente"
    existente.mkdir()
    nao_zip = tmp_path / "nao_e_zip.zip"
    nao_zip.write_bytes(b"isto nao e um zip")
    assert mod.main([str(caminho)]) == 2
    assert mod.main([str(tmp_path / "nao_existe.zip"), str(tmp_path / "s1")]) == 2
    assert mod.main([str(nao_zip), str(tmp_path / "s2")]) == 2
    assert mod.main([str(caminho), str(existente)]) == 2
    assert "A pasta de saída já existe" in capsys.readouterr().out
    assert not (tmp_path / "s1").exists()


def test_extensoes_assinaturas_e_cabecalhos_iguais_aos_do_servidor():
    mod = _modulo()
    mimes = arquivos_util.EXTENSAO_PARA_MIME
    assert set(mimes) == mod.EXTENSOES_PERMITIDAS
    assert {ext for ext, mime in mimes.items() if mime in arquivos_util._MIME_IMAGEM_PIL} == mod.IMAGENS
    assert {ext for ext, mime in mimes.items() if mime in arquivos_util._ASSINATURAS_BYTES} == set(mod.ASSINATURAS)
    for extensao, assinatura in mod.ASSINATURAS.items():
        assert arquivos_util._ASSINATURAS_BYTES[mimes[extensao]] == assinatura
    assert mimes[mod.DICOM] == "application/dicom"
    assert {mimes[ext] for ext in mod.SEM_ASSINATURA} == {"text/plain", "text/csv"}
    assert set(_amostras()) | mod.SEM_ASSINATURA | {mod.STL, mod.MP4} == set(arquivos_util.MIME_PERMITIDOS.values())
    assert mimes[mod.STL] == "model/stl"
    assert mimes[mod.MP4] == "video/mp4"
    assert arquivos_util.MAX_BYTES_POR_ARQUIVO == mod.MAX_BYTES_ANEXO
    assert arquivos_util.MAX_BYTES_ARQUIVO_GRANDE == mod.MAX_BYTES_ANEXO_GRANDE
    assert {arquivos_util.MIME_PERMITIDOS[mime] for mime in arquivos_util.MIMES_ARQUIVO_GRANDE} == mod.GRANDES
    assert mod.CABECALHOS["06_agendamento_anexos.csv"] == loader_agendamento_anexos._CABECALHO
    assert mod.CABECALHOS["10_paciente_anexos.csv"] == loader_paciente_anexos._CABECALHO


_STL_MESHMIXER = b"exportado pelo Meshmixer".ljust(80, b" ") + (1).to_bytes(4, "little") + b"\x00" * 150
_STL_CURTO_NA_CONTAGEM = b"\x00" * 80 + (9).to_bytes(4, "little") + b"\x00" * 100


@pytest.mark.parametrize(
    "conteudo",
    [b"solid a\nendsolid a\n", b"  SOLID a\n", _STL_MESHMIXER, _STL_CURTO_NA_CONTAGEM, b"curto", b"\x00" * 83],
)
def test_regra_do_stl_igual_a_do_servidor(conteudo):
    mod = _modulo()
    try:
        arquivos_util.validar_assinatura(conteudo, "model/stl")
        servidor = True
    except ValueError:
        servidor = False
    assert mod.stl_valido(conteudo[:4096], len(conteudo)) is servidor


@pytest.mark.parametrize(
    ("nome", "conteudo"),
    [
        ("arcada.stl", _STL_MESHMIXER),
        ("modelo.STL", b"solid modelo\nendsolid modelo\n"),
        ("modelos.rar", b"Rar!\x1a\x07\x00ficticio"),
        ("consulta.mp4", b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"),
    ],
)
def test_stl_rar_e_mp4_que_conferem_ficam_no_pacote(tmp_path, nome, conteudo):
    mod = _modulo()
    linha = f"10;;2020-01-01;10/{nome};{nome}\n".encode()
    caminho = _pacote(tmp_path, b"", linha, {f"10/{nome}": conteudo})
    saidas, mudancas, contagens = mod.corrigir(caminho)
    assert saidas["10_paciente_anexos.csv"] == _CAB_10 + linha
    assert mudancas == []
    assert contagens["10_paciente_anexos.csv"] == {"mantido": 1}


def test_limite_de_100_mb_para_stl_rar_e_mp4_e_de_20_mb_para_os_outros(tmp_path, monkeypatch):
    mod = _modulo()
    monkeypatch.setattr(mod, "MAX_BYTES_ANEXO", 200)
    monkeypatch.setattr(mod, "MAX_BYTES_ANEXO_GRANDE", 400)
    anexos = {
        "100/a.stl": _STL_MESHMIXER,
        "100/b.stl": _STL_MESHMIXER + b"\x00" * 200,
        "100/c.pdf": b"%PDF-" + b"0" * 300,
        "100/d": b"Rar!\x1a\x07\x01\x00" + b"0" * 300,
        "100/e.rar": _zip_bytes({"x.txt": b"0" * 10}),
        "100/f.rar": _zip_bytes({"x.txt": b"0" * 250}),
    }
    linhas_06 = b"100;100/a.stl;\n100;100/b.stl;\n100;100/c.pdf;\n100;100/d;\n100;100/e.rar;\n100;100/f.rar;\n"
    caminho = _pacote(tmp_path, linhas_06, b"", anexos, como_zip=False)
    _saidas, mudancas, contagens = mod.corrigir(caminho)
    assert [(m.registro, m.situacao, m.extensao_nova, m.motivo) for m in mudancas] == [
        (3, "nao_conferido", "", "acima de 100 MB"),
        (4, "nao_conferido", "", "acima de 20 MB"),
        (5, "nao_conferido", "", "acima de 20 MB"),
        (6, "corrigido", ".zip", ""),
        (7, "nao_conferido", "", "acima de 20 MB"),
    ]
    assert contagens["06_agendamento_anexos.csv"] == {"mantido": 1, "nao_conferido": 4, "corrigido": 1}
