import secrets

import pytest

from app import dependencies, main
from app.settings import settings

_RECUSADOS = {
    "vazio": "",
    "so_espacos": " " * 40,
    "texto_antigo_do_codigo": "dev-secret-change-in-production",
    "exemplo_do_setup_vps": "TROQUE_POR_STRING_ALEATORIA_LONGA",
    "curto": "a1" * 15,
}


@pytest.mark.parametrize("segredo", _RECUSADOS.values(), ids=_RECUSADOS.keys())
def test_segredo_ausente_de_exemplo_ou_curto_nao_assina_sessao(monkeypatch, segredo):
    monkeypatch.setattr(settings, "admin_secret", segredo)
    with pytest.raises(RuntimeError, match="QUION_ADMIN_SECRET") as recusa:
        dependencies.criar_cookie_sessao(1)
    if segredo.strip():
        assert segredo not in str(recusa.value)


def test_segredo_gerado_pelo_comando_do_manual_assina_e_le(monkeypatch):
    monkeypatch.setattr(settings, "admin_secret", secrets.token_hex(32))
    assert dependencies.ler_cookie_sessao(dependencies.criar_cookie_sessao(7))["uid"] == 7


async def test_servico_nao_sobe_sem_segredo_e_para_antes_do_banco(monkeypatch):
    monkeypatch.setattr(settings, "testing", False)
    monkeypatch.setattr(settings, "admin_secret", "")
    monkeypatch.setattr(main, "run_migrations", lambda: pytest.fail("o banco foi aberto sem segredo de sessão"))
    with pytest.raises(RuntimeError, match="QUION_ADMIN_SECRET"):
        async with main.lifespan(main.app):
            pass
