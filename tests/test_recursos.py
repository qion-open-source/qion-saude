import importlib.util
from pathlib import Path

import dotenv
import pytest

import app.settings as settings_module
from app import recursos
from app.settings import settings


def _settings_lido_de_novo(monkeypatch, valor):
    # Outra cópia do módulo, lida com o ambiente do teste; a que o sistema usa não é recarregada.
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    if valor is None:
        monkeypatch.delenv("QUION_COBRANCA_HABILITADA", raising=False)
    else:
        monkeypatch.setenv("QUION_COBRANCA_HABILITADA", valor)
    spec = importlib.util.spec_from_file_location("settings_do_teste", Path(settings_module.__file__))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.settings


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, False), ("", False), ("false", False), ("1", False), ("true", True), ("TRUE", True)],
)
def test_so_o_valor_true_liga_a_cobranca_no_servidor(monkeypatch, valor, esperado):
    assert _settings_lido_de_novo(monkeypatch, valor).cobranca_habilitada is esperado


def test_a_cobranca_segue_o_interruptor_do_servidor(monkeypatch):
    # raising=False: o nome nasce em app/settings.py junto com este teste (T7).
    monkeypatch.setattr(settings, "cobranca_habilitada", True, raising=False)
    assert recursos.cobranca_whatsapp_habilitada() is True
    monkeypatch.setattr(settings, "cobranca_habilitada", False, raising=False)
    assert recursos.cobranca_whatsapp_habilitada() is False
