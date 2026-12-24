import scripts.check_js_conformance as cjc

FN = """(function () {
    'use strict';

    function _setCookie(name, value) {
        document.cookie =
            name + '=' + value +
            '; path=/; SameSite=Strict; Max-Age=31536000';
    }
}());
"""


def _js(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_js_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path)


def test_funcao_identica_em_2_arquivos_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "ui.js", FN)
    _js(tmp_path, "wapp-drawer.js", FN.replace("'use strict';", "'use strict';\n    const QiON = window.QiON;"))
    viols = cjc.check_j13()
    assert len(viols) == 1
    assert "_setCookie" in viols[0] and "(J13)" in viols[0]


def test_funcao_so_num_arquivo_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "ui.js", FN)
    assert cjc.check_j13() == []


def test_corpo_curto_abaixo_do_limiar_nao_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    curta = "(function () {\n    function f() {\n        return 1;\n    }\n}());\n"
    _js(tmp_path, "a.js", curta)
    _js(tmp_path, "b.js", curta)
    assert cjc.check_j13() == []


def test_arrow_function_identica_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    arrow = (
        "(function () {\n"
        "    const fmt = (v) => {\n"
        "        const s = String(v);\n"
        "        const t = s.trim();\n"
        "        const u = t.toUpperCase();\n"
        "        return u;\n"
        "    };\n"
        "}());\n"
    )
    _js(tmp_path, "a.js", arrow)
    _js(tmp_path, "b.js", arrow)
    viols = cjc.check_j13()
    assert len(viols) == 1
    assert "fmt" in viols[0]


def test_sw_js_fica_de_fora(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "sw.js", FN)
    _js(tmp_path, "outro.js", FN)
    assert cjc.check_j13() == []


def test_noqa_j13_suprime(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    com_noqa = FN.replace("document.cookie =", "document.cookie =  // noqa: J13")
    _js(tmp_path, "a.js", com_noqa)
    _js(tmp_path, "b.js", FN)
    assert cjc.check_j13() == []


def test_callback_arrow_anonimo_identico_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    conteudo = (
        "(function () {\n"
        "    'use strict';\n"
        "    document.getElementById('x').addEventListener('click', () => {\n"
        "        document.getElementById('a').classList.add('d-none');\n"
        "        document.getElementById('b').reset();\n"
        "        abrirModal('c');\n"
        "    });\n"
        "}());\n"
    )
    _js(tmp_path, "pagina1.js", conteudo)
    _js(tmp_path, "pagina2.js", conteudo)
    viols = cjc.check_j13()
    assert len(viols) == 1
    assert "callback anônimo (arrow)" in viols[0]
    assert "(J13)" in viols[0]


def test_callback_function_anonimo_identico_e_violacao(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    conteudo = (
        "(function () {\n"
        "    'use strict';\n"
        "    document.getElementById('form').addEventListener('submit', function (e) {\n"
        "        const a = document.querySelector('.a');\n"
        "        if (!a) {\n"
        "            e.preventDefault();\n"
        "            e.stopImmediatePropagation();\n"
        "            return;\n"
        "        }\n"
        "        const b = document.querySelector('.b');\n"
        "        if (b) b.classList.remove('visible');\n"
        "    }, true);\n"
        "}());\n"
    )
    _js(tmp_path, "pagina1.js", conteudo)
    _js(tmp_path, "pagina2.js", conteudo)
    viols = cjc.check_j13()
    # Só o callback interno deve virar violação -- a IIFE de topo (idêntica nos 2
    # arquivos) NÃO pode virar uma segunda violação redundante sobre o mesmo par.
    assert len(viols) == 1
    assert "callback anônimo (function)" in viols[0]


def test_wrapper_de_topo_nunca_e_candidato_por_si_so(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    _js(tmp_path, "a.js", "(function () {\n    'use strict';\n\n    console.log('a');\n}());\n")
    _js(tmp_path, "b.js", "(function () {\n    'use strict';\n\n    console.log('b');\n}());\n")
    assert cjc.check_j13() == []


def test_wrapper_namespaced_qion_tambem_excluido_so_o_callback_interno_conta(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    conteudo = (
        "QiON.Teste = (function () {\n"
        "    document.getElementById('x').addEventListener('click', () => {\n"
        "        document.getElementById('a').classList.add('d-none');\n"
        "        document.getElementById('b').reset();\n"
        "        abrirModal('c');\n"
        "    });\n"
        "    return {};\n"
        "}());\n"
    )
    _js(tmp_path, "pagina1.js", conteudo)
    _js(tmp_path, "pagina2.js", conteudo.replace("QiON.Teste", "QiON.Outro"))
    viols = cjc.check_j13()
    assert len(viols) == 1
    assert "callback anônimo (arrow)" in viols[0]


def test_noqa_j13_suprime_tambem_callback_anonimo(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    conteudo = (
        "(function () {\n"
        "    'use strict';\n"
        "    document.getElementById('x').addEventListener('click', () => {\n"
        "        // noqa: J13 -- aceito conscientemente\n"
        "        document.getElementById('a').classList.add('d-none');\n"
        "        document.getElementById('b').reset();\n"
        "        abrirModal('c');\n"
        "    });\n"
        "}());\n"
    )
    sem_noqa = (
        "(function () {\n"
        "    'use strict';\n"
        "    document.getElementById('x').addEventListener('click', () => {\n"
        "        document.getElementById('a').classList.add('d-none');\n"
        "        document.getElementById('b').reset();\n"
        "        abrirModal('c');\n"
        "    });\n"
        "}());\n"
    )
    _js(tmp_path, "pagina1.js", conteudo)
    _js(tmp_path, "pagina2.js", sem_noqa)
    assert cjc.check_j13() == []


def test_sw_js_fica_de_fora_tambem_para_callback_anonimo(tmp_path, monkeypatch):
    _usar_js_dir(monkeypatch, tmp_path)
    conteudo = (
        "(function () {\n"
        "    'use strict';\n"
        "    document.getElementById('x').addEventListener('click', () => {\n"
        "        document.getElementById('a').classList.add('d-none');\n"
        "        document.getElementById('b').reset();\n"
        "        abrirModal('c');\n"
        "    });\n"
        "}());\n"
    )
    _js(tmp_path, "sw.js", conteudo)
    _js(tmp_path, "outro.js", conteudo)
    assert cjc.check_j13() == []
