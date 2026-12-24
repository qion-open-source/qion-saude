import io
import json

import pytest
from PIL import Image

from app import marca
from app.settings import settings
from tests.conftest import criar_usuario_com_papel


@pytest.fixture(autouse=True)
def _marca_isolada(monkeypatch):
    monkeypatch.setattr(marca, "_IMAGENS", {"tela": False, "versao": 0}, raising=False)
    monkeypatch.setattr(settings, "marca_dir", "")


def _imagem(largura, altura, formato="PNG"):
    saida = io.BytesIO()
    Image.new("RGB", (largura, altura), (10, 120, 200)).save(saida, format=formato)
    return saida.getvalue()


def _tamanho(caminho):
    with Image.open(caminho) as img:
        return img.size


def _admin(conn):
    return criar_usuario_com_papel(conn, "administrador", "adm1833@teste.com")


def _auditoria(conn):
    linhas = conn.execute(
        "SELECT dados_antes, dados_depois FROM log_auditoria WHERE entidade = 'marca_config' ORDER BY id"
    ).fetchall()
    return [(json.loads(r[0]), json.loads(r[1])) for r in linhas]


def test_icone_gera_os_quatro_arquivos_e_o_logo_vem_do_padrao():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(_imagem(600, 600, "JPEG"), None)

    assert identidade_sistema.tem_previa()
    pendente = identidade_sistema.pasta_imagens() / "pendente"
    assert _tamanho(pendente / "icone.png") == (512, 512)
    assert _tamanho(pendente / "icon-512.png") == (512, 512)
    assert _tamanho(pendente / "icon-192.png") == (192, 192)
    assert _tamanho(pendente / "favicon.png") == (32, 32)
    assert (pendente / "logo.png").read_bytes() == identidade_sistema.caminho_imagem("logo.png").read_bytes()


def test_logo_alto_e_gravado_com_160_pixels_de_altura():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(None, _imagem(1000, 400, "WEBP"))

    assert _tamanho(identidade_sistema.pasta_imagens() / "pendente" / "logo.png") == (400, 160)


@pytest.mark.parametrize("lados", [(600, 500), (400, 400)])
def test_icone_que_nao_e_quadrado_ou_e_pequeno_recusa(lados):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="quadrada, com pelo menos 512 × 512"):
        identidade_sistema.preparar_previa(_imagem(*lados), None)
    assert not identidade_sistema.tem_previa()


@pytest.mark.parametrize("lados", [(800, 100), (300, 60), (150, 100)])
def test_logo_baixo_ou_fora_da_proporcao_recusa(lados):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="de 2 a 5 vezes mais larga que alta"):
        identidade_sistema.preparar_previa(None, _imagem(*lados))
    assert not identidade_sistema.tem_previa()


@pytest.mark.parametrize(
    "conteudo",
    [b'<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"></svg>', _imagem(600, 600, "GIF")],
)
def test_svg_e_formato_fora_da_lista_recusam(conteudo):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="Ícone: use uma imagem PNG, JPEG ou WebP."):
        identidade_sistema.preparar_previa(conteudo, None)


def test_jpeg_de_celular_com_mais_de_uma_imagem_e_aceito():
    from app.services import identidade_sistema

    saida = io.BytesIO()
    Image.new("RGB", (600, 600), (10, 120, 200)).save(
        saida, format="MPO", save_all=True, append_images=[Image.new("RGB", (60, 60))]
    )
    identidade_sistema.preparar_previa(saida.getvalue(), None)

    assert identidade_sistema.tem_previa()


def test_arquivo_acima_de_2_mb_recusa():
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="Logotipo: o arquivo passa de 2 MB."):
        identidade_sistema.preparar_previa(None, b"x" * (2 * 1024 * 1024 + 1))


def test_envio_sem_arquivo_recusa():
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="Escolha o ícone, o logotipo ou os dois."):
        identidade_sistema.preparar_previa(None, None)


def test_aplicar_troca_as_imagens_registra_e_sobe_a_versao(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.preparar_previa(_imagem(512, 512), _imagem(300, 100))
    identidade_sistema.aplicar_imagens(uid, db_conn)

    assert marca.imagens_da_tela() is True
    assert marca.versao_imagens() == 1
    assert identidade_sistema.caminho_imagem("icone.png") == identidade_sistema.pasta_imagens() / "ativa" / "icone.png"
    assert not identidade_sistema.tem_previa()
    assert tuple(db_conn.execute("SELECT imagens_tela, imagens_versao FROM marca_config").fetchone()) == (1, 1)
    assert _auditoria(db_conn) == [
        (
            {"imagens_tela": False, "imagens_versao": 0, "icone_arquivo": None, "logo_arquivo": None},
            {"imagens_tela": True, "imagens_versao": 1, "icone_arquivo": "imagem", "logo_arquivo": "imagem"},
        )
    ]


def test_aplicar_sem_previa_recusa(db_conn):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="Não há prévia para aplicar"):
        identidade_sistema.aplicar_imagens(_admin(db_conn), db_conn)
    assert _auditoria(db_conn) == []


