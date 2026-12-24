import sys

OBRIGATORIOS = [
    "LICENSE",
    "NOTICE",
    "REUSE.toml",
    "THIRD_PARTY_NOTICES.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SECURITY.md",
]

REUSE_MINIMO = """version = 1

[[annotations]]
path = "**"
precedence = "override"
SPDX-FileCopyrightText = "2026 Fulano"
SPDX-License-Identifier = "AGPL-3.0-or-later"
"""


def _carregar(monkeypatch, tmp_path):
    import scripts.check_licenca_conformance as clc

    clc.violations.clear()
    monkeypatch.setattr(clc, "ROOT", tmp_path)
    monkeypatch.setattr(clc, "_arquivos_rastreados", lambda: [])
    return clc


def _arquivo(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _estrutura_completa(tmp_path, reuse=REUSE_MINIMO):
    for nome in OBRIGATORIOS:
        _arquivo(tmp_path, nome, "x\n")
    _arquivo(tmp_path, "LICENSE", "\n  GNU AFFERO GENERAL PUBLIC LICENSE  \nVersion 3\n")
    _arquivo(tmp_path, "REUSE.toml", reuse)
    _arquivo(tmp_path, "LICENSES/AGPL-3.0-or-later.txt", "texto\n")


def test_lc1_arquivo_obrigatorio_ausente_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _estrutura_completa(tmp_path)
    (tmp_path / "NOTICE").unlink()

    clc.check_lc1()

    assert [v[0] for v in clc.violations["LC1"]] == ["NOTICE"]


def test_lc1_licenca_citada_sem_texto_em_licenses_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    reuse = REUSE_MINIMO + (
        '\n[[annotations]]\npath = "docs/**"\nprecedence = "override"\nSPDX-FileCopyrightText = "x"\n'
        'SPDX-License-Identifier = "(MIT OR BSD-3-Clause) AND Apache-2.0 WITH LLVM-exception"\n'
    )
    _estrutura_completa(tmp_path, reuse)

    clc.check_lc1()

    achados = " ".join(v[2] for v in clc.violations["LC1"])
    for ident in ("MIT", "BSD-3-Clause", "Apache-2.0", "LLVM-exception"):
        assert ident in achados
    assert "AGPL-3.0-or-later" not in achados


def test_lc1_license_sem_texto_da_agpl_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _estrutura_completa(tmp_path)
    _arquivo(tmp_path, "LICENSE", "MIT License\n")

    clc.check_lc1()

    assert [v[0] for v in clc.violations["LC1"]] == ["LICENSE"]


def test_lc1_estrutura_completa_nao_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _estrutura_completa(tmp_path)

    clc.check_lc1()

    assert clc.violations["LC1"] == []


def test_lc2_arquivo_rastreado_sem_anotacao_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "REUSE.toml", REUSE_MINIMO.replace('"**"', '"docs/*.md"'))
    monkeypatch.setattr(clc, "_arquivos_rastreados", lambda: ["docs/a.md", "app/main.py"])

    clc.check_lc2()

    assert [v[0] for v in clc.violations["LC2"]] == ["app/main.py"]


def test_lc2_asterisco_simples_nao_cruza_barra(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "REUSE.toml", REUSE_MINIMO.replace('"**"', '["docs/*.md", "x/**/*.py"]'))
    monkeypatch.setattr(clc, "_arquivos_rastreados", lambda: ["docs/sub/a.md", "x/a/b/c.py", "docs/b.md"])

    clc.check_lc2()

    assert [v[0] for v in clc.violations["LC2"]] == ["docs/sub/a.md"]


def test_lc2_arquivos_de_licenca_sao_isentos(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "REUSE.toml", REUSE_MINIMO.replace('"**"', '"nada/*.xyz"'))
    monkeypatch.setattr(
        clc,
        "_arquivos_rastreados",
        lambda: ["LICENSE", "LICENSES/MIT.txt", "app/static/vendor/x/LICENSE.txt", "COPYING"],
    )

    clc.check_lc2()

    assert clc.violations["LC2"] == []


