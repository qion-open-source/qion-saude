from datetime import date, timedelta
from pathlib import Path

import pytest
from starlette.responses import Response

from app.schemas.pessoas import validar_cpf
from app.utils import (
    PAGE_SIZE_OPCOES,
    PAGE_SIZE_PADRAO,
    aplicar_toast,
    calcular_idade,
    fmt_brl,
    fmt_bytes,
    fmt_cnpj,
    fmt_cpf,
    fmt_data,
    fmt_dt,
    fmt_mime,
    fmt_tel,
    nome_proprio,
    paginar,
    parsear_brl,
    query_int_opcional,
    resolver_page_size,
)

# ── nome_proprio ──────────────────────────────────────────────────────────────


def test_nome_proprio_capitaliza_palavras():
    assert nome_proprio("JOSE SILVA") == "Jose Silva"


def test_nome_proprio_preposicoes_pt_em_minusculo():
    assert nome_proprio("JOSE DE SOUZA") == "Jose de Souza"


def test_nome_proprio_multiplas_preposicoes():
    assert nome_proprio("MARIA DAS GRACAS DOS SANTOS") == "Maria das Gracas dos Santos"


def test_nome_proprio_conectivo_e():
    assert nome_proprio("ANA E SILVA") == "Ana e Silva"


def test_nome_proprio_preposicoes_mistas():
    assert nome_proprio("PEDRO DA SILVA DO VALE") == "Pedro da Silva do Vale"


def test_nome_proprio_string_vazia_retorna_vazia():
    assert nome_proprio("") == ""


def test_nome_proprio_ja_capitalizado_preserva():
    assert nome_proprio("Carlos Souza") == "Carlos Souza"


def test_nome_proprio_minusculo_capitaliza():
    assert nome_proprio("ana luiza costa") == "Ana Luiza Costa"


# ── fmt_cpf ───────────────────────────────────────────────────────────────────


def test_fmt_cpf_11_digitos():
    assert fmt_cpf("12345678901") == "123.456.789-01"


def test_fmt_cpf_string_vazia_retorna_vazia():
    assert fmt_cpf("") == ""


def test_fmt_cpf_none_retorna_vazia():
    assert fmt_cpf(None) == ""


def test_fmt_cpf_ja_formatado_retorna_formatado():
    assert fmt_cpf("123.456.789-01") == "123.456.789-01"


def test_fmt_cpf_menos_de_11_digitos_retorna_original():
    assert fmt_cpf("1234567") == "1234567"


def test_fmt_cpf_com_zeros_a_esquerda():
    assert fmt_cpf("00000000191") == "000.000.001-91"


# ── fmt_cnpj ──────────────────────────────────────────────────────────────────


def test_fmt_cnpj_14_digitos():
    assert fmt_cnpj("12345678000199") == "12.345.678/0001-99"


def test_fmt_cnpj_string_vazia_retorna_vazia():
    assert fmt_cnpj("") == ""


def test_fmt_cnpj_none_retorna_vazia():
    assert fmt_cnpj(None) == ""


def test_fmt_cnpj_menos_de_14_digitos_retorna_original():
    assert fmt_cnpj("1234567") == "1234567"


def test_fmt_cnpj_ja_formatado():
    assert fmt_cnpj("12.345.678/0001-99") == "12.345.678/0001-99"


# ── fmt_data ──────────────────────────────────────────────────────────────────


def test_fmt_data_iso_para_brasileiro():
    assert fmt_data("2026-06-10") == "10/06/2026"


def test_fmt_data_string_vazia_retorna_vazia():
    assert fmt_data("") == ""


def test_fmt_data_none_retorna_vazia():
    assert fmt_data(None) == ""


def test_fmt_data_formato_invalido_retorna_original():
    assert fmt_data("10/06/2026") == "10/06/2026"


def test_fmt_data_com_tempo_nao_quebra():
    """fmt_data com datetime ISO completo não lança exceção (comportamento documentado)."""
    resultado = fmt_data("2026-06-10 10:30:00")
    # a função não suporta formato com hora, mas não deve lançar exceção
    assert isinstance(resultado, str)


# ── fmt_tel ───────────────────────────────────────────────────────────────────


def test_fmt_tel_celular_11_digitos():
    assert fmt_tel("11987654321") == "(11) 98765-4321"


def test_fmt_tel_fixo_10_digitos():
    assert fmt_tel("1133334444") == "(11) 3333-4444"


def test_fmt_tel_com_codigo_pais_55():
    assert fmt_tel("5511987654321") == "(11) 98765-4321"


def test_fmt_tel_string_vazia_retorna_vazia():
    assert fmt_tel("") == ""


def test_fmt_tel_none_retorna_vazia():
    assert fmt_tel(None) == ""


def test_fmt_tel_formato_desconhecido_retorna_original():
    assert fmt_tel("12345") == "12345"


