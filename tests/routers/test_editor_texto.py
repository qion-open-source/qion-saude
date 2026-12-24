import hashlib
import re
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parents[2] / "app"
_MODULO = _APP / "static" / "js" / "modules" / "editor-texto.js"
_VENDOR_IMAGEM = _APP / "static" / "vendor" / "quill-resize-module"
_VENDOR_TABELA = _APP / "static" / "vendor" / "quill-table-better"
_TELAS_COM_EDITOR = [
    "documentos/editor.html",
    "documentos/modelos/form.html",
    "pops/form.html",
    "pops/imprimir.html",
    "prontuarios/editor.html",
    "prontuarios/modelos/form.html",
]
_CLASSES = [
    "ql-font-arial",
    "ql-font-times",
    "ql-font-courier",
    "ql-size-small",
    "ql-size-large",
    "ql-size-huge",
    "ql-align-left",
    "ql-align-center",
    "ql-align-right",
    "ql-align-justify",
    *[f"ql-indent-{nivel}" for nivel in range(1, 9)],
]


def _css(nome: str) -> str:
    return (_APP / "static" / "css" / nome).read_text(encoding="utf-8")


@pytest.mark.parametrize("classe", _CLASSES)
def test_formatacao_do_editor_tem_estilo_na_tela(classe):
    assert re.search(rf"\.rich-content \.{classe}\b", _css("utilities.css"))


@pytest.mark.parametrize("classe", _CLASSES)
def test_formatacao_do_editor_tem_estilo_no_pdf(classe):
    assert re.search(rf"\.doc-conteudo \.{classe}\b", _css("pdf.css"))


def test_fontes_e_alinhamentos_do_modulo():
    assert _MODULO.exists()
    js = _MODULO.read_text(encoding="utf-8")
    fontes = re.search(r"const _FONTES = \[([^\]]*)\]", js)
    alinhamentos = re.search(r"const _ALINHAMENTOS = \[([^\]]*)\]", js)
    assert fontes and re.findall(r"'(\w+)'", fontes.group(1)) == ["arial", "times", "courier"]
    assert alinhamentos and re.findall(r"'(\w+)'", alinhamentos.group(1)) == ["left", "center", "right", "justify"]


def test_conteudo_do_editor_so_entra_e_sai_pelo_modulo_compartilhado():
    arquivos = [*(_APP / "static" / "js").rglob("*.js"), *(_APP / "templates").rglob("*.html")]
    convert = sorted(p.name for p in arquivos if "clipboard.convert(" in p.read_text(encoding="utf-8"))
    inner = sorted(p.name for p in arquivos if "quill.root.innerHTML" in p.read_text(encoding="utf-8"))
    assert convert == ["editor-texto.js"]
    assert inner == []


def test_modulo_de_imagem_guardado_no_projeto_com_a_licenca():
    js = _VENDOR_IMAGEM / "quill-resize-module.min.js"
    assert js.exists() and (_VENDOR_IMAGEM / "LICENSE").exists()
    assert hashlib.sha256(js.read_bytes()).hexdigest() == (
        "31cc3f0d55134cd15a92016a91e1da55d0d95e748f5bef150b47cf1184347d79"
    )


@pytest.mark.parametrize("tela", _TELAS_COM_EDITOR)
def test_tela_carrega_o_modulo_de_imagem_logo_depois_do_quill(tela):
    linhas = (_APP / "templates" / tela).read_text(encoding="utf-8").splitlines()
    quill = next(i for i, linha in enumerate(linhas) if "/static/vendor/quill/quill.min.js" in linha)
    assert "/static/vendor/quill-resize-module/quill-resize-module.min.js" in linhas[quill + 1]


def test_editor_liga_o_modulo_de_imagem_e_nao_grava_imagem_em_data():
    js = _MODULO.read_text(encoding="utf-8")
    assert "Quill.register('modules/resize', window.QuillResizeModule, true);" in js
    assert "uploader: { handler: () => {} }," in js
    assert "resize: _opcoesImagem(() => quill)," in js


