import scripts.check_js_conformance as cjc


def _js(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _dirs(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", tmp_path)
    tmpl = tmp_path / "_tmpl_vazio"
    tmpl.mkdir()
    monkeypatch.setattr(cjc, "TMPL_DIR", tmpl)


_LISTENER = (
    "(function () {\n"
    "    document.addEventListener('htmx:afterSwap', function () {\n"
    "        initAlgo(document.body);\n"
    "    });\n"
    "}());\n"
)


def test_guarda_por_atributo_data_nao_gera_aviso(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _js(tmp_path, "htmx.js", _LISTENER)
    _js(
        tmp_path,
        "modulo.js",
        "(function () {\n"
        "    function initAlgo(root) {\n"
        "        root.querySelectorAll('.x:not([data-x-init])').forEach((el) => {\n"
        "            el.dataset.xInit = '1';\n"
        "            el.addEventListener('click', () => {});\n"
        "        });\n"
        "    }\n"
        "}());\n",
    )
    assert cjc.check_j6() == []


def test_sem_guarda_gera_aviso(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _js(tmp_path, "htmx.js", _LISTENER)
    _js(
        tmp_path,
        "modulo.js",
        "(function () {\n"
        "    function initAlgo(root) {\n"
        "        root.querySelectorAll('.x').forEach((el) => {\n"
        "            el.addEventListener('click', () => {});\n"
        "        });\n"
        "    }\n"
        "}());\n",
    )
    warns = cjc.check_j6()
    assert len(warns) == 1
    assert "initAlgo" in warns[0]
    assert "(J6)" in warns[0]


def test_aviso_nao_entra_em_all_violations_nem_muda_exit(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _js(tmp_path, "htmx.js", _LISTENER)
    _js(
        tmp_path,
        "modulo.js",
        "(function () {\n"
        "    function initAlgo(root) {\n"
        "        root.addEventListener('click', () => {});\n"
        "    }\n"
        "}());\n",
    )
    # J6 produz aviso, mas as checagens bloqueantes seguem limpas
    assert len(cjc.check_j6()) == 1
    assert cjc.check_j3() == []
    assert cjc.check_j4() == []


def test_funcao_sem_addeventlistener_nao_gera_aviso(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _js(tmp_path, "htmx.js", _LISTENER)
    _js(
        tmp_path,
        "modulo.js",
        "(function () {\n"
        "    function initAlgo(root) {\n"
        "        root.querySelectorAll('.x').forEach((el) => el.classList.add('on'));\n"
        "    }\n"
        "}());\n",
    )
    assert cjc.check_j6() == []


def test_noqa_j6_suprime_aviso(tmp_path, monkeypatch):
    _dirs(monkeypatch, tmp_path)
    _js(tmp_path, "htmx.js", _LISTENER)
    _js(
        tmp_path,
        "modulo.js",
        "(function () {\n"
        "    function initAlgo(root) {\n"
        "        // noqa: J6 -- listener idempotente por outro caminho\n"
        "        root.addEventListener('click', () => {});\n"
        "    }\n"
        "}());\n",
    )
    assert cjc.check_j6() == []