def test_fmt_tel_numero_de_outro_pais_fica_como_gravado():
    assert fmt_tel("+14155552671") == "+14155552671"


# ── validar_cpf ───────────────────────────────────────────────────────────────


def test_validar_cpf_valido_retorna_digitos_limpos():
    assert validar_cpf("529.982.247-25") == "52998224725"


def test_validar_cpf_digito_verificador_errado():
    with pytest.raises(ValueError, match="inválido"):
        validar_cpf("529.982.247-26")


def test_validar_cpf_todos_iguais_invalido():
    with pytest.raises(ValueError, match="inválido"):
        validar_cpf("11111111111")


def test_validar_cpf_menos_de_11_digitos():
    with pytest.raises(ValueError, match="11 dígitos"):
        validar_cpf("1234567")


# Item 22.9: uma definição só, a de app/schemas/pessoas, que o cadastro e a importação de pessoas já usam.
def test_validar_cpf_nao_fica_em_app_utils():
    import app.utils as utils

    assert not hasattr(utils, "validar_cpf")


def test_validar_cpf_tem_uma_definicao_so_no_app():
    raiz = Path(__file__).resolve().parents[1]
    definicoes = [
        arquivo.relative_to(raiz).as_posix()
        for arquivo in sorted((raiz / "app").rglob("*.py"))
        if "def validar_cpf(" in arquivo.read_text(encoding="utf-8")
    ]

    assert definicoes == ["app/schemas/pessoas/__init__.py"]


# ── fmt_brl / parsear_brl ─────────────────────────────────────────────────────


def test_fmt_brl_zero():
    assert fmt_brl(0) == "0,00"


def test_fmt_brl_milhar():
    assert fmt_brl(1350.5) == "1.350,50"


def test_fmt_brl_none_retorna_zero():
    assert fmt_brl(None) == "0,00"


def test_parsear_brl_converte_para_float():
    assert parsear_brl("1.350,50") == pytest.approx(1350.5)


def test_parsear_brl_string_vazia_retorna_zero():
    assert parsear_brl("") == pytest.approx(0.0)


# Item 25.12 (F5-03): inf passa no CHECK do banco e derruba as telas que somam ou mostram o valor.
@pytest.mark.parametrize("texto", ["inf", "-inf", "nan", "1e999", "1000000000"])
def test_parsear_brl_recusa_valor_que_nao_e_dinheiro(texto):
    with pytest.raises(ValueError):
        parsear_brl(texto)


def test_parsear_brl_arredonda_para_centavos():
    assert parsear_brl("10,999") == 11.0


# Item 25.25: arredondado antes da conferência do sinal, -0,001 virava zero e passava.
@pytest.mark.parametrize("texto", ["-0,001", "-5"])
def test_parsear_brl_recusa_valor_negativo(texto):
    with pytest.raises(ValueError, match="negativo"):
        parsear_brl(texto)


# ── paginar ───────────────────────────────────────────────────────────────────


def test_paginar_primeira_pagina():
    p = paginar(total=25, page=1, por_pagina=10)
    assert p["pagina"] == 1
    assert p["offset"] == 0
    assert p["total_paginas"] == 3
    assert p["total"] == 25


def test_paginar_pagina_alem_do_total_clipa():
    p = paginar(total=10, page=99, por_pagina=10)
    assert p["pagina"] == 1


def test_paginar_total_zero_retorna_uma_pagina():
    p = paginar(total=0, page=1)
    assert p["total_paginas"] == 1


def test_paginar_retorna_por_pagina_no_dict():
    assert paginar(total=23, page=1, por_pagina=20)["por_pagina"] == 20


def test_paginar_sem_por_pagina_usa_novo_padrao():
    assert paginar(total=23, page=1)["por_pagina"] == PAGE_SIZE_PADRAO


def test_paginar_com_primeiro_registro_ancora_offset_exato():
    p = paginar(9752, page=1, por_pagina=10, primeiro_registro=46)
    assert p["offset"] == 45
    assert p["pagina"] == 5


def test_paginar_com_primeiro_registro_nao_regride_no_fim_da_lista():
    p = paginar(9752, page=1, por_pagina=20, primeiro_registro=9751)
    assert p["offset"] == 9750


def test_paginar_sem_primeiro_registro_comportamento_inalterado():
    p = paginar(9752, page=10, por_pagina=5)
    assert p["offset"] == 45
    assert p["pagina"] == 10


def test_paginar_primeiro_registro_com_total_zero_nao_quebra():
    p = paginar(0, page=1, por_pagina=5, primeiro_registro=46)
    assert p["offset"] == 0
    assert p["pagina"] == 1


def test_paginar_primeiro_registro_alem_do_total_e_clampado():
    p = paginar(100, page=1, por_pagina=10, primeiro_registro=999)
    assert p["offset"] <= 99


# ── resolver_page_size ───────────────────────────────────────────────────────


