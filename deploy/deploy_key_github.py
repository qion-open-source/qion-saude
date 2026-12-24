import json
import logging
import os
import re
import subprocess

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

_log = logging.getLogger("deploy_key_github")

REPO_PADRAO = "ACAMODESTO/qion"
_GITHUB_META_URL = "https://api.github.com/meta"


class DeployKeyError(Exception):
    pass


def repo_git() -> str:
    return os.getenv("QION_REPO_GIT") or REPO_PADRAO


def url_git_ssh(repo: str) -> str:
    return f"git@github.com:{repo}.git"


def gerar_par_chave(comentario: str) -> tuple[str, str]:
    chave = Ed25519PrivateKey.generate()
    privada = chave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()
    ).decode()
    publica = chave.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    return privada, f"{publica.decode()} {comentario}"


def known_hosts_github(cliente_http) -> str:
    try:
        resp = cliente_http.get(_GITHUB_META_URL, timeout=30)
        resp.raise_for_status()
        chaves = resp.json().get("ssh_keys") or []
    except httpx.HTTPError as exc:
        raise DeployKeyError(f"Falha ao consultar {_GITHUB_META_URL}: {exc}") from exc
    if not chaves:
        raise DeployKeyError(f"{_GITHUB_META_URL} não devolveu nenhuma chave em ssh_keys.")
    return "\n".join(f"github.com {chave}" for chave in chaves)


def registrar_deploy_key(repo: str, titulo: str, publica: str) -> int:
    corpo = json.dumps({"title": titulo, "key": publica, "read_only": True})
    _log.info("gh api -X POST repos/%s/keys (deploy key '%s', somente-leitura)", repo, titulo)
    resultado = subprocess.run(
        ["gh", "api", "-X", "POST", f"repos/{repo}/keys", "--input", "-"],
        input=corpo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if resultado.returncode != 0:
        # O gh pode ecoar o corpo enviado no erro; a chave nunca vai para log nem exceção.
        erro = resultado.stderr.strip()
        for trecho in (publica, *publica.split()):
            erro = erro.replace(trecho, "<chave>")
        raise DeployKeyError(f"gh api falhou ao registrar a deploy key '{titulo}' em {repo}: {erro}")
    return int(json.loads(resultado.stdout)["id"])


def remover_deploy_key(repo: str, key_id: int) -> bool:
    resultado = subprocess.run(
        ["gh", "api", "-X", "DELETE", f"repos/{repo}/keys/{key_id}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if resultado.returncode != 0:
        _log.warning(
            "Não foi possível remover a deploy key %s de %s (%s); revogue manualmente.",
            key_id,
            repo,
            resultado.stderr.strip(),
        )
        return False
    _log.info("Deploy key %s removida de %s.", key_id, repo)
    return True


def listar_deploy_keys(repo: str, por_pagina: int = 100) -> list[dict]:
    chaves: list[dict] = []
    pagina = 1
    while True:
        resultado = subprocess.run(
            ["gh", "api", f"repos/{repo}/keys?per_page={por_pagina}&page={pagina}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if resultado.returncode != 0:
            raise DeployKeyError(f"gh api falhou ao listar as deploy keys de {repo}: {resultado.stderr.strip()}")
        lote = json.loads(resultado.stdout)
        chaves.extend({"id": int(item["id"]), "title": item.get("title") or ""} for item in lote)
        if len(lote) < por_pagina:
            return chaves
        pagina += 1


def substituir_multilinha(conteudo: str, marcador: str, valor: str) -> str:
    # Valor multilinha dentro de bloco literal YAML (`content: |`): cada linha herda o recuo do marcador.
    def _indentar(m: re.Match) -> str:
        return m.group(1) + ("\n" + m.group(1)).join(valor.splitlines())

    return re.sub(rf"^([ \t]*){re.escape(marcador)}", _indentar, conteudo, flags=re.MULTILINE)
