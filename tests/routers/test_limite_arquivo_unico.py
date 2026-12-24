import re
from pathlib import Path

import pytest

from app.services import arquivos_util, editor_imagens, identidade_sistema, pessoas_juridicas, profissional

_TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"
_JS = Path(__file__).resolve().parents[2] / "app" / "static" / "js"
_DROPZONES = {
    "dropzone-pfx": "certificado",
    "dropzone-logomarca-pf": "imagem",
    "dropzone-logomarca-pj": "imagem",
    "dropzone-assinatura": "imagem",
    "dropzone-marca-icone": "imagem",
    "dropzone-marca-logo": "imagem",
}


# Item 24.148: o forms.js ativa o atributo em qualquer tag, e um > entre aspas não fecha a tag.
_TAG = re.compile(r"<[A-Za-z][\w-]*(?:\"[^\"]*\"|'[^']*'|[^'\">])*>")


def _tags_com_atributo(texto, atributo):
    texto = re.sub(r"\{#.*?#\}|<!--.*?-->", "", texto, flags=re.S)
    nome = re.compile(rf"(?<![\w-]){re.escape(atributo)}(?![\w-])")
    tags = [tag for tag in _TAG.findall(texto) if nome.search(tag)]
    assert len(tags) == len(nome.findall(texto)), f"{atributo} fora de uma tag que a guarda lê"
    return tags


def _rotulos_de_arquivo_unico():
    rotulos = {}
    for caminho in sorted(_TEMPLATES.rglob("*.html")):
        texto = caminho.read_text(encoding="utf-8")
        for tag in _tags_com_atributo(texto, "data-dropzone-single"):
            ident = re.search(r'\bid="([^"]+)"', tag)
            rotulos[ident.group(1) if ident else f"{caminho.name}: campo sem id"] = tag
    return rotulos


def test_limites_vem_de_um_lugar_para_o_servidor_e_o_navegador():
    assert arquivos_util.MAX_BYTES_IMAGEM == 2 * 1024 * 1024
    assert arquivos_util.MAX_BYTES_CERTIFICADO == 1024 * 1024
    assert arquivos_util.limites_arquivo_unico() == {
        "imagem": arquivos_util.MAX_BYTES_IMAGEM,
        "certificado": arquivos_util.MAX_BYTES_CERTIFICADO,
    }
    assert pessoas_juridicas._MAX_BYTES == arquivos_util.MAX_BYTES_IMAGEM
    assert profissional._MAX_BYTES == arquivos_util.MAX_BYTES_IMAGEM
    assert identidade_sistema.MAX_BYTES == arquivos_util.MAX_BYTES_IMAGEM


# Guarda da classe (item 24.106): campo de arquivo único novo tem de dizer o limite que o servidor aplica.
def test_todo_campo_de_arquivo_unico_leva_o_limite_do_servidor():
    rotulos = _rotulos_de_arquivo_unico()
    assert set(_DROPZONES) <= set(rotulos)
    for ident, tag in rotulos.items():
        tipo = _DROPZONES.get(ident)
        assert tipo, f"{ident}: campo de arquivo único sem limite definido em _DROPZONES"
        assert f'data-dropzone-max-bytes="{{{{ LIMITES_ARQUIVO_UNICO.{tipo} }}}}"' in tag, ident


def test_telas_levam_o_limite_em_bytes(client_autenticado):
    certificado = client_autenticado.get("/identity/certificado").text
    perfil = client_autenticado.get("/identity/configuracoes/perfil").text

    assert 'data-dropzone-max-bytes="1048576"' in certificado
    assert ".pfx ou .p12 — máximo 1&nbsp;MB" in certificado
    assert 'data-dropzone-max-bytes="2097152"' in perfil


def test_certificado_maior_que_o_limite_e_recusado_antes_de_abrir(client_autenticado):
    grande = b"0" * (arquivos_util.MAX_BYTES_CERTIFICADO + 1)
    resp = client_autenticado.post(
        "/identity/certificado/importar",
        files={"pfx_arquivo": ("cert.pfx", grande, "application/octet-stream")},
        data={"pfx_senha": "qualquer", "alias": ""},
        follow_redirects=False,
    )

    assert resp.status_code == 422
    assert "Arquivo muito grande. Máximo 1 MB." in resp.text


