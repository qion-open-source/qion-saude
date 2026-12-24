#!/usr/bin/env python3
"""
Checagem consultiva de frescor da lista de faixas de IP da Cloudflare usada no Nginx.

Busca ao vivo `cloudflare.com/ips-v4` e `cloudflare.com/ips-v6` (fonte oficial, texto
simples, sem autenticação) e compara contra as faixas `set_real_ip_from` declaradas em
deploy/nginx-http.conf e deploy/cloud-init-cliente.yaml.tmpl. Diferente do script de
frescor da Graph API do WhatsApp, aqui a fonte de verdade é barata e confiável de
consultar a cada execução, então não há metadado de data nem limiar por meses — o diff é
sempre feito ao vivo.

As faixas de deploy/nginx-http.conf também alimentam o firewall das instâncias de cliente
(deploy/configurar-firewall-cliente.sh libera a 443 só para elas): lista desatualizada aqui
também bloqueia a borda da Cloudflare na origem (522).

Uso:
    python scripts/check_cloudflare_ips_freshness.py

Este script é sempre `exit 0` — é consultivo, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit (faz chamada de
rede, proibida nos dois por design); é chamado apenas pelo protocolo de release
(docs/prompt_governanca_versao.md, Passo 8.2) e pela tarefa agendada trimestral (fora
deste repositório).
"""

from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent

_URLS = ["https://www.cloudflare.com/ips-v4", "https://www.cloudflare.com/ips-v6"]
_TIMEOUT_SEGUNDOS = 5

_ARQUIVO_CLASSICO = REPO / "deploy" / "nginx-http.conf"
_ARQUIVO_MULTICLIENTE = REPO / "deploy" / "cloud-init-cliente.yaml.tmpl"

_RE_FAIXA = re.compile(r"set_real_ip_from\s+([0-9a-fA-F:./]+);")


def _buscar_faixas_oficiais() -> set[str] | None:
    faixas: set[str] = set()
    for url in _URLS:
        try:
            # User-Agent explícito: a Cloudflare responde 403 ao User-Agent padrão do urllib.
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=_TIMEOUT_SEGUNDOS) as resp:
                texto = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError):
            return None
        faixas.update(linha.strip() for linha in texto.splitlines() if linha.strip())
    return faixas


def _extrair_faixas_locais(caminho: Path) -> set[str]:
    texto = caminho.read_text(encoding="utf-8")
    return set(_RE_FAIXA.findall(texto))


def main() -> int:
    print("[cloudflare-ips-freshness] Verificando faixas set_real_ip_from contra cloudflare.com/ips-v4 e ips-v6...")

    oficiais = _buscar_faixas_oficiais()
    if oficiais is None:
        print(
            "[cloudflare-ips-freshness] AVISO: verificação ao vivo indisponível nesta "
            "execução (sem rede ou timeout) — tentar novamente depois."
        )
        return 0

    classico = _extrair_faixas_locais(_ARQUIVO_CLASSICO)
    multicliente = _extrair_faixas_locais(_ARQUIVO_MULTICLIENTE)

    if oficiais == classico == multicliente:
        print(
            f"[cloudflare-ips-freshness] OK: {len(oficiais)} faixa(s) idênticas entre a fonte "
            "oficial e os dois arquivos do repositório."
        )
        return 0

    print("[cloudflare-ips-freshness] AVISO: divergência encontrada.")

    faltando_classico = oficiais - classico
    obsoletas_classico = classico - oficiais
    if faltando_classico:
        print(f"[cloudflare-ips-freshness]   nginx-http.conf — faixas oficiais ausentes: {sorted(faltando_classico)}")
    if obsoletas_classico:
        print(
            f"[cloudflare-ips-freshness]   nginx-http.conf — faixas locais que a Cloudflare não "
            f"lista mais: {sorted(obsoletas_classico)}"
        )

    faltando_multi = oficiais - multicliente
    obsoletas_multi = multicliente - oficiais
    if faltando_multi:
        print(
            f"[cloudflare-ips-freshness]   cloud-init-cliente.yaml.tmpl — faixas oficiais "
            f"ausentes: {sorted(faltando_multi)}"
        )
    if obsoletas_multi:
        print(
            f"[cloudflare-ips-freshness]   cloud-init-cliente.yaml.tmpl — faixas locais que a "
            f"Cloudflare não lista mais: {sorted(obsoletas_multi)}"
        )

    if classico != multicliente:
        print(
            f"[cloudflare-ips-freshness]   divergência entre os dois arquivos do repositório "
            f"entre si: {sorted(classico ^ multicliente)}"
        )

    print(
        "[cloudflare-ips-freshness] Gerar um novo prompt de correção seguindo o modelo de "
        "docs/prompt_nginx_realip_hsts_cloudflare.md — este script é só leitura, não corrige os arquivos."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
