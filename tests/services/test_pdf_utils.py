import io

import pytest
from PIL import Image

from app.services import editor_imagens as svc_editor
from app.services import pdf_utils


@pytest.fixture(autouse=True)
def _pasta_quion_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(svc_editor, "pasta_quion", lambda: tmp_path)
    monkeypatch.setattr(pdf_utils, "pasta_quion", lambda: tmp_path)
    return tmp_path


def _criar_arquivo_perfil(tmp_path, subpasta: str, nome: str) -> None:
    pasta = tmp_path / "uploads_perfil" / subpasta
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_bytes(b"img-fake-bytes")


def _criar_arquivo(tmp_path, contexto: str, nome: str) -> None:
    pasta = tmp_path / "uploads_editor" / contexto
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_bytes(b"webp-fake-bytes")


def test_resolver_imagens_editor_pdf_reescreve_src_para_file_uri(tmp_path):
    nome = "a" * 32 + ".webp"
    _criar_arquivo(tmp_path, "documentos", nome)
    html = f'<p><img src="/api/editor/imagens/documentos/{nome}" alt="foto"></p>'

    resultado = pdf_utils.resolver_imagens_editor_pdf(html)

    caminho_esperado = (tmp_path / "uploads_editor" / "documentos" / nome).as_uri()
    assert f'src="{caminho_esperado}"' in resultado
    assert 'alt="foto"' in resultado


def test_resolver_imagens_editor_pdf_remove_tag_se_arquivo_ausente(tmp_path):
    nome = "b" * 32 + ".webp"
    html = f'<p>antes</p><img src="/api/editor/imagens/pop_modelos/{nome}"><p>depois</p>'

    resultado = pdf_utils.resolver_imagens_editor_pdf(html)

    assert "<img" not in resultado
    assert "<p>antes</p>" in resultado
    assert "<p>depois</p>" in resultado


def test_resolver_imagens_editor_pdf_remove_tag_se_contexto_invalido(tmp_path):
    nome = "c" * 32 + ".webp"
    html = f'<img src="/api/editor/imagens/contexto_invalido/{nome}">'
    assert pdf_utils.resolver_imagens_editor_pdf(html) == ""


def test_resolver_imagens_editor_pdf_ignora_img_sem_src_de_editor():
    html = '<img src="/static/logo.png">'
    assert pdf_utils.resolver_imagens_editor_pdf(html) == html


def test_resolver_imagens_editor_pdf_conteudo_sem_imagem_inalterado():
    html = "<p><strong>texto</strong></p>"
    assert pdf_utils.resolver_imagens_editor_pdf(html) == html


def test_resolver_imagens_editor_pdf_string_vazia():
    assert pdf_utils.resolver_imagens_editor_pdf("") == ""


# ── resolver_imagens_perfil_pdf ─────────────────────────────────────────────────


def test_resolver_imagens_perfil_pdf_assinatura_reescreve_para_file_uri(tmp_path):
    _criar_arquivo_perfil(tmp_path, "assinaturas", "1_rubrica_123.png")
    html = '<img src="/profissional/assinatura/1_rubrica_123.png" alt="Assinatura" style="max-height:60px;">'

    resultado = pdf_utils.resolver_imagens_perfil_pdf(html)

    caminho_esperado = (tmp_path / "uploads_perfil" / "assinaturas" / "1_rubrica_123.png").as_uri()
    assert f'src="{caminho_esperado}"' in resultado
    assert 'alt="Assinatura"' in resultado


def test_resolver_imagens_perfil_pdf_logomarca_pf_reescreve_para_file_uri(tmp_path):
    _criar_arquivo_perfil(tmp_path, "logomarcas", "1_pf_123.png")
    html = '<img src="/identity/configuracoes/perfil/logomarca/1_pf_123.png" alt="Logomarca">'

    resultado = pdf_utils.resolver_imagens_perfil_pdf(html)

    caminho_esperado = (tmp_path / "uploads_perfil" / "logomarcas" / "1_pf_123.png").as_uri()
    assert f'src="{caminho_esperado}"' in resultado


def test_resolver_imagens_perfil_pdf_logomarca_pj_reescreve_para_file_uri(tmp_path):
    _criar_arquivo_perfil(tmp_path, "logomarcas", "pj_5_123.png")
    html = '<img src="/pessoas-juridicas/5/logomarca/pj_5_123.png" alt="Logomarca">'

    resultado = pdf_utils.resolver_imagens_perfil_pdf(html)

    caminho_esperado = (tmp_path / "uploads_perfil" / "logomarcas" / "pj_5_123.png").as_uri()
    assert f'src="{caminho_esperado}"' in resultado


def test_resolver_imagens_perfil_pdf_remove_tag_se_arquivo_ausente():
    html = '<p>antes</p><img src="/profissional/assinatura/inexistente.png"><p>depois</p>'
    resultado = pdf_utils.resolver_imagens_perfil_pdf(html)
    assert "<img" not in resultado
    assert "<p>antes</p>" in resultado
    assert "<p>depois</p>" in resultado


def test_resolver_imagens_perfil_pdf_ignora_img_de_outra_origem():
    html = '<img src="/api/editor/imagens/documentos/x.webp">'
    assert pdf_utils.resolver_imagens_perfil_pdf(html) == html


def test_resolver_imagens_perfil_pdf_string_vazia():
    assert pdf_utils.resolver_imagens_perfil_pdf("") == ""


# ── gerar_bytes_pdf ─────────────────────────────────────────────────────────────


# Item 25.4: segunda barreira; o PDF não abre arquivo fora de static/ e das pastas de imagens do sistema.
def test_gerar_bytes_pdf_so_le_as_pastas_do_sistema(tmp_path, monkeypatch):
    import weasyprint

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    isca = tmp_path / "fora" / "isca.png"
    isca.parent.mkdir()
    isca.write_bytes(buf.getvalue())
    permitida = tmp_path / "uploads_editor" / "documentos" / "permitida.png"
    permitida.parent.mkdir(parents=True)
    permitida.write_bytes(buf.getvalue())
    pedidos = []
    original = weasyprint.URLFetcher.fetch

    def espiao(self, url, headers=None):
        pedidos.append(url)
        return original(self, url, headers)

    monkeypatch.setattr(weasyprint.URLFetcher, "fetch", espiao)
    html = f'<p>a</p><img src="{isca.as_uri()}"><img src="{permitida.as_uri()}">'

    assert pdf_utils.gerar_bytes_pdf(html).startswith(b"%PDF")
    assert not [url for url in pedidos if "isca.png" in url]
    assert [url for url in pedidos if "permitida.png" in url]
