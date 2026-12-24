from datetime import datetime

from app.utils import agora
from app.whatsapp import retry_policy
from app.whatsapp.exceptions import (
    WappError,
    WappNumberNotOnWhatsApp,
    WappRateLimited,
    WappTokenExpired,
)

# ── deve_tentar_novamente ────────────────────────────────────────────────────


def test_deve_tentar_novamente_erro_generico_dentro_do_limite():
    assert retry_policy.deve_tentar_novamente(1, WappError("falha")) is True
    assert retry_policy.deve_tentar_novamente(2, WappError("falha")) is True


def test_deve_tentar_novamente_erro_generico_fora_do_limite():
    assert retry_policy.deve_tentar_novamente(3, WappError("falha")) is False


def test_deve_tentar_novamente_token_expirado_nunca_reagenda():
    assert retry_policy.deve_tentar_novamente(1, WappTokenExpired("expirado")) is False


def test_deve_tentar_novamente_numero_nao_whatsapp_nunca_reagenda():
    assert retry_policy.deve_tentar_novamente(1, WappNumberNotOnWhatsApp("sem wpp")) is False


# ── proximo_agendamento ──────────────────────────────────────────────────────


def test_proximo_agendamento_usa_backoff_crescente():
    instante = agora()
    erro = WappRateLimited("limite")

    t1 = retry_policy.proximo_agendamento(1, erro)
    t2 = retry_policy.proximo_agendamento(2, erro)
    t3 = retry_policy.proximo_agendamento(3, erro)

    assert (t1 - instante).total_seconds() == pytest_approx(60)
    assert (t2 - instante).total_seconds() == pytest_approx(300)
    assert (t3 - instante).total_seconds() == pytest_approx(900)


def test_proximo_agendamento_alem_do_backoff_usa_ultimo_intervalo():
    instante = agora()
    t5 = retry_policy.proximo_agendamento(5, WappError("falha"))
    assert (t5 - instante).total_seconds() == pytest_approx(900)


def test_proximo_agendamento_usa_a_hora_do_app(monkeypatch):
    monkeypatch.setattr(retry_policy, "agora", lambda: datetime(2026, 10, 29, 9, 30))
    assert retry_policy.proximo_agendamento(1, WappRateLimited("limite")) == datetime(2026, 10, 29, 9, 31)


def pytest_approx(valor, tolerancia=2):
    class _Approx:
        def __eq__(self, other):
            return abs(other - valor) <= tolerancia

    return _Approx()


# ── status_final ─────────────────────────────────────────────────────────────


def test_status_final_numero_nao_whatsapp_cancela():
    assert retry_policy.status_final(WappNumberNotOnWhatsApp("sem wpp")) == "cancelado"


def test_status_final_erro_generico_marca_falhou():
    assert retry_policy.status_final(WappError("falha")) == "falhou"


def test_status_final_token_expirado_marca_falhou():
    assert retry_policy.status_final(WappTokenExpired("expirado")) == "falhou"