def test_restaurar_volta_para_as_imagens_da_instalacao(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.preparar_previa(_imagem(512, 512), None)
    identidade_sistema.aplicar_imagens(uid, db_conn)
    identidade_sistema.restaurar_imagens(uid, db_conn)

    assert marca.imagens_da_tela() is False
    assert marca.versao_imagens() == 2
    assert identidade_sistema.caminho_imagem("icone.png").parent.name == "marca"
    assert not (identidade_sistema.pasta_imagens() / "ativa" / "icone.png").exists()
    assert _auditoria(db_conn)[-1] == (
        {"imagens_tela": True, "imagens_versao": 1, "icone_arquivo": "imagem"},
        {"imagens_tela": False, "imagens_versao": 2, "icone_arquivo": None},
    )


def test_restaurar_sem_imagens_da_tela_recusa(db_conn):
    from app.services import identidade_sistema

    with pytest.raises(ValueError, match="As imagens já são as da instalação."):
        identidade_sistema.restaurar_imagens(_admin(db_conn), db_conn)


def test_descartar_apaga_a_previa():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(_imagem(512, 512), None)
    identidade_sistema.descartar_previa()

    assert not identidade_sistema.tem_previa()
    assert identidade_sistema.arquivo_previa("icone.png") is None


def test_previa_so_entrega_os_arquivos_da_marca():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(_imagem(512, 512), None)

    assert identidade_sistema.arquivo_previa("icone.png") is not None
    assert identidade_sistema.arquivo_previa("../ativa/icone.png") is None
    assert identidade_sistema.arquivo_previa("qion-icone-ciano.png") is None


def test_carregar_le_as_imagens_gravadas(db_conn):
    from app.services import identidade_sistema

    db_conn.execute("UPDATE marca_config SET imagens_tela = 1, imagens_versao = 5 WHERE id = 1")
    db_conn.commit()
    identidade_sistema.carregar(db_conn)

    assert marca.imagens_da_tela() is True
    assert marca.versao_imagens() == 5


def test_sem_imagens_da_tela_vale_a_pasta_da_instalacao(tmp_path, monkeypatch):
    from app.services import identidade_sistema

    monkeypatch.setattr(settings, "marca_dir", str(tmp_path))

    assert identidade_sistema.caminho_imagem("logo.png") == tmp_path / "logo.png"


def test_previa_guarda_o_nome_de_cada_imagem_enviada():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(_imagem(512, 512), None, icone_nome="C:\\fotos\\marca.png")
    assert identidade_sistema.arquivos_previa() == {"icone": "marca.png", "logo": None}

    identidade_sistema.preparar_previa(None, _imagem(300, 100), logo_nome="logo horizontal.webp")
    assert identidade_sistema.arquivos_previa() == {"icone": "marca.png", "logo": "logo horizontal.webp"}


def test_descartar_apaga_os_nomes_da_previa():
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(_imagem(512, 512), None, icone_nome="marca.png")
    identidade_sistema.descartar_previa()

    assert identidade_sistema.arquivos_previa() == {"icone": None, "logo": None}


def test_aplicar_grava_o_nome_de_cada_imagem_e_restaurar_apaga(db_conn):
    from app.services import identidade_sistema

    uid = _admin(db_conn)
    identidade_sistema.preparar_previa(_imagem(512, 512), _imagem(300, 100), "marca.png", "logo.png")
    identidade_sistema.aplicar_imagens(uid, db_conn)
    assert identidade_sistema.arquivos_aplicados(db_conn) == {"icone": "marca.png", "logo": "logo.png"}

    identidade_sistema.preparar_previa(None, _imagem(400, 100), logo_nome="logo-novo.png")
    identidade_sistema.aplicar_imagens(uid, db_conn)
    assert identidade_sistema.arquivos_aplicados(db_conn) == {"icone": "marca.png", "logo": "logo-novo.png"}

    identidade_sistema.restaurar_imagens(uid, db_conn)
    assert identidade_sistema.arquivos_aplicados(db_conn) == {"icone": None, "logo": None}


def test_so_o_logo_aplicado_deixa_o_icone_sem_nome(db_conn):
    from app.services import identidade_sistema

    identidade_sistema.preparar_previa(None, _imagem(300, 100), logo_nome="logo.png")
    identidade_sistema.aplicar_imagens(_admin(db_conn), db_conn)

    assert identidade_sistema.arquivos_aplicados(db_conn) == {"icone": None, "logo": "logo.png"}


def test_imagem_acima_do_limite_de_pixels_recusa(monkeypatch):
    from app.services import arquivos_util, identidade_sistema

    monkeypatch.setattr(arquivos_util, "MAX_PIXELS_IMAGEM", 1000, raising=False)

    with pytest.raises(ValueError, match="Ícone: A imagem passa de 0 megapixels"):
        identidade_sistema.preparar_previa(_imagem(600, 600), None)
    assert not identidade_sistema.tem_previa()
