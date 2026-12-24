import pytest

_VETORES = [
    "<scr<script></script>ipt>alert(1)</scr<script></script>ipt>",
    "<script>alert(1)</script >",
    "<a href=javascript:alert(1)>x</a>",
    '<iframe src="https://evil.example/"></iframe>',
    '<a href="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==">x</a>',
    '<img src="x"onerror=alert(1)>',
    "<img/onerror=alert(1) src=x>",
]

_PROIBIDOS = ("<script", "onerror", "onclick", "javascript:", "data:", "<iframe")


@pytest.mark.parametrize("vetor", _VETORES)
def test_vetores_de_xss_sao_neutralizados(vetor):
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico(vetor).lower()
    for proibido in _PROIBIDOS:
        assert proibido not in resultado


@pytest.mark.parametrize(
    "vetor",
    ['<svg onload="alert(1)"><circle r="1"/></svg>', "<style>p{color:red}</style><p>a</p>"],
)
def test_svg_e_style_sao_removidos(vetor):
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico(vetor).lower()
    assert "<svg" not in resultado
    assert "onload" not in resultado
    assert "<style" not in resultado


def test_tags_de_tabela_e_colspan_sao_preservados():
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico('<table><tr><td colspan="2">A</td><td>B</td></tr></table>')
    for esperado in ("<table>", "<tr>", '<td colspan="2">', "<td>B</td>"):
        assert esperado in resultado


@pytest.mark.parametrize(
    "html",
    [
        '<p class="ql-align-center">c</p>',
        "<p><br></p>",
        '<img src="/api/editor/imagens/p/a.png" width="10">',
    ],
)
def test_html_do_editor_permanece_inalterado(html):
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico(html) == html


def test_limpeza_e_idempotente():
    from app.services import html_seguro

    html = (
        '<p><a href="https://exemplo.com/x" target="_blank">link</a></p>'
        '<table><tr><th colspan="2">T</th></tr><tr><td>1</td><td>2</td></tr></table>'
        '<img src="/api/editor/imagens/p/a.png" width="10">'
    )
    uma_vez = html_seguro.limpar_html_rico(html)
    assert html_seguro.limpar_html_rico(uma_vez) == uma_vez


@pytest.mark.parametrize("valor", ["", None])
def test_valor_vazio_retorna_string_vazia(valor):
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico(valor) == ""


@pytest.mark.parametrize(
    "src",
    [
        "/profissional/assinatura/a1.png",
        "/identity/configuracoes/perfil/logomarca/b2.png",
        "/pessoas-juridicas/3/logomarca/c3.png",
    ],
)
def test_imagens_de_perfil_dos_modelos_mantem_src_e_estilo(src):
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico(f'<img src="{src}" alt="Assinatura" style="max-height:60px;">')
    assert f'src="{src}"' in resultado
    assert 'style="max-height:60px"' in resultado


@pytest.mark.parametrize(
    "src",
    ["/pessoas-juridicas/3/outra/c3.png", "/profissional/assinatura/a/b.png", "https://legado.example/a.png"],
)
def test_src_fora_dos_padroes_continua_removido(src):
    from app.services import html_seguro

    assert "src=" not in html_seguro.limpar_html_rico(f'<img src="{src}">')


def test_remover_imagens_sem_origem_tira_so_as_imagens_sem_src():
    from app.services import html_seguro

    limpo = html_seguro.limpar_html_rico(
        '<p>A</p><img src="https://legado.example/a.png" alt="x"><img src="data:image/png;base64,AA">'
        '<img src="/static/b.png">'
    )
    resultado, removidas = html_seguro.remover_imagens_sem_origem(limpo)
    assert removidas == 2
    assert resultado == '<p>A</p><img src="/static/b.png">'


@pytest.mark.parametrize(
    "html",
    [
        '<p><span class="ql-font-times ql-size-large">a</span></p>',
        '<p class="ql-align-left">a</p><p class="ql-indent-2">b</p><h2 class="ql-align-center">c</h2>',
        '<ul><li>a<ul><li>b</li></ul></li></ul><ol><li class="ql-align-right">c<ol><li>d</li></ol></li></ol>',
        "<p><s>a</s> <sup>b</sup> <sub>c</sub></p>",
        '<table><colgroup><col width="100"></colgroup><tbody><tr><td><p>a</p></td></tr></tbody></table>',
    ],
)
def test_html_do_editor_quill_2_permanece_inalterado(html):
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico(html) == html


def test_lista_do_quill_2_perde_o_tipo_na_limpeza():
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico('<ol><li data-list="bullet">a</li></ol>') == "<ol><li>a</li></ol>"


