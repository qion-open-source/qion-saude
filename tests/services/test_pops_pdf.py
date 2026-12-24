import io
import re
from datetime import datetime

import pypdf
import pytest

from app.repositories import pops as repo
from app.services import editor_imagens as svc_editor
from app.services import pops_pdf as svc_pdf
from tests.conftest import criar_usuario_com_papel


def _criar_modelo(db_conn_com_dados, **overrides):
    dados = {
        "categoria_id": 1,
        "codigo_pop": "POP-BIO-001",
        "titulo": "Higienização de mãos",
        "orgao_regulador": "ANVISA",
        "conteudo": (
            "<p>Código: {{codigo_pop}} - {{titulo_pop}} - {{versao_pop}}</p>"
            "<p>Categoria: {{categoria_pop}} - Órgão: {{orgao_regulador}}</p>"
            "<p>Responsável: {{cabecalho_nome}}</p>"
            "<p>Tag desconhecida: {{tag_inexistente}}</p>"
        ),
        "versao": "1.0",
        "fonte_cabecalho": "auto",
    }
    dados.update(overrides)
    modelo_id = repo.criar_modelo(dados, db_conn_com_dados)
    db_conn_com_dados.commit()
    return dict(repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados))


def test_gerar_pdf_individual_interpola_variaveis_e_mantem_tag_desconhecida(db_conn_com_dados, monkeypatch):
    capturado = {}

    def _fake_gerar_bytes_pdf(html):
        capturado["html"] = html
        return b"FAKEPDF"

    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", _fake_gerar_bytes_pdf)

    modelo = _criar_modelo(db_conn_com_dados)
    resultado = svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados)

    assert resultado == b"FAKEPDF"
    html = capturado["html"]
    assert "Código: POP-BIO-001" in html
    assert "Higienização de mãos" in html
    assert "Categoria: Biossegurança" in html
    assert "Órgão: ANVISA" in html
    assert "{{tag_inexistente}}" in html  # tag desconhecida permanece literal


def test_gerar_pdf_individual_usa_conteudo_ajustado_quando_informado(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    modelo = _criar_modelo(db_conn_com_dados)
    conteudo_ajustado = "<p>Conteúdo ajustado na pré-impressão {{codigo_pop}}</p>"
    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados, conteudo_ajustado=conteudo_ajustado)

    assert "Conteúdo ajustado na pré-impressão POP-BIO-001" in capturado["html"]
    assert "Tag desconhecida" not in capturado["html"]  # conteúdo original do modelo não foi usado


