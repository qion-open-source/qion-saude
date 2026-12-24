from datetime import timedelta

from app import utils


def test_utc_local_le_texto_sem_fuso_como_utc():
    assert utils.utc_local("2026-10-29 14:22:54") == "2026-10-29 11:22:54"


def test_utc_local_volta_o_dia_entre_21h_e_meia_noite():
    assert utils.utc_local("2026-10-30 01:10:00") == "2026-10-29 22:10:00"


def test_utc_local_aceita_t_e_fracao_de_segundo():
    assert utils.utc_local("2026-10-29T14:22:54.123456") == "2026-10-29 11:22:54"


def test_utc_local_respeita_fuso_explicito():
    assert utils.utc_local("2026-11-05T12:00:00+00:00") == "2026-11-05 09:00:00"
    assert utils.utc_local("2026-11-05T09:00:00-03:00") == "2026-11-05 09:00:00"


def test_utc_local_devolve_vazio_data_e_invalido_como_vieram():
    assert utils.utc_local(None) is None
    assert utils.utc_local("") == ""
    assert utils.utc_local("2026-10-29") == "2026-10-29"
    assert utils.utc_local("não é uma data") == "não é uma data"


def test_utc_local_encadeado_com_fmt_dt_e_fmt_data():
    assert utils.fmt_dt(utils.utc_local("2026-10-29 14:22:54")) == "29/10/2026 11:22"
    assert utils.fmt_data(utils.utc_local("2026-10-30 01:10:00")) == "29/10/2026"


def test_periodo_em_utc_converte_dias_de_brasilia_em_limites_utc():
    assert utils.periodo_em_utc("2026-10-29", "2026-10-29") == ("2026-10-29 03:00:00", "2026-10-30 03:00:00")


def test_periodo_em_utc_vira_mes_e_ano():
    assert utils.periodo_em_utc("2026-12-31", "2026-12-31") == ("2026-12-31 03:00:00", "2027-01-01 03:00:00")


def test_periodo_em_utc_ignora_vazio_e_invalido():
    assert utils.periodo_em_utc(None, "") == (None, None)
    assert utils.periodo_em_utc("31/12/2026", "2026-13-01") == (None, None)


def test_tz_brasil_e_modificador_sqlite_sao_menos_tres_horas():
    assert utils.TZ_BRASIL.utcoffset(None) == timedelta(hours=-3)
    assert utils.MODIFICADOR_SQLITE_BRASIL == "-3 hours"
