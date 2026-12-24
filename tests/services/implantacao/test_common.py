import pytest

from app.services.implantacao import common


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("2024-02-29", True),
        ("2023-02-29", False),
        ("2020-1-1", False),
        ("31/12/1990", False),
        ("2020-01-01 10:00:00", False),
        ("", False),
    ],
)
def test_data_valida(valor, esperado):
    assert common.data_valida(valor) is esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("2024-02-29 10:00:00", True),
        ("2023-02-29 10:00:00", False),
        ("2020-01-01 10:00", False),
        ("2020-01-01", False),
        ("2020-01-01 24:00:00", False),
        ("2020-1-1 10:00:00", False),
    ],
)
def test_data_hora_valida(valor, esperado):
    assert common.data_hora_valida(valor) is esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("10:00", True),
        ("10:00:00", True),
        ("9:00", False),
        ("24:00", False),
        ("10h", False),
        ("25:00", False),
    ],
)
def test_hora_valida(valor, esperado):
    assert common.hora_valida(valor) is esperado


def test_indice_nomes_anexos_mapeia_nome_normalizado_para_o_real(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "relatorio.pdf").write_bytes(b"x")
    (tmp_path / "sub" / "Foto.jpg").write_bytes(b"x")

    assert common.indice_nomes_anexos(tmp_path) == {"relatorio.pdf": "relatorio.pdf", "sub/foto.jpg": "sub/Foto.jpg"}
    assert common.indice_nomes_anexos(tmp_path / "inexistente") == {}


def test_erro_anexo_ausente_aponta_arquivo_com_nome_parecido():
    indice = {"relatorio.pdf": "relatorio.pdf", "sub/foto.jpg": "sub/Foto.jpg"}

    oc = common.erro_anexo_ausente("paciente_anexos", 3, "relatório.pdf", indice)

    assert oc.severidade == "erro"
    assert oc.campo == "arquivo_origem"
    assert oc.linha == 3
    assert oc.mensagem.startswith("Arquivo 'relatório.pdf' não encontrado na subpasta anexos/ do pacote")
    assert "existe 'relatorio.pdf'" in oc.mensagem
    assert "existe 'sub/Foto.jpg'" in common.erro_anexo_ausente("paciente_anexos", 1, "sub\\fotó.jpg", indice).mensagem


def test_erro_anexo_ausente_sem_parecido_mantem_mensagem_original():
    oc = common.erro_anexo_ausente("paciente_anexos", 2, "outro.pdf", {"relatorio.pdf": "relatorio.pdf"})

    assert oc.mensagem == "Arquivo 'outro.pdf' não encontrado na subpasta anexos/ do pacote"


@pytest.mark.parametrize("helper", ["erro", "aviso", "info"])
def test_tipo_cai_na_mensagem_quando_nao_informado(helper):
    funcao = getattr(common, helper)
    oc = funcao("pessoas", 1, "cpf", "Mensagem fixa") if helper == "erro" else funcao("pessoas", 1, "Mensagem fixa")

    assert oc.tipo == "Mensagem fixa"


@pytest.mark.parametrize("helper", ["erro", "aviso", "info"])
def test_tipo_informado_prevalece_sobre_a_mensagem(helper):
    funcao = getattr(common, helper)
    if helper == "erro":
        oc = funcao("pessoas", 1, "cpf", "CPF 123 inválido", tipo="X")
    else:
        oc = funcao("pessoas", 1, "CPF 123 inválido", tipo="X")

    assert oc.tipo == "X"
    assert oc.mensagem == "CPF 123 inválido"


_NOME_COM_APOSTROFO = "Fulano D'Avila.jpg"


def test_tipo_do_anexo_ausente_nao_leva_o_nome_do_arquivo():
    oc = common.erro_anexo_ausente("paciente_anexos", 2, _NOME_COM_APOSTROFO, {})

    assert _NOME_COM_APOSTROFO in oc.mensagem
    assert "Avila" not in oc.tipo
    assert oc.tipo == "Arquivo não encontrado na subpasta anexos/ do pacote"


def test_tipo_do_anexo_ausente_com_nome_parecido_e_outro_e_sem_nome():
    indice = {"fulano d'avila.jpg": "Fulano D'Avila.JPG"}

    oc = common.erro_anexo_ausente("paciente_anexos", 2, "fulano d'avila.jpg", indice)

    assert "D'Avila" in oc.mensagem
    assert "Avila" not in oc.tipo
    assert oc.tipo != common.erro_anexo_ausente("paciente_anexos", 2, "x.jpg", {}).tipo


def test_tipo_do_anexo_fora_do_pacote_nao_leva_o_nome_do_arquivo():
    oc = common.erro_anexo_fora_do_pacote("paciente_anexos", 4, "../" + _NOME_COM_APOSTROFO)

    assert _NOME_COM_APOSTROFO in oc.mensagem
    assert "Avila" not in oc.tipo


