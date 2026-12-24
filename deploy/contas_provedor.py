"""
QiON — Leitura do cofre de operação por conta de cliente (qion-operacao, sops+age).

Cada cliente do QiON tem a própria conta no provedor de nuvem (Vultr/DigitalOcean); as credenciais
ficam cifradas em `contas/.env.<conta>.enc` no repositório privado `qion-operacao`, clonado ao lado
de `qion` (ou apontado por QION_OPERACAO_DIR). Este módulo só decifra em memória — nunca grava valor
em claro em disco, log ou saída. Ver docs/runbook_gestao_segredos.md.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_PROJ_PARENT = Path(__file__).resolve().parent.parent.parent
_NOME_CONTA_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_CHAVE_POR_PROVEDOR = {"vultr": "VULTR_API_KEY", "digitalocean": "DIGITALOCEAN_TOKEN"}


class ContaError(Exception):
    pass


def diretorio_operacao() -> Path:
    valor = os.getenv("QION_OPERACAO_DIR")
    caminho = Path(valor) if valor else _PROJ_PARENT / "qion-operacao"
    if not caminho.is_dir():
        raise ContaError(
            f"Diretório do cofre de operação não encontrado ({caminho}). "
            "Clone o repositório privado qion-operacao ao lado de qion, ou defina QION_OPERACAO_DIR."
        )
    return caminho


def validar_nome_conta(conta: str) -> None:
    if not _NOME_CONTA_RE.match(conta):
        raise ContaError(f"Nome de conta inválido: {conta!r} (esperado: {_NOME_CONTA_RE.pattern}).")


def caminho_conta(conta: str) -> Path:
    validar_nome_conta(conta)
    return diretorio_operacao() / "contas" / f".env.{conta}.enc"


def listar_contas() -> list[str]:
    dir_contas = diretorio_operacao() / "contas"
    if not dir_contas.is_dir():
        return []
    nomes = [caminho.name[len(".env.") : -len(".enc")] for caminho in dir_contas.glob(".env.*.enc")]
    return sorted(nomes)


def ler_cofre(caminho: Path) -> dict[str, str]:
    env = dict(os.environ)
    if "SOPS_AGE_KEY_FILE" not in env:
        chave_padrao = Path.home() / ".age" / "qion-env.key"
        if chave_padrao.is_file():
            env["SOPS_AGE_KEY_FILE"] = str(chave_padrao)
    resultado = subprocess.run(
        ["sops", "decrypt", "--input-type", "dotenv", "--output-type", "dotenv", str(caminho)],
        capture_output=True,
        env=env,
    )
    if resultado.returncode != 0:
        erro = resultado.stderr.decode("utf-8", errors="replace").strip()
        raise ContaError(f"sops falhou ao decifrar {caminho.name}: {erro}")

    pares: dict[str, str] = {}
    for linha_bruta in resultado.stdout.split(b"\n"):
        linha = linha_bruta.strip(b" \t")
        if not linha or linha.startswith(b"#") or b"=" not in linha:
            continue
        chave_b, valor_b = linha.split(b"=", 1)
        chave = chave_b.decode("utf-8")
        if b"\r" in valor_b:
            raise ContaError(f"Valor de {chave} em {caminho.name} contém \\r (arquivo em CRLF) — regravar em LF.")
        pares[chave] = valor_b.decode("utf-8")
    return pares


def carregar_conta(conta: str) -> dict[str, str]:
    dados = ler_cofre(caminho_conta(conta))
    provedor = dados.get("PROVEDOR")
    if provedor not in _CHAVE_POR_PROVEDOR:
        raise ContaError(
            f"PROVEDOR ausente ou desconhecido no cofre da conta {conta} (esperado: {', '.join(_CHAVE_POR_PROVEDOR)})."
        )
    chave_nome = _CHAVE_POR_PROVEDOR[provedor]
    if not dados.get(chave_nome):
        raise ContaError(f"{chave_nome} ausente no cofre da conta {conta}.")
    return dados


def carregar_cloudflare() -> dict[str, str]:
    dados = ler_cofre(diretorio_operacao() / "plataforma" / ".env.cloudflare.enc")
    for nome in ("CF_API_TOKEN", "CF_ZONE_ID"):
        if not dados.get(nome):
            raise ContaError(f"{nome} ausente no cofre da Cloudflare.")
    return dados