def test_gerar_pdf_caderno_agrupa_por_categoria_e_insere_quebra_de_pagina(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    categoria2_id = repo.criar_categoria("Limpeza", None, db_conn_com_dados)
    db_conn_com_dados.commit()
    modelo_a = _criar_modelo(db_conn_com_dados, codigo_pop="POP-BIO-001", titulo="Título A")
    modelo_b = _criar_modelo(db_conn_com_dados, categoria_id=categoria2_id, codigo_pop="POP-LIM-001", titulo="Título B")

    svc_pdf.gerar_pdf_caderno([modelo_a, modelo_b], usuario_id=1, conn=db_conn_com_dados)

    html = capturado["html"]
    assert "Caderno de POPs" in html
    assert "POP-BIO-001" in html
    assert "POP-LIM-001" in html
    assert "Título A" in html
    assert "Título B" in html
    assert "pop-secao" in html


def test_gerar_pdf_caderno_sumario_tem_link_ancorado_para_cada_secao(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    categoria2_id = repo.criar_categoria("Limpeza", None, db_conn_com_dados)
    db_conn_com_dados.commit()
    modelo_a = _criar_modelo(db_conn_com_dados, codigo_pop="POP-BIO-001", titulo="Título A")
    modelo_b = _criar_modelo(db_conn_com_dados, categoria_id=categoria2_id, codigo_pop="POP-LIM-001", titulo="Título B")

    svc_pdf.gerar_pdf_caderno([modelo_a, modelo_b], usuario_id=1, conn=db_conn_com_dados)

    html = capturado["html"]
    assert 'id="pop-secao-POP-BIO-001"' in html
    assert 'id="pop-secao-POP-LIM-001"' in html
    assert 'href="#pop-secao-POP-BIO-001"' in html
    assert 'href="#pop-secao-POP-LIM-001"' in html


def test_gerar_pdf_caderno_sumario_exibe_numero_de_pagina_real_de_cada_secao(db_conn_com_dados):
    categoria2_id = repo.criar_categoria("Limpeza", None, db_conn_com_dados)
    db_conn_com_dados.commit()
    modelo_a = _criar_modelo(db_conn_com_dados, codigo_pop="POP-BIO-001", titulo="Título A")
    modelo_b = _criar_modelo(db_conn_com_dados, categoria_id=categoria2_id, codigo_pop="POP-LIM-001", titulo="Título B")

    pdf_bytes = svc_pdf.gerar_pdf_caderno([modelo_a, modelo_b], usuario_id=1, conn=db_conn_com_dados)

    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 3  # página 1 = sumário, página 2 = seção A, página 3 = seção B

    assert "Título A" in reader.pages[1].extract_text()
    assert "Título B" in reader.pages[2].extract_text()

    texto_sumario = reader.pages[0].extract_text()
    match_a = re.search(r"POP-BIO-001.*?\(v1\.0\)\s*(\d+)", texto_sumario)
    match_b = re.search(r"POP-LIM-001.*?\(v1\.0\)\s*(\d+)", texto_sumario)
    assert match_a is not None and match_a.group(1) == "2"
    assert match_b is not None and match_b.group(1) == "3"


def test_gerar_pdf_caderno_rodape_nao_vaza_para_ultima_pagina_da_secao_anterior(db_conn_com_dados):
    conteudo_longo = "".join(
        f"<p>Parágrafo número {i} com bastante texto para ocupar espaço na página impressa e "
        "forçar quebra de página do WeasyPrint durante a renderização do PDF de teste.</p>"
        for i in range(90)
    )
    modelo_a = _criar_modelo(
        db_conn_com_dados, codigo_pop="POP-LONGO-001", titulo="Título Longo A", conteudo=conteudo_longo
    )
    modelo_b = _criar_modelo(
        db_conn_com_dados, codigo_pop="POP-CURTO-002", titulo="Título Curto B", conteudo="<p>Curto</p>"
    )

    pdf_bytes = svc_pdf.gerar_pdf_caderno([modelo_a, modelo_b], usuario_id=1, conn=db_conn_com_dados)

    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    textos = [page.extract_text() for page in reader.pages]

    # começa em 1: a página 0 é o sumário, que também cita "Título Curto B" (item do índice)
    pagina_titulo_b = next(i for i in range(1, len(textos)) if "TÍTULO CURTO B" in textos[i].upper())
    pagina_anterior = pagina_titulo_b - 1

    assert "POP-LONGO-001 - v1.0" in textos[pagina_anterior]
    assert "POP-CURTO-002 - v1.0" not in textos[pagina_anterior]


# ── Cabeçalho/rodapé sempre do administrador quando impresso por colaborador ──


def test_gerar_pdf_individual_colaborador_usa_dados_do_administrador(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-pdf@teste.com")
    modelo = _criar_modelo(db_conn_com_dados)

    svc_pdf.gerar_pdf_individual(modelo, usuario_id=colaborador_id, conn=db_conn_com_dados, papel="colaborador")

    html = capturado["html"]
    assert "Profissional Teste" in html
    assert "Usuario colaborador" not in html


def test_gerar_pdf_individual_administrador_usa_os_proprios_dados(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    modelo = _criar_modelo(db_conn_com_dados)
    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados, papel="administrador")

    assert "Profissional Teste" in capturado["html"]


def test_gerar_pdf_caderno_colaborador_usa_dados_do_administrador(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    colaborador_id = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colab-caderno@teste.com")
    modelo = _criar_modelo(db_conn_com_dados)

    svc_pdf.gerar_pdf_caderno([modelo], usuario_id=colaborador_id, conn=db_conn_com_dados, papel="colaborador")

    html = capturado["html"]
    assert "Profissional Teste" in html
    assert "Usuario colaborador" not in html


def test_gerar_pdf_nao_persiste_nada_em_disco_ou_documentos_arquivos(db_conn_com_dados, monkeypatch):
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: b"FAKEPDF")

    total_antes = db_conn_com_dados.execute("SELECT COUNT(*) FROM documentos_arquivos").fetchone()[0]
    modelo = _criar_modelo(db_conn_com_dados)
    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados)
    total_depois = db_conn_com_dados.execute("SELECT COUNT(*) FROM documentos_arquivos").fetchone()[0]

    assert total_antes == total_depois == 0


# ── Imagens do editor no PDF ────────────────────────────────────────────────────


@pytest.fixture
def _pasta_quion_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(svc_editor, "pasta_quion", lambda: tmp_path)
    return tmp_path


def test_gerar_pdf_individual_resolve_imagem_do_editor_para_file_uri(
    db_conn_com_dados, monkeypatch, _pasta_quion_isolada
):
    nome = "d" * 32 + ".webp"
    pasta = _pasta_quion_isolada / "uploads_editor" / "pop_modelos"
    pasta.mkdir(parents=True)
    (pasta / nome).write_bytes(b"fake-webp")

    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    modelo = _criar_modelo(
        db_conn_com_dados,
        conteudo=f'<p>Antes</p><img src="/api/editor/imagens/pop_modelos/{nome}"><p>Depois</p>',
    )
    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados)

    caminho_esperado = (pasta / nome).as_uri()
    assert caminho_esperado in capturado["html"]


def test_gerar_pdf_individual_remove_imagem_ausente_sem_quebrar(db_conn_com_dados, monkeypatch, _pasta_quion_isolada):
    nome = "e" * 32 + ".webp"
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")

    modelo = _criar_modelo(
        db_conn_com_dados,
        conteudo=f'<p>Antes</p><img src="/api/editor/imagens/pop_modelos/{nome}"><p>Depois</p>',
    )
    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados)

    assert "<img" not in capturado["html"]
    assert "Antes" in capturado["html"]
    assert "Depois" in capturado["html"]


