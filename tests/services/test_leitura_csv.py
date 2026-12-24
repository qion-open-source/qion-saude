import csv

import pytest


def test_limite_de_campo_e_16_mb_e_configurado_no_modulo_csv():
    from app.services import leitura_csv

    assert leitura_csv.LIMITE_CAMPO_CSV == 16 * 1024 * 1024
    assert csv.field_size_limit() == leitura_csv.LIMITE_CAMPO_CSV


def test_ler_registros_devolve_cabecalho_e_linhas():
    from app.services import leitura_csv

    assert leitura_csv.ler_registros("a;b\n1;2\n") == [["a", "b"], ["1", "2"]]


def test_ler_registros_aceita_campo_de_200_mil_caracteres():
    from app.services import leitura_csv

    registros = leitura_csv.ler_registros("a;b\n1;" + "x" * 200_000 + "\n")
    assert len(registros[1][1]) == 200_000


def test_ler_registros_campo_acima_do_limite_informa_o_numero_do_registro():
    from app.services import leitura_csv

    texto = "a;b\n1;2\n3;" + "x" * (leitura_csv.LIMITE_CAMPO_CSV + 1) + "\n"
    with pytest.raises(leitura_csv.ErroLeituraCsv) as excinfo:
        leitura_csv.ler_registros(texto)
    assert excinfo.value.numero == 3
    assert "16 MB" in excinfo.value.motivo
