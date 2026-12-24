import pytest
from cryptography.fernet import Fernet

from app.services.pagamentos import crypto
from app.settings import settings


@pytest.fixture
def fernet_key(monkeypatch):
    chave = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "pagamentos_fernet_key", chave)
    return chave


# ── crypto ──────────────────────────────────────────────────────────────────


def test_crypto_round_trip(fernet_key):
    claro = b"sup_sk_exemplo_credencial"
    assert crypto.decifrar(crypto.cifrar(claro)) == claro


def test_crypto_token_nao_e_texto_puro(fernet_key):
    claro = b"segredo"
    assert crypto.cifrar(claro) != claro


def test_crypto_gera_e_persiste_chave_quando_ausente(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    monkeypatch.setattr(crypto, "_ENV_PATH", env)
    monkeypatch.setattr(settings, "pagamentos_fernet_key", "")

    f = crypto.get_fernet()
    assert settings.pagamentos_fernet_key
    assert "QUION_PAGAMENTOS_FERNET_KEY=" in env.read_text(encoding="utf-8")
    # a chave recém-gerada funciona para o ciclo completo
    assert f.decrypt(f.encrypt(b"x")) == b"x"


def test_crypto_chave_propria_nao_e_a_do_whatsapp(monkeypatch, tmp_path):
    monkeypatch.setattr(crypto, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(settings, "pagamentos_fernet_key", "")
    monkeypatch.setattr(settings, "wapp_fernet_key", Fernet.generate_key().decode())

    crypto.get_fernet()
    assert settings.pagamentos_fernet_key != settings.wapp_fernet_key
