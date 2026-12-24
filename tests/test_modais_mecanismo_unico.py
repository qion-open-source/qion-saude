import re
from pathlib import Path

# Item 24.134: modal abre e fecha só por data-modal-open/data-modal-close (handler de ui.js).
# O texto do template é lido inteiro, para pegar atributo quebrado em várias linhas.
_TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "templates"
_ACOES = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "modules" / "acoes.js"
_MODAL_POR_DATA_ACAO = re.compile(r"""data-(?:acao|ao-mudar)\s*=\s*["']\s*(?:abrirModal|fecharModal)\s*["']""")
_FUNDO = re.compile(r"data-fechar-modal-fundo")
# Item 24.137: listener de clique que só chama abrirModal é um terceiro jeito de abrir modal, que a
# guarda dos templates não enxerga; o botão usa data-modal-open.
_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"
_LISTENER_SO_ABRE_MODAL = re.compile(
    r"""addEventListener\(\s*["']click["']\s*,\s*(?:"""
    r"""(?:function\s*\(\s*\w*\s*\)|\(\s*\w*\s*\)\s*=>)\s*\{\s*"""
    r"""(?:QiON\.UI\.|window\.)?abrirModal\(\s*["'][\w-]+["']\s*\)\s*;?\s*\}"""
    r"""|\(\s*\w*\s*\)\s*=>\s*(?:QiON\.UI\.|window\.)?abrirModal\(\s*["'][\w-]+["']\s*\)"""
    r""")\s*\)"""
)


def _ocorrencias(padrao):
    achados = []
    for arquivo in sorted(_TEMPLATES.rglob("*.html")):
        texto = arquivo.read_text(encoding="utf-8")
        for m in padrao.finditer(texto):
            achados.append(f"{arquivo.as_posix()}:{texto.count(chr(10), 0, m.start()) + 1}")
    return achados


def test_templates_nao_abrem_nem_fecham_modal_por_data_acao():
    assert _ocorrencias(_MODAL_POR_DATA_ACAO) == []


def test_templates_nao_usam_data_fechar_modal_fundo():
    assert _ocorrencias(_FUNDO) == []


def test_acoes_js_nao_trata_fundo_de_modal():
    assert "data-fechar-modal-fundo" not in _ACOES.read_text(encoding="utf-8")


def test_js_nao_liga_listener_que_so_abre_modal():
    achados = []
    for arquivo in sorted(_JS.rglob("*.js")):
        texto = arquivo.read_text(encoding="utf-8")
        for m in _LISTENER_SO_ABRE_MODAL.finditer(texto):
            linha = texto.count(chr(10), 0, m.start()) + 1
            achados.append(f"{arquivo.relative_to(_JS.parents[2]).as_posix()}:{linha}")
    assert achados == []
