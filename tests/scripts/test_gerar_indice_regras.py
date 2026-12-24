import scripts.gerar_indice_regras as gir


def _escrever(base, rel, conteudo):
    caminho = base / rel
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    return caminho


def test_extracao_via_docstring_de_funcao(tmp_path, monkeypatch):
    conteudo = '''
def check_cr1():
    """CR1: onclick dentro de bloco search-bar -> deve usar data-clear."""
    pass
'''
    caminho = _escrever(tmp_path, "scripts/check_html_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["CR1"] == "onclick dentro de bloco search-bar -> deve usar data-clear"


def test_extracao_via_comentario_de_bloco_sem_docstring(tmp_path, monkeypatch):
    conteudo = """
# -- H6b: status values must use fmt_status filter ----
def check_h6b():
    pass
"""
    caminho = _escrever(tmp_path, "scripts/check_html_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["H6b"] == "status values must use fmt_status filter"


def test_desempate_docstring_e_comentario_nao_duplica(tmp_path, monkeypatch):
    conteudo = '''
# -- CR1: descricao do comentario de bloco, nunca deve vencer ----
def check_cr1():
    """CR1: descricao da docstring, deve vencer."""
    pass
'''
    caminho = _escrever(tmp_path, "scripts/check_html_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["CR1"] == "descricao da docstring, deve vencer"
    assert len(regras) == 1


def test_extracao_via_dict_rules(tmp_path, monkeypatch):
    conteudo = """
def check_r1():
    pass


def main():
    RULES = {
        "R1-hex-css": "R1 -- Hex cru em CSS (nao tokens.css)",
    }
    return 0
"""
    caminho = _escrever(tmp_path, "scripts/check_ui_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["R1"] == "Hex cru em CSS (nao tokens.css)"


def test_extracao_via_print_literal_estilo_python(tmp_path, monkeypatch):
    conteudo = """
def check_a3():
    pass


def main():
    print("\\n[NOK] A3 -- funcao de negocio duplicada fora de app/repositories/ (extrair p/ modulo comum):")
    return 0
"""
    caminho = _escrever(tmp_path, "scripts/check_python_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["A3"] == "funcao de negocio duplicada fora de app/repositories/ (extrair p/ modulo comum)"


def test_extracao_via_print_literal_estilo_js(tmp_path, monkeypatch):
    conteudo = """
def check_j1():
    pass


print(f"  [A] `var` em static/js/*.js (J1) ....... {1:>4} violacao(oes)")
"""
    caminho = _escrever(tmp_path, "scripts/check_js_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["J1"] == "`var` em static/js/*.js"


def test_ocorrencia_em_noqa_nao_e_confundida_com_definicao(tmp_path, monkeypatch):
    conteudo = '''
def check_br2():
    """BR2: padrao nao canonico de LIKE."""
    if True:  # noqa: BR6
        pass
'''
    caminho = _escrever(tmp_path, "scripts/check_backend_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert "BR6" not in regras
    assert regras["BR2"] == "padrao nao canonico de LIKE"


def test_ocorrencia_em_comentario_de_outra_regra_nao_e_confundida(tmp_path, monkeypatch):
    conteudo = '''
# Ver tambem BR9 e H18 para casos relacionados (nao sao definidos aqui).
def check_br1():
    """BR1: LIKE sem normalize()."""
    pass
'''
    caminho = _escrever(tmp_path, "scripts/check_backend_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert "BR9" not in regras
    assert "H18" not in regras
    assert regras["BR1"] == "LIKE sem normalize()"


def test_descricao_nao_extraivel_gera_aviso_de_revisao(tmp_path, monkeypatch):
    conteudo = """
def check_x9():
    pass
"""
    caminho = _escrever(tmp_path, "scripts/check_pdf_conformance.py", conteudo)
    regras = gir.extract_file_rules(caminho)
    assert regras["X9"] == "descricao nao extraivel automaticamente -- revisar"


def test_saida_ordenada_por_dominio_depois_por_codigo(tmp_path, monkeypatch):
    monkeypatch.setattr(gir, "REPO", tmp_path)
    _escrever(
        tmp_path,
        "scripts/check_ui_conformance.py",
        '''
def check_r2():
    """R2: valor cru."""
'''
        + '''
def check_r1():
    """R1: hex cru."""
''',
    )
    _escrever(
        tmp_path,
        "scripts/check_backend_conformance.py",
        '''
def check_br1():
    """BR1: like sem normalize."""
''',
    )
    linhas = gir.gerar_linhas()
    dominios = [linha.split(" | ")[1] for linha in linhas]
    assert dominios == sorted(dominios)
    codigos_ui = [linha.split(" | ")[0] for linha in linhas if " | ui | " in linha]
    assert codigos_ui == ["R1", "R2"]


def test_formato_uma_linha_por_regra(tmp_path, monkeypatch):
    monkeypatch.setattr(gir, "REPO", tmp_path)
    _escrever(
        tmp_path,
        "scripts/check_pdf_conformance.py",
        '''
def check_pdf1():
    """PDF1: hex cru fora do :root."""
''',
    )
    linhas = gir.gerar_linhas()
    assert linhas == ["PDF1 | pdf | hex cru fora do :root | scripts/check_pdf_conformance.py"]


def test_teto_de_linhas_gera_aviso_sem_quebrar(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gir, "REPO", tmp_path)
    corpo = "\n\n".join(
        f'''def check_x{i}():
    """X{i}: regra sintetica numero {i}."""'''
        for i in range(gir.LINE_CAP + 5)
    )
    _escrever(tmp_path, "scripts/check_pdf_conformance.py", corpo)
    codigo = gir.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "AVISO" in saida.err
    assert str(gir.LINE_CAP) in saida.err


def test_script_roda_standalone_e_imprime_indice(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gir, "REPO", tmp_path)
    _escrever(
        tmp_path,
        "scripts/check_pdf_conformance.py",
        '''
def check_pdf1():
    """PDF1: hex cru fora do :root."""
''',
    )
    codigo = gir.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "PDF1 | pdf |" in saida.out


def test_dominio_sem_arquivo_no_disco_e_ignorado(tmp_path, monkeypatch):
    monkeypatch.setattr(gir, "REPO", tmp_path)
    linhas = gir.gerar_linhas()
    assert linhas == []