def test_resolver_page_size_none_retorna_padrao():
    assert resolver_page_size(None) == PAGE_SIZE_PADRAO


@pytest.mark.parametrize("valor", PAGE_SIZE_OPCOES)
def test_resolver_page_size_valor_permitido_retorna_o_proprio(valor):
    assert resolver_page_size(valor) == valor


@pytest.mark.parametrize("valor", [7, 0, -1, 999, 1000000])
def test_resolver_page_size_valor_fora_do_conjunto_retorna_padrao(valor):
    assert resolver_page_size(valor) == PAGE_SIZE_PADRAO


def test_resolver_page_size_none_com_padrao_customizado_retorna_padrao_customizado():
    assert resolver_page_size(None, padrao=10) == 10


def test_resolver_page_size_valor_invalido_com_padrao_customizado_retorna_padrao_customizado():
    assert resolver_page_size(999, padrao=10) == 10


def test_resolver_page_size_valor_valido_vence_padrao_customizado():
    assert resolver_page_size(20, padrao=10) == 20


# ── query_int_opcional ───────────────────────────────────────────────────────


def test_query_int_opcional_string_vazia_retorna_none():
    assert query_int_opcional("") is None


def test_query_int_opcional_espacos_retorna_none():
    assert query_int_opcional("   ") is None


def test_query_int_opcional_nao_numerico_retorna_none():
    assert query_int_opcional("abc") is None


def test_query_int_opcional_valor_valido_retorna_int():
    assert query_int_opcional("7") == 7


# ── fmt_dt ────────────────────────────────────────────────────────────────────


def test_fmt_dt_none_retorna_traco():
    assert fmt_dt(None) == "—"


def test_fmt_dt_string_vazia_retorna_traco():
    assert fmt_dt("") == "—"


def test_fmt_dt_iso_formata_corretamente():
    assert fmt_dt("2026-06-15T14:30:00") == "15/06/2026 14:30"


# ── TC-033-11: fmt_bytes e fmt_mime ───────────────────────────────────────────


def test_fmt_bytes_abaixo_de_1kb():
    assert fmt_bytes(512) == "512 B"


def test_fmt_bytes_em_kb():
    resultado = fmt_bytes(2048)
    assert "KB" in resultado
    assert "," in resultado


def test_fmt_bytes_em_mb():
    resultado = fmt_bytes(2 * 1024 * 1024)
    assert "MB" in resultado
    assert "," in resultado


def test_fmt_mime_tipo_conhecido():
    resultado = fmt_mime("application/pdf")
    assert resultado != "application/pdf"
    assert len(resultado) > 0


# ── calcular_idade ────────────────────────────────────────────────────────────


def test_calcular_idade_nulo_retorna_none():
    assert calcular_idade(None) is None
    assert calcular_idade("") is None


def test_calcular_idade_invalida_retorna_none():
    assert calcular_idade("data-invalida") is None


def test_calcular_idade_aniversario_ja_passou_no_ano():
    hoje = date.today()
    nascimento = hoje.replace(year=hoje.year - 30) - timedelta(days=10)
    assert calcular_idade(nascimento.isoformat()) == 30


def test_calcular_idade_aniversario_ainda_nao_chegou_no_ano():
    hoje = date.today()
    nascimento = hoje.replace(year=hoje.year - 30) + timedelta(days=10)
    assert calcular_idade(nascimento.isoformat()) == 29


def test_calcular_idade_aceita_datetime_iso_completo():
    hoje = date.today()
    nascimento = hoje.replace(year=hoje.year - 40)
    assert calcular_idade(f"{nascimento.isoformat()}T00:00:00") == 40


def test_fmt_mime_tipo_desconhecido_retorna_extensao():
    resultado = fmt_mime("application/x-tipo-inventado")
    assert "x-tipo-inventado".upper() in resultado.upper() or len(resultado) > 0


# ── aplicar_toast ────────────────────────────────────────────────────────────


def test_aplicar_toast_encoda_mensagem_com_acento():
    resp = Response("x")
    aplicar_toast(resp, erro="Data inicial ignorada: formato inválido.")
    assert resp.headers["X-Toast-Error"] == "Data%20inicial%20ignorada%3A%20formato%20inv%C3%A1lido."


def test_aplicar_toast_so_seta_headers_informados():
    resp = Response("x")
    aplicar_toast(resp, sucesso="Serviço salvo.")
    assert "X-Toast-Success" in resp.headers
    assert "X-Toast-Warning" not in resp.headers
    assert "X-Toast-Error" not in resp.headers


def test_aplicar_toast_vazio_nao_seta_nada():
    resp = Response("x")
    aplicar_toast(resp, sucesso="", aviso="", erro="")
    assert "X-Toast-Success" not in resp.headers
    assert "X-Toast-Warning" not in resp.headers
    assert "X-Toast-Error" not in resp.headers