def _mensagem_de_recusa(monkeypatch, conteudo: bytes, mime: str, limite: int | None = None) -> str:
    from app.services import arquivos_util

    if limite is not None:
        monkeypatch.setattr(arquivos_util, "MAX_BYTES_POR_ARQUIVO", limite)
    with pytest.raises(ValueError) as exc:
        arquivos_util.validar_apenas(conteudo, mime, _NOME_COM_APOSTROFO)
    return str(exc.value)


def test_tipo_erro_arquivo_do_tipo_nao_permitido(monkeypatch):
    mensagem = _mensagem_de_recusa(monkeypatch, b"x", "application/x-msdownload")

    assert common.tipo_erro_arquivo(mensagem) == "Tipo de arquivo não permitido"


def test_tipo_erro_arquivo_do_tamanho_nao_leva_o_nome(monkeypatch):
    mensagem = _mensagem_de_recusa(monkeypatch, b"x" * 20, "application/pdf", limite=10)

    assert "Avila" in mensagem
    assert common.tipo_erro_arquivo(mensagem) == "Arquivo excede o limite de 20 MB"


def test_tipo_erro_arquivo_de_imagem_corrompida_e_dicom_invalido(monkeypatch):
    png = _mensagem_de_recusa(monkeypatch, b"nao e png", "image/png")
    dicom = _mensagem_de_recusa(monkeypatch, b"curto", "application/dicom")

    for mensagem in (png, dicom):
        assert "Avila" not in common.tipo_erro_arquivo(mensagem)
    assert common.tipo_erro_arquivo(png) == png
    assert common.tipo_erro_arquivo(dicom) == dicom


def test_texto_simples_tira_tags_e_decodifica_entidades():
    assert common.texto_simples("  <b>T&iacute;tulo</b> &amp; cia ") == "Título & cia"


def test_conteudo_importado_remove_imagem_externa_com_aviso():
    resultado, ocorrencias = common.conteudo_importado(
        "documentos", 2, "<p>A</p><img src='https://legado.example/a.png'><script>x</script>"
    )
    assert resultado == "<p>A</p>"
    assert [(o.severidade, o.campo, o.linha) for o in ocorrencias] == [("aviso", "conteudo", 2)]


def test_conteudo_importado_sem_imagem_nao_gera_aviso():
    assert common.conteudo_importado("documentos", 2, "<p>A</p>") == ("<p>A</p>", [])


@pytest.mark.parametrize(
    ("conteudo", "esperado"),
    [("'<p>A</p>'", "<p>A</p>"), ("  '<div>\n<p>A</p>\n</div>'  ", "<div>\n<p>A</p>\n</div>")],
)
def test_conteudo_importado_tira_aspas_simples_em_volta_do_html_com_aviso(conteudo, esperado):
    resultado, ocorrencias = common.conteudo_importado("prontuarios", 3, conteudo)
    assert resultado == esperado
    assert [(o.severidade, o.campo, o.linha, o.tipo) for o in ocorrencias] == [
        ("aviso", "conteudo", 3, "Conteúdo HTML entre aspas simples — aspas removidas")
    ]


@pytest.mark.parametrize("conteudo", ["<p>'A'</p>", "'texto'", "'<p>A</p>", "<p>A</p>'"])
def test_conteudo_importado_sem_aspas_em_volta_do_html_fica_como_veio(conteudo):
    resultado, ocorrencias = common.conteudo_importado("prontuarios", 3, conteudo)
    assert resultado == conteudo
    assert ocorrencias == []


def test_conteudo_importado_entre_aspas_com_imagem_externa_da_os_dois_avisos():
    resultado, ocorrencias = common.conteudo_importado(
        "documentos", 2, "'<p>A</p><img src='https://legado.example/a.png'>'"
    )
    assert resultado == "<p>A</p>"
    assert [o.tipo for o in ocorrencias] == [
        "Conteúdo HTML entre aspas simples — aspas removidas",
        "Imagem com endereço externo ou embutida removida",
    ]


def test_tipo_erro_arquivo_do_tamanho_de_stl_rar_e_mp4(monkeypatch):
    from app.services import arquivos_util

    monkeypatch.setattr(arquivos_util, "MAX_BYTES_ARQUIVO_GRANDE", 10)
    with pytest.raises(ValueError) as exc:
        arquivos_util.validar_apenas(b"solid " + b"x" * 20, "model/stl", _NOME_COM_APOSTROFO)
    mensagem = str(exc.value)

    assert "Avila" in mensagem
    assert common.tipo_erro_arquivo(mensagem) == "Arquivo excede o limite de 100 MB"