def test_forms_js_confere_o_tamanho_antes_de_enviar(client):
    resp = client.get("/static/js/modules/forms.js")
    assert resp.status_code == 200
    js = resp.text

    assert "Number(dropzone.getAttribute('data-dropzone-max-bytes')) || 0;" in js
    assert "if (maxBytes && file.size > maxBytes) {" in js
    assert "fileInput.value = '';" in js
    assert "btnEnviar.disabled = !_algumArquivo(fileInput.form);" in js
    assert "Escolha um arquivo menor. Nada foi enviado." in js


def test_guarda_acha_o_atributo_em_qualquer_tag_e_com_maior_entre_aspas():
    texto = '<div data-x="a > b" data-dropzone-single id="z">{# data-dropzone-single #}<!-- data-dropzone-single -->'
    assert _tags_com_atributo(texto, "data-dropzone-single") == ['<div data-x="a > b" data-dropzone-single id="z">']
    with pytest.raises(AssertionError):
        _tags_com_atributo("<p>use data-dropzone-single no rótulo</p>", "data-dropzone-single")


# Item 24.147: "tem 20 MB e passa do limite de 20 MB" não pode aparecer; o tamanho sobe e o limite desce.
def test_format_js_arredonda_o_tamanho_para_cima_e_o_limite_para_baixo(client):
    js = client.get("/static/js/modules/format.js").text
    assert "return arredondar((bytes * 100) / _BYTES_MB) / 100;" in js
    assert "return _mbEmCentesimos(bytes, Math.ceil).toLocaleString('pt-BR', { maximumFractionDigits: 2 })" in js
    assert "return _mbEmCentesimos(bytes, Math.floor).toLocaleString('pt-BR', { maximumFractionDigits: 2 })" in js
    assert "fmtMbParaCima, fmtMbParaBaixo };" in js


def test_todo_aviso_de_tamanho_contra_limite_usa_o_format_js():
    avisos = sorted(
        caminho.relative_to(_JS).as_posix()
        for caminho in _JS.rglob("*.js")
        if "do limite de" in caminho.read_text(encoding="utf-8")
    )
    assert avisos == ["modules/editor-imagem.js", "modules/envio-anexos.js", "modules/forms.js"]
    for nome in avisos:
        texto = (_JS / nome).read_text(encoding="utf-8")
        assert "QiON.Format.fmtMbParaCima(" in texto, nome
        assert "QiON.Format.fmtMbParaBaixo(" in texto, nome
        assert "maximumFractionDigits: 1" not in texto, nome


def test_botao_de_imagem_do_editor_confere_o_tamanho_antes_de_enviar(client):
    js = client.get("/static/js/modules/editor-imagem.js").text
    assert "const max = Number(quill.container.dataset.imagemMaxBytes) || 0;" in js
    assert "if (max && file.size > max) {" in js
    assert "Escolha uma imagem menor. Nada foi enviado." in js
    assert "if (resp.status === 413) throw new Error('grande-demais');" in js


# Item 24.148: o limite da imagem do editor é o do servidor (editor_imagens), lido do mesmo lugar que os anexos.
def test_todo_editor_com_imagem_leva_o_limite_do_servidor():
    assert editor_imagens.MAX_BYTES_POR_ARQUIVO == arquivos_util.limites_envio_navegador()["max_arquivo"]
    editores = [
        tag
        for caminho in sorted(_TEMPLATES.rglob("*.html"))
        for tag in _tags_com_atributo(caminho.read_text(encoding="utf-8"), "data-contexto-imagem")
    ]
    assert len(editores) == 5
    for tag in editores:
        assert 'data-imagem-max-bytes="{{ LIMITES_ANEXOS.max_arquivo }}"' in tag, tag


def test_editor_de_texto_leva_o_limite_da_imagem_em_bytes(client_autenticado):
    assert 'data-imagem-max-bytes="20971520"' in client_autenticado.get("/pops/novo").text