def test_interpolar_conteudo_preserva_url_autenticada_da_imagem(db_conn_com_dados, _pasta_quion_isolada):
    nome = "f" * 32 + ".webp"
    modelo = _criar_modelo(
        db_conn_com_dados,
        conteudo=f'<img src="/api/editor/imagens/pop_modelos/{nome}">',
    )
    resultado = svc_pdf.interpolar_conteudo(modelo, usuario_id=1, conn=db_conn_com_dados)
    assert f"/api/editor/imagens/pop_modelos/{nome}" in resultado


# ── Environment Jinja2 reutilizado (Fase 2 — D2d) ──────────────────────────────


def test_renderizar_html_reutiliza_environment_module_level(monkeypatch):
    def _falha_se_instanciado(*args, **kwargs):
        raise AssertionError("Environment não deve ser recriado a cada renderização de PDF")

    monkeypatch.setattr(svc_pdf, "Environment", _falha_se_instanciado)
    html1 = svc_pdf._renderizar_html([{}], None, "Caderno de Teste")
    html2 = svc_pdf._renderizar_html([{}], None, "Caderno de Teste")
    assert isinstance(html1, str)
    assert isinstance(html2, str)


def test_data_de_emissao_do_pop_vem_de_agora(monkeypatch):
    monkeypatch.setattr(svc_pdf, "agora", lambda: datetime(2025, 12, 31, 23, 0))
    assert svc_pdf._variaveis_pop({})["data_emissao"] == "31/12/2025"


# Item 24.12: pops/pdf.html usa | safe; só a limpeza de _montar_secao segura o HTML gravado.
def test_gerar_pdf_individual_limpa_o_conteudo_antes_do_safe(db_conn_com_dados, monkeypatch):
    capturado = {}
    monkeypatch.setattr(svc_pdf, "gerar_bytes_pdf", lambda html: capturado.setdefault("html", html) or b"X")
    modelo = _criar_modelo(db_conn_com_dados)
    modelo["conteudo"] = '<p>Texto seguro</p><img src="x" onerror="alert(1)"><script>alert(2)</script>'

    svc_pdf.gerar_pdf_individual(modelo, usuario_id=1, conn=db_conn_com_dados)

    assert "Texto seguro" in capturado["html"]
    assert "onerror" not in capturado["html"]
    assert "<script" not in capturado["html"]