# Item 24.35: o style passa por uma lista de propriedades; o nh3 reescreve sem espaços e sem o ";" final.
@pytest.mark.parametrize(
    ("html", "esperado"),
    [
        (
            '<p><span style="color: rgb(230, 0, 0);">d</span></p>',
            '<p><span style="color:rgb(230, 0, 0)">d</span></p>',
        ),
        (
            '<p><img src="/api/editor/imagens/a.png" style="width: 31%; float: right;">a</p>',
            '<p><img src="/api/editor/imagens/a.png" style="width:31%;float:right">a</p>',
        ),
        (
            '<p><img src="/api/editor/imagens/a.png" style="width: 50%; display: block; margin: auto;"></p>',
            '<p><img src="/api/editor/imagens/a.png" style="width:50%;display:block;margin:auto"></p>',
        ),
        (
            '<p><img src="/api/editor/imagens/a.png" style="width: 25%; float: left;">b</p>',
            '<p><img src="/api/editor/imagens/a.png" style="width:25%;float:left">b</p>',
        ),
        (
            '<table style="width: 100%;"><tbody><tr><td style="width: 30%;"><p>a</p></td></tr></tbody></table>',
            '<table style="width:100%"><tbody><tr><td style="width:30%"><p>a</p></td></tr></tbody></table>',
        ),
        (
            '<table><tbody><tr><td rowspan="2" style="height: 24px;"><ul><li>a</li></ul></td></tr></tbody></table>',
            '<table><tbody><tr><td rowspan="2" style="height:24px"><ul><li>a</li></ul></td></tr></tbody></table>',
        ),
        (
            '<table><thead><tr><th colspan="2" style="width: 40%;"><p>T</p></th></tr></thead></table>',
            '<table><thead><tr><th colspan="2" style="width:40%"><p>T</p></th></tr></thead></table>',
        ),
        (
            '<table><tbody><tr><td style="background-color: #fff; border-color: #000; border-width: 1px;">a</td>'
            "</tr></tbody></table>",
            '<table><tbody><tr><td style="background-color:#fff;border-color:#000;border-width:1px">a</td>'
            "</tr></tbody></table>",
        ),
    ],
)
def test_style_do_editor_mantem_as_propriedades(html, esperado):
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico(html) == esperado


def test_style_do_legado_mantem_fonte_tamanho_e_alinhamento():
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico(
        '<p style="font-family: Arial; font-size: 12pt; text-align: justify; line-height: 1.5; '
        'mso-list: l0 level1 lfo1; tab-stops: 36pt">a</p>'
    )
    assert resultado == '<p style="font-family:Arial;font-size:12pt;text-align:justify;line-height:1.5">a</p>'


@pytest.mark.parametrize(
    "declaracao",
    [
        "background: url(https://legado.example/a.png)",
        "background-image: url(https://legado.example/a.png)",
        "background: \\75rl(https://legado.example/a.png)",
        "background-image: image-set('https://legado.example/a.png' 1x)",
        "list-style: url(https://legado.example/a.png)",
        "list-style-image: url(https://legado.example/a.png)",
        "cursor: url(https://legado.example/a.png), auto",
        "border-image: url(https://legado.example/a.png) 30",
        "position: fixed",
    ],
)
def test_style_perde_a_propriedade_que_busca_arquivo_ou_sai_do_lugar(declaracao):
    from app.services import html_seguro

    resultado = html_seguro.limpar_html_rico(f'<p style="{declaracao}; color: red">a</p>')
    assert resultado == '<p style="color:red">a</p>'


def test_limpar_de_novo_nao_muda_o_style():
    from app.services import html_seguro

    uma_vez = html_seguro.limpar_html_rico('<p style="font-size: 10pt; background: url(x); color: #333;">a</p>')
    assert html_seguro.limpar_html_rico(uma_vez) == uma_vez


# Item 25.4: o navegador e o PDF desfazem "..", "%2e" e "\"; o endereço sairia da pasta ou chamaria outra rota.
@pytest.mark.parametrize(
    "src",
    [
        "/static/../../../etc/hostname",
        "/static/../identity/logout",
        "/api/editor/imagens/../../identity/logout",
        "/static/%2e%2e/identity/logout",
        "/static/..\\identity\\logout",
        "/profissional/assinatura/..",
    ],
    ids=["static-volta", "static-sair", "editor-volta", "codificado", "barra-invertida", "perfil-volta"],
)
def test_src_que_volta_de_pasta_e_removido(src):
    from app.services import html_seguro

    assert "src=" not in html_seguro.limpar_html_rico(f'<img src="{src}">')


# Item 25.4: classe do sistema no HTML rico cobre a tela (notification) ou some com o texto que vai ao PDF (d-none).
@pytest.mark.parametrize(
    ("html", "esperado"),
    [
        ('<div class="notification" style="width:3000px">x</div>', '<div style="width:3000px">x</div>'),
        ('<p class="ql-align-center d-none">a</p>', '<p class="ql-align-center">a</p>'),
        ('<span class="sr-only">b</span>', "<span>b</span>"),
    ],
    ids=["notification", "d-none", "sr-only"],
)
def test_classe_fora_do_editor_sai(html, esperado):
    from app.services import html_seguro

    assert html_seguro.limpar_html_rico(html) == esperado


def test_classes_que_o_editor_grava_ficam():
    from app.services import html_seguro

    html = (
        '<p class="ql-direction-rtl ql-indent-8">a</p>'
        '<div class="ql-code-block-container"><div class="ql-code-block">b</div></div>'
        '<pre class="ql-syntax">c</pre>'
    )
    assert html_seguro.limpar_html_rico(html) == html
