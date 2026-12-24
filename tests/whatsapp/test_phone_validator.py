import pytest

from app.whatsapp import phone_validator


def test_variantes_de_celular_sem_o_nono_digito_incluem_a_forma_com_nove():
    assert phone_validator.variantes_numero("551188887777") == [
        "+551188887777",
        "551188887777",
        "+5511988887777",
        "5511988887777",
    ]


def test_variantes_de_celular_com_o_nono_digito_incluem_a_forma_sem_nove():
    assert phone_validator.variantes_numero("+5511988887777") == [
        "+5511988887777",
        "5511988887777",
        "+551188887777",
        "551188887777",
    ]


def test_variantes_de_telefone_fixo_so_mudam_o_mais():
    assert phone_validator.variantes_numero("+551133334444") == ["+551133334444", "551133334444"]


def test_variantes_de_numero_vazio():
    assert phone_validator.variantes_numero("") == []


def test_numero_recebido_ganha_o_mais():
    assert phone_validator.numero_recebido_e164("5511988887777") == "+5511988887777"
    assert phone_validator.numero_recebido_e164("+5511988887777") == "+5511988887777"
    assert phone_validator.numero_recebido_e164("") == ""


def test_numero_whatsapp_aceita_celular_sem_o_nono_digito_como_veio():
    assert phone_validator.normalizar_numero_whatsapp("553184294661") == "+553184294661"
    assert phone_validator.normalizar_numero_whatsapp("+553184294661") == "+553184294661"


def test_numero_whatsapp_valido_sai_em_e164():
    assert phone_validator.normalizar_numero_whatsapp("(31) 98429-4661") == "+5531984294661"
    assert phone_validator.normalizar_numero_whatsapp("551133334444") == "+551133334444"


def test_numero_whatsapp_recusa_numero_invalido():
    for numero in ("123", "abc", "+552084294661"):
        with pytest.raises(ValueError, match="Número inválido"):
            phone_validator.normalizar_numero_whatsapp(numero)


def test_chave_telefone_e_a_mesma_para_formatos_do_mesmo_numero():
    for numero in ("(31) 98429-4661", "+5531984294661", "553184294661", "+553184294661"):
        assert phone_validator.chave_telefone(numero) == "+5531984294661"


def test_chave_telefone_de_fixo_e_de_numero_invalido():
    assert phone_validator.chave_telefone("31 3333-4444") == "+553133334444"
    assert phone_validator.chave_telefone(" 123 ") == "123"


def test_cadastro_aceita_celular_sem_o_nono_digito_e_grava_com_o_nove():
    assert phone_validator.normalizar_e164_cadastro("(31) 8414-8990") == "+5531984148990"
    assert phone_validator.normalizar_e164_cadastro("+55 31 8414-8990") == "+5531984148990"


def test_cadastro_mantem_fixo_celular_com_nove_e_numero_de_outro_pais():
    assert phone_validator.normalizar_e164_cadastro("(31) 3333-4444") == "+553133334444"
    assert phone_validator.normalizar_e164_cadastro("(31) 98414-8990") == "+5531984148990"
    assert phone_validator.normalizar_e164_cadastro("+1 415 555 2671") == "+14155552671"


def test_cadastro_recusa_numero_invalido():
    with pytest.raises(ValueError):
        phone_validator.normalizar_e164_cadastro("(31) 1234-567")
