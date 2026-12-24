from pathlib import Path

import httpx


class LazyAsyncClient:
    # Uma instância por domínio (email, pagamentos, ...) -- nunca compartilhada entre eles.
    def __init__(self, base_url: str, timeout: float) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    def get(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def gravar_chave_fernet_env(env_path: Path, env_var: str, chave: str) -> None:
    if env_path.exists():
        conteudo = env_path.read_text(encoding="utf-8")
        if env_var in conteudo:
            linhas = [f"{env_var}={chave}" if linha.startswith(env_var) else linha for linha in conteudo.splitlines()]
            env_path.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        else:
            with env_path.open("a", encoding="utf-8") as f:
                f.write(f"\n{env_var}={chave}\n")
    else:
        env_path.write_text(f"{env_var}={chave}\n", encoding="utf-8")
