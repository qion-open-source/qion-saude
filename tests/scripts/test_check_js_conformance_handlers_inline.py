import scripts.check_js_conformance as cjc


def _html(tmp_path, name, content):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _usar_tmpl_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cjc, "ROOT", tmp_path)
    monkeypatch.setattr(cjc, "TMPL_DIR", tmp_path)


def test_sem_ocorrencias_retorna_zero_zero(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "pagina.html", "<div>sem ações</div>\n")
    assert cjc.contar_acoes_por_data() == (0, 0)


def test_conta_data_acao_e_data_ao_mudar_separadamente(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(
        tmp_path,
        "pagina.html",
        '<button data-acao="abrirModal">A</button>\n'
        '<button data-acao="fecharModal" data-acao-args=\'["m"]\'>B</button>\n'
        '<select data-ao-mudar="atualizar"></select>\n',
    )
    assert cjc.contar_acoes_por_data() == (2, 1)


def test_conta_atraves_de_varios_arquivos(monkeypatch, tmp_path):
    _usar_tmpl_dir(monkeypatch, tmp_path)
    _html(tmp_path, "a.html", '<button data-acao="x">A</button>\n')
    _html(tmp_path, "sub/b.html", '<button data-acao="y">B</button>\n')
    data_acao, _ = cjc.contar_acoes_por_data()
    assert data_acao == 2
