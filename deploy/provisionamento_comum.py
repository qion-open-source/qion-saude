"""
QiON — Peças comuns aos provisionadores de cliente (deploy/provisionar_cliente.py, DigitalOcean, e
deploy/provisionar_cliente_vultr.py, Vultr) e à prova automatizada (deploy/prova_provisionamento_vultr.py):
geração do cloud-init em memória, Custom Hostname da Cloudflare for SaaS, preparação do console e o
desfazer dos recursos criados quando o provisionamento falha (item 19.33 do backlog).

O cloud-init gerado carrega a chave privada do Origin CA, a deploy key privada e o QUION_ADMIN_SECRET:
gerar_cloud_init devolve o texto e nunca grava arquivo.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_key_github  # noqa: E402

_DEPLOY_DIR = Path(__file__).resolve().parent
_CLOUD_INIT_TEMPLATE = _DEPLOY_DIR / "cloud-init-cliente.yaml.tmpl"
_PREPARAR_BASE_SCRIPT = _DEPLOY_DIR / "preparar-base-cliente.sh"

_CF_API_BASE = "https://api.cloudflare.com/client/v4"
FALLBACK_ORIGIN = "gateway.qion.site"
HTTP_ACESSO_OK = (200, 301, 302, 303, 307, 308)


class ProvisionamentoError(Exception):
    pass


def preparar_console() -> None:
    for fluxo in (sys.stdout, sys.stderr):
        if fluxo.encoding and fluxo.encoding.lower() != "utf-8":
            fluxo.reconfigure(encoding="utf-8", errors="replace")


def gerar_cloud_init(
    slug: str,
    release_tag: str,
    contato_email: str,
    admin_secret: str,
    wapp_fernet_key: str,
    dominio: str,
    repo_git_url: str,
    deploy_key_privada: str,
    github_known_hosts: str,
    origin_cert_pem: str,
    origin_key_pem: str,
    *,
    primeiro_acesso_hash: str,
) -> str:
    if not _CLOUD_INIT_TEMPLATE.exists():
        raise ProvisionamentoError(f"Template não encontrado: {_CLOUD_INIT_TEMPLATE}")
    if not _PREPARAR_BASE_SCRIPT.exists():
        raise ProvisionamentoError(f"Script de base não encontrado: {_PREPARAR_BASE_SCRIPT}")
    if not re.fullmatch(r"[0-9a-f]{64}", primeiro_acesso_hash):
        raise ProvisionamentoError("Hash do código de primeiro acesso inválido (esperado SHA-256 em hexadecimal).")

    conteudo = _CLOUD_INIT_TEMPLATE.read_text(encoding="utf-8")
    substituicoes = {
        "__SLUG__": slug,
        "__RELEASE_TAG__": release_tag,
        "__CONTACT_EMAIL__": contato_email,
        "__ADMIN_SECRET__": admin_secret,
        "__PRIMEIRO_ACESSO_HASH__": primeiro_acesso_hash,
        "__WAPP_FERNET_KEY__": wapp_fernet_key,
        "__DOMINIO_INTERNO__": f"{slug}.origins.qion.site",
        "__DOMINIO_PUBLICO__": dominio,
        "__REPO_GIT_URL__": repo_git_url,
    }
    for chave, valor in substituicoes.items():
        conteudo = conteudo.replace(chave, valor)
    conteudo = deploy_key_github.substituir_multilinha(conteudo, "__DEPLOY_KEY_PRIVADA__", deploy_key_privada)
    conteudo = deploy_key_github.substituir_multilinha(conteudo, "__GITHUB_KNOWN_HOSTS__", github_known_hosts)
    conteudo = deploy_key_github.substituir_multilinha(
        conteudo, "__PREPARAR_BASE__", _PREPARAR_BASE_SCRIPT.read_text(encoding="utf-8")
    )
    conteudo = deploy_key_github.substituir_multilinha(conteudo, "__ORIGIN_CA_CERT__", origin_cert_pem)
    conteudo = deploy_key_github.substituir_multilinha(conteudo, "__ORIGIN_CA_KEY__", origin_key_pem)

    marcadores_restantes = [linha for linha in conteudo.splitlines() if "__" in linha and _parece_marcador(linha)]
    if marcadores_restantes:
        raise ProvisionamentoError(f"Marcador não substituído no cloud-init gerado: {marcadores_restantes[0]!r}")
    return conteudo


def _parece_marcador(linha: str) -> bool:
    return bool(re.search(r"__[A-Z_]+__", linha))


def _cf_get(cf_token: str, caminho: str, params: dict | None = None) -> dict:
    resp = httpx.get(
        f"{_CF_API_BASE}{caminho}", headers={"Authorization": f"Bearer {cf_token}"}, params=params, timeout=30
    )
    dados = resp.json()
    if resp.status_code >= 400 or not dados.get("success"):
        raise ProvisionamentoError(
            f"Cloudflare GET {caminho} falhou (status {resp.status_code}): {dados.get('errors')}"
        )
    return dados


def _cf_delete(cf_token: str, caminho: str) -> bool:
    resp = httpx.delete(f"{_CF_API_BASE}{caminho}", headers={"Authorization": f"Bearer {cf_token}"}, timeout=30)
    try:
        dados = resp.json()
    except ValueError:
        return False
    return resp.status_code < 400 and bool(dados.get("success"))


def custom_hostname_existe(cf_token: str, zone_id: str, dominio: str) -> bool:
    dados = _cf_get(cf_token, f"/zones/{zone_id}/custom_hostnames", {"hostname": dominio})
    return bool(dados.get("result"))


def registro_dns_existe(cf_token: str, zone_id: str, nome: str) -> bool:
    dados = _cf_get(cf_token, f"/zones/{zone_id}/dns_records", {"name": nome})
    return bool(dados.get("result"))


def listar_custom_hostnames(cf_token: str, zone_id: str, dominio: str) -> list[dict]:
    dados = _cf_get(cf_token, f"/zones/{zone_id}/custom_hostnames", {"hostname": dominio})
    return [item for item in dados.get("result") or [] if item.get("hostname") == dominio]


def listar_registros_dns(cf_token: str, zone_id: str, nome: str) -> list[dict]:
    dados = _cf_get(cf_token, f"/zones/{zone_id}/dns_records", {"name": nome})
    return [item for item in dados.get("result") or [] if item.get("name") == nome]


def criar_registro_origem(cf_token: str, zone_id: str, nome: str, ip: str) -> str:
    # A Cloudflare só aceita hostname (registro A/AAAA/CNAME com proxy) como custom_origin_server, nunca IP.
    resp = httpx.post(
        f"{_CF_API_BASE}/zones/{zone_id}/dns_records",
        headers={"Authorization": f"Bearer {cf_token}"},
        json={"type": "A", "name": nome, "content": ip, "proxied": True, "ttl": 1, "comment": "origem QiON"},
        timeout=30,
    )
    dados = resp.json()
    if resp.status_code >= 400 or not dados.get("success"):
        raise ProvisionamentoError(f"Falha ao criar o registro DNS {nome}: {dados.get('errors')}")
    return dados["result"]["id"]


def remover_registro_dns(cf_token: str, zone_id: str, registro_id: str) -> bool:
    return _cf_delete(cf_token, f"/zones/{zone_id}/dns_records/{registro_id}")


def cadastrar_custom_hostname(cf_token: str, zone_id: str, dominio: str, origem: str) -> str:
    # Sem custom_origin_sni (SNI rewrite é Enterprise, erro 1456): o SNI já é o custom_origin_server.
    resp = httpx.post(
        f"{_CF_API_BASE}/zones/{zone_id}/custom_hostnames",
        headers={"Authorization": f"Bearer {cf_token}"},
        json={
            "hostname": dominio,
            "ssl": {"method": "http", "type": "dv"},
            "custom_origin_server": origem,
        },
        timeout=30,
    )
    dados = resp.json()
    if resp.status_code >= 400 or not dados.get("success"):
        raise ProvisionamentoError(f"Falha ao cadastrar Custom Hostname: {dados.get('errors')}")
    return dados["result"]["id"]


def remover_custom_hostname(cf_token: str, zone_id: str, hostname_id: str) -> bool:
    return _cf_delete(cf_token, f"/zones/{zone_id}/custom_hostnames/{hostname_id}")


def checar_cloudflare_livre(cf_token: str, zone_id: str, dominio: str, origem: str) -> dict[str, bool]:
    return {
        "custom_hostname_livre": not custom_hostname_existe(cf_token, zone_id, dominio),
        "registro_origem_livre": not registro_dns_existe(cf_token, zone_id, origem),
    }


def ligar_cloudflare(
    cf_token: str, zone_id: str, dominio: str, origem: str, ip: str, desfazer: Desfazer, log: logging.Logger
) -> str:
    log.info("Criando o registro A %s -> instância (com proxy)...", origem)
    registro_id = criar_registro_origem(cf_token, zone_id, origem, ip)
    desfazer.registrar(
        f"registro DNS id={registro_id} ({origem})", lambda: remover_registro_dns(cf_token, zone_id, registro_id)
    )
    log.info("Cadastrando Custom Hostname %s -> origem %s...", dominio, origem)
    hostname_id = cadastrar_custom_hostname(cf_token, zone_id, dominio, origem)
    desfazer.registrar(
        f"custom hostname id={hostname_id} ({dominio})",
        lambda: remover_custom_hostname(cf_token, zone_id, hostname_id),
    )
    return hostname_id


def buscar_custom_hostname_id(cf_token: str, zone_id: str, dominio: str) -> str:
    resp = httpx.get(
        f"{_CF_API_BASE}/zones/{zone_id}/custom_hostnames",
        headers={"Authorization": f"Bearer {cf_token}"},
        params={"hostname": dominio},
        timeout=30,
    )
    dados = resp.json()
    resultados = dados.get("result") or []
    if not resultados:
        raise ProvisionamentoError(f"Nenhum Custom Hostname encontrado para {dominio}.")
    return resultados[0]["id"]


def poll_status(
    cf_token: str,
    zone_id: str,
    hostname_id: str,
    log: logging.Logger,
    tentativas: int = 30,
    intervalo_s: int = 20,
    dormir: Callable[[float], None] = time.sleep,
) -> str:
    status = "desconhecido"
    for i in range(tentativas):
        resp = httpx.get(
            f"{_CF_API_BASE}/zones/{zone_id}/custom_hostnames/{hostname_id}",
            headers={"Authorization": f"Bearer {cf_token}"},
            timeout=30,
        )
        dados = resp.json()["result"]
        status = dados.get("ssl", {}).get("status", "desconhecido")
        log.info("Tentativa %d/%d — ssl.status=%s", i + 1, tentativas, status)
        if status == "active":
            return status
        dormir(intervalo_s)
    return status


def verificar_acesso_externo(
    dominio: str,
    log: logging.Logger,
    tentativas: int = 40,
    intervalo_s: int = 15,
    dormir: Callable[[float], None] = time.sleep,
) -> int | None:
    codigo = None
    for i in range(tentativas):
        try:
            codigo = httpx.get(f"https://{dominio}/", follow_redirects=False, timeout=20).status_code
        except httpx.HTTPError as exc:
            codigo = None
            nome_erro = type(exc).__name__
            log.info("Acesso externo %d/%d — https://%s/ sem resposta (%s)", i + 1, tentativas, dominio, nome_erro)
        else:
            log.info("Acesso externo %d/%d — https://%s/ HTTP %s", i + 1, tentativas, dominio, codigo)
            if codigo in HTTP_ACESSO_OK:
                return codigo
        if i + 1 < tentativas:
            dormir(intervalo_s)
    return codigo


class Desfazer:
    def __init__(self, log: logging.Logger) -> None:
        self._log = log
        self._passos: list[tuple[str, Callable[[], bool]]] = []

    def registrar(self, recurso: str, acao: Callable[[], bool]) -> None:
        self._passos.append((recurso, acao))

    def executar(self) -> list[str]:
        orfaos: list[str] = []
        while self._passos:
            recurso, acao = self._passos.pop()
            try:
                ok = bool(acao())
            except Exception as exc:
                ok = False
                self._log.error("Falha ao desfazer %s: %s", recurso, type(exc).__name__)
            if not ok:
                orfaos.append(recurso)
                self._log.warning("RECURSO ÓRFÃO: %s — remover ou revogar manualmente.", recurso)
        return orfaos