def test_imagem_alinhada_vai_para_o_comeco_do_paragrafo():
    js = _MODULO.read_text(encoding="utf-8")
    assert "if (origem === 'user') _imagensNoComecoDoParagrafo(quill);" in js


def test_imagem_pode_ser_arrastada_dentro_do_texto():
    js = (_APP / "static" / "js" / "modules" / "editor-imagem.js").read_text(encoding="utf-8")
    assert "container.addEventListener('dragstart'" in js
    assert "quill.updateContents(tirar.compose(colocar), 'user');" in js


@pytest.mark.parametrize("lado", ["left", "right"])
def test_imagem_alinhada_tem_margem_na_tela_e_no_pdf(lado):
    seletor = rf'img\[style\*="float: {lado}"\]'
    assert re.search(rf"\.rich-content {seletor}", _css("utilities.css"))
    assert re.search(rf"\.ql-editor {seletor}", _css("utilities.css"))
    assert re.search(rf"\.doc-conteudo {seletor}", _css("pdf.css"))


@pytest.mark.parametrize(("arquivo", "bloco"), [("utilities.css", "rich-content"), ("pdf.css", "doc-conteudo")])
def test_bloco_de_conteudo_contem_a_imagem_alinhada(arquivo, bloco):
    assert re.search(rf"\.{bloco}::after\s*\{{[^}}]*clear: both;", _css(arquivo))


def test_modulo_de_tabela_guardado_no_projeto_com_a_licenca():
    js = _VENDOR_TABELA / "quill-table-better.js"
    css = _VENDOR_TABELA / "quill-table-better.css"
    assert js.exists() and css.exists() and (_VENDOR_TABELA / "LICENSE").exists()
    assert hashlib.sha256(js.read_bytes()).hexdigest() == (
        "fd8a063b6f99236c706a19c12dbd320c8f9b21f1b7e86bb1ecb4dadd3f750f0d"
    )
    assert hashlib.sha256(css.read_bytes()).hexdigest() == (
        "14f134461650554c34fe3548c01f2359cafa2056a8d1cd4c842b54dca6048e41"
    )


@pytest.mark.parametrize("tela", _TELAS_COM_EDITOR)
def test_tela_carrega_o_modulo_de_tabela_depois_do_quill_e_do_modulo_de_imagem(tela):
    linhas = (_APP / "templates" / tela).read_text(encoding="utf-8").splitlines()
    css = next(i for i, linha in enumerate(linhas) if "/static/vendor/quill/quill.snow.min.css" in linha)
    js = next(i for i, linha in enumerate(linhas) if "/static/vendor/quill-resize-module/" in linha)
    assert "/static/vendor/quill-table-better/quill-table-better.css" in linhas[css + 1]
    assert "/static/vendor/quill-table-better/quill-table-better.js" in linhas[js + 1]


def test_editor_liga_o_modulo_de_tabela():
    js = _MODULO.read_text(encoding="utf-8")
    assert "{ formato: 'table-better', titulo: 'Inserir tabela' }," in js
    assert "Quill.register('modules/table-better', window.QuillTableBetter, true);" in js
    assert "'table-better': _TABELA," in js
    assert "keyboard: { bindings: window.QuillTableBetter.keyboardBindings }," in js


def test_conteudo_entra_no_editor_sem_setcontents():
    arquivos = [*(_APP / "static" / "js").rglob("*.js"), *(_APP / "templates").rglob("*.html")]
    assert sorted(p.name for p in arquivos if "setContents(" in p.read_text(encoding="utf-8")) == []


def test_html_sai_sem_as_marcas_do_modulo_de_tabela():
    js = _MODULO.read_text(encoding="utf-8")
    assert "_larguraDasTabelas(quill, copia);" in js
    assert "_limparTabelas(copia);" in js


@pytest.mark.parametrize(("arquivo", "bloco"), [("utilities.css", "rich-content"), ("pdf.css", "doc-conteudo")])
def test_tabela_tem_borda_na_tela_e_no_pdf(arquivo, bloco):
    css = _css(arquivo)
    assert re.search(rf"\.{bloco} table\s*\{{[^}}]*border-collapse: collapse;", css)
    assert re.search(rf"\.{bloco} td\s*\{{[^}}]*border:", css)