# Item 18.15: a anotação geral "**" não vale para biblioteca de terceiros; cada uma precisa da sua.
def test_lc2_terceiros_em_vendor_exigem_anotacao_propria(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    reuse = REUSE_MINIMO + (
        '\n[[annotations]]\npath = "app/static/vendor/a/**"\nprecedence = "override"\n'
        'SPDX-FileCopyrightText = "x"\nSPDX-License-Identifier = "MIT"\n'
    )
    _arquivo(tmp_path, "REUSE.toml", reuse)
    monkeypatch.setattr(
        clc,
        "_arquivos_rastreados",
        lambda: ["app/main.py", "app/static/vendor/a/a.js", "app/static/vendor/b/b.js", "app/static/vendor/b/LICENSE"],
    )

    clc.check_lc2()

    assert [v[0] for v in clc.violations["LC2"]] == ["app/static/vendor/b/b.js"]


def test_lc3_script_ou_link_externo_em_template_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/templates/a.html", '<SCRIPT src="https://cdn.x/a.js"></SCRIPT>\n')
    _arquivo(tmp_path, "app/templates/sub/b.html", '<link rel="stylesheet"\n  href="//cdn.x/b.css">\n')
    _arquivo(tmp_path, "app/static/c.html", "<script src='http://cdn.x/c.js'></script>\n")
    _arquivo(tmp_path, "app/templates/ok.html", '<script src="/static/vendor/x.js?v={{ _sv }}"></script>\n')

    clc.check_lc3()

    assert sorted(v[0] for v in clc.violations["LC3"]) == [
        "app/static/c.html",
        "app/templates/a.html",
        "app/templates/sub/b.html",
    ]


def test_lc3_link_de_ancora_externo_nao_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/templates/a.html", '<a href="https://exemplo.org/doc">doc</a>\n')

    clc.check_lc3()

    assert clc.violations["LC3"] == []


def test_lc3_url_externa_no_sw_js_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/static/js/sw.js", "const A = [\n    'https://cdn.x/a.css',\n];\nconst B = '/static/x';\n")

    clc.check_lc3()

    assert clc.violations["LC3"] == [("app/static/js/sw.js", 2, "'https://cdn.x/a.css',")]


def test_lc3_url_externa_em_css_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "app/static/css/a.css",
        "@import url('https://fonts.x/a.css');\n"
        '@import "//fonts.x/b.css";\n'
        ".a { background: url(http://x/y.png); }\n"
        ".b { background: url(/static/local.png); }\n"
        ".c { background: url(data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg'/>); }\n",
    )

    clc.check_lc3()

    assert [v[1] for v in clc.violations["LC3"]] == [1, 2, 3]


def test_main_devolve_1_com_violacao_e_0_sem(monkeypatch, tmp_path, capsys):
    clc = _carregar(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_licenca_conformance.py"])
    _estrutura_completa(tmp_path)

    assert clc.main() == 0

    clc.violations.clear()
    (tmp_path / "SECURITY.md").unlink()

    assert clc.main() == 1
    assert "LC1" in capsys.readouterr().out


def test_lc4_nome_fixo_em_template_e_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/templates/a.html", "<title>Entrar — QiON</title>\n<p>{{ nome_sistema() }}</p>\n")

    clc.check_lc4()

    assert clc.violations["LC4"] == [("app/templates/a.html", 1, "<title>Entrar — QiON</title>")]


def test_lc4_namespace_js_e_comentario_jinja_nao_contam(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "app/templates/b.html",
        "{# Macros do QiON #}\n<script>QiON.UI.showToast('x');</script>\n<p>Fim do QiON.</p>\n",
    )

    clc.check_lc4()

    assert [(p, n) for p, n, _ in clc.violations["LC4"]] == [("app/templates/b.html", 3)]


def test_lc4_arquivo_do_kit_e_sw_js_sao_violacao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/templates/c.html", '<img src="/static/img/marca/qion-icone-ciano.png" alt="">\n')
    _arquivo(tmp_path, "app/static/js/sw.js", "'<h1>QiON offline</h1>'\n")

    clc.check_lc4()

    assert [(p, n) for p, n, _ in clc.violations["LC4"]] == [
        ("app/static/js/sw.js", 1),
        ("app/templates/c.html", 1),
    ]


def test_lc5_texto_com_nome_fixo_e_violacao_docstring_e_comentario_nao(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(
        tmp_path,
        "app/x.py",
        '"""Módulo do QiON."""\n'
        "# comentário QiON\n"
        'MSG = "Bem-vindo ao QiON"\n'
        "\n"
        "\n"
        "def f():\n"
        '    """Docstring QiON."""\n'
        '    return f"Suporte QiON {1}"\n',
    )

    clc.check_lc5()

    assert sorted(n for _, n, _ in clc.violations["LC5"]) == [3, 8]


def test_lc5_marca_py_e_a_fonte_do_nome(monkeypatch, tmp_path):
    clc = _carregar(monkeypatch, tmp_path)
    _arquivo(tmp_path, "app/marca.py", 'NOME_PADRAO = "QiON"\n')

    clc.check_lc5()

    assert clc.violations["LC5"] == []
