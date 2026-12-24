import httpx
import pytest

from app.services._credencial_cifrada_utils import LazyAsyncClient, gravar_chave_fernet_env

# ── LazyAsyncClient ───────────────────────────────────────────────────────────


def test_lazy_client_get_retorna_mesma_instancia():
    estado = LazyAsyncClient(base_url="https://exemplo.com", timeout=5.0)
    a = estado.get()
    b = estado.get()
    assert a is b
    assert isinstance(a, httpx.AsyncClient)


@pytest.mark.asyncio
async def test_lazy_client_close_reseta_para_nova_instancia():
    estado = LazyAsyncClient(base_url="https://exemplo.com", timeout=5.0)
    a = estado.get()
    await estado.close()
    b = estado.get()
    assert a is not b


@pytest.mark.asyncio
async def test_lazy_client_close_sem_cliente_criado_nao_levanta():
    estado = LazyAsyncClient(base_url="https://exemplo.com", timeout=5.0)
    await estado.close()


# ── gravar_chave_fernet_env ───────────────────────────────────────────────────


def test_gravar_chave_arquivo_ausente_cria(tmp_path):
    env = tmp_path / ".env"
    gravar_chave_fernet_env(env, "MINHA_VAR", "chave123")
    assert env.read_text(encoding="utf-8") == "MINHA_VAR=chave123\n"


def test_gravar_chave_arquivo_existe_sem_variavel_adiciona_ao_final(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OUTRA_VAR=x\n", encoding="utf-8")
    gravar_chave_fernet_env(env, "MINHA_VAR", "chave123")
    conteudo = env.read_text(encoding="utf-8")
    assert "OUTRA_VAR=x" in conteudo
    assert "MINHA_VAR=chave123" in conteudo


def test_gravar_chave_arquivo_existe_com_variavel_substitui_so_a_linha(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OUTRA_VAR=x\nMINHA_VAR=antiga\nDEPOIS_VAR=y\n", encoding="utf-8")
    gravar_chave_fernet_env(env, "MINHA_VAR", "nova")
    linhas = env.read_text(encoding="utf-8").splitlines()
    assert "OUTRA_VAR=x" in linhas
    assert "MINHA_VAR=nova" in linhas
    assert "MINHA_VAR=antiga" not in linhas
    assert "DEPOIS_VAR=y" in linhas
