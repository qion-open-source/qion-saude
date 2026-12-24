import pytest

from app.settings import settings


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("  Clínica   Aurora ", "Clínica Aurora"), ("Pé d'Água & Cia.", "Pé d'Água & Cia."), ("Alfa-Beta", "Alfa-Beta")],
)
def test_normalizar_nome_aceita_e_limpa(entrada, esperado):
    from app import marca

    assert marca.normalizar_nome(entrada) == esperado


@pytest.mark.parametrize("entrada", ["", "A", "A" * 21, "Nome{x}", "<b>Nome</b>", "Linha\nDois", "-Nome"])
def test_normalizar_nome_recusa(entrada):
    from app import marca

    assert marca.normalizar_nome(entrada) is None


def test_normalizar_nome_recusa_none():
    from app import marca

    assert marca.normalizar_nome(None) is None


def test_normalizar_nome_conta_caracteres_nao_bytes():
    from app import marca

    assert marca.normalizar_nome("Ç" * 20) == "Ç" * 20


def test_nome_sistema_e_suporte_padrao_e_configurado(monkeypatch):
    from app import marca

    monkeypatch.setattr(settings, "marca_nome", "")
    monkeypatch.setattr(settings, "suporte_nome", "")
    assert marca.nome_sistema() == marca.NOME_PADRAO
    assert marca.nome_suporte() == marca.NOME_PADRAO

    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    monkeypatch.setattr(settings, "suporte_nome", "Fornecedor X")
    assert marca.nome_sistema() == "Clínica Exemplo"
    assert marca.nome_suporte() == "Fornecedor X"

    monkeypatch.setattr(settings, "marca_nome", "<inválido>")
    monkeypatch.setattr(settings, "suporte_nome", "<inválido>")
    assert marca.nome_sistema() == marca.NOME_PADRAO
    assert marca.nome_suporte() == marca.NOME_PADRAO


def test_nome_da_tela_vale_sobre_o_da_instalacao(monkeypatch):
    from app import marca

    monkeypatch.setattr(marca, "_TELA", {"nome": None}, raising=False)
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")

    marca.definir_nome_tela("Clínica Sol")
    assert marca.nome_sistema() == "Clínica Sol"
    assert marca.nome_instalacao() == "Clínica Exemplo"

    marca.definir_nome_tela(None)
    assert marca.nome_sistema() == "Clínica Exemplo"


def test_imagens_da_tela_comecam_desligadas_e_seguem_o_que_foi_definido(monkeypatch):
    from app import marca

    monkeypatch.setattr(marca, "_IMAGENS", {"tela": False, "versao": 0}, raising=False)
    assert (marca.imagens_da_tela(), marca.versao_imagens()) == (False, 0)

    marca.definir_imagens_tela(True, 3)

    assert (marca.imagens_da_tela(), marca.versao_imagens()) == (True, 3)
