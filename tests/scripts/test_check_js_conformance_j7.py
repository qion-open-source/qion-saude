import scripts.check_js_conformance as cjc

_SW_TEMPLATE = """const SHELL_V = 'v1';
const SHELL_ASSETS = [
    '/offline',
    '/static/css/app.css',
    '/static/js/qion.js',
];
const CDN_ASSETS = ['https://unpkg.com/htmx.org@1.9.12'];
"""


def _prep(monkeypatch, tmp_path, sw_content, assets_presentes):
    js_dir = tmp_path / "app" / "static" / "js"
    js_dir.mkdir(parents=True)
    (js_dir / "sw.js").write_text(sw_content, encoding="utf-8")
    for rel in assets_presentes:
        p = tmp_path / "app" / rel.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", js_dir)


def test_todos_os_paths_existem_nao_e_violacao(tmp_path, monkeypatch):
    _prep(monkeypatch, tmp_path, _SW_TEMPLATE, ["/static/css/app.css", "/static/js/qion.js"])
    assert cjc.check_j7() == []


def test_path_inexistente_e_violacao(tmp_path, monkeypatch):
    _prep(monkeypatch, tmp_path, _SW_TEMPLATE, ["/static/css/app.css"])
    viols = cjc.check_j7()
    assert len(viols) == 1
    assert "/static/js/qion.js" in viols[0]
    assert "(J7" in viols[0]


def test_entrada_offline_nao_static_e_ignorada(tmp_path, monkeypatch):
    # /offline não é arquivo; mesmo sem nada em disco além do exigido, não vira violação
    _prep(monkeypatch, tmp_path, _SW_TEMPLATE, ["/static/css/app.css", "/static/js/qion.js"])
    viols = cjc.check_j7()
    assert all("/offline" not in v for v in viols)


def test_noqa_j7_suprime_violacao(tmp_path, monkeypatch):
    sw = _SW_TEMPLATE.replace(
        "    '/static/js/qion.js',\n",
        "    '/static/js/qion.js', // noqa: J7 -- gerado no deploy\n",
    )
    _prep(monkeypatch, tmp_path, sw, ["/static/css/app.css"])
    assert cjc.check_j7() == []


def test_sem_sw_js_nao_quebra(tmp_path, monkeypatch):
    js_dir = tmp_path / "app" / "static" / "js"
    js_dir.mkdir(parents=True)
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "JS_DIR", js_dir)
    assert cjc.check_j7() == []
