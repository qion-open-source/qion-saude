"""
QiON — Certificado Origin CA da Cloudflare, emitido por cliente (não mais um wildcard
compartilhado — decisão de Augusto, 28/09/2026, item 19.32, isolamento total entre clientes).
A chave privada nasce em memória e vai direto para o cloud-init da instância daquele cliente; nunca
grava PEM/chave em disco. CLI mínima para revogar no offboarding e para conferir a configuração da
Cloudflare antes da 1ª instância de produção (só leitura; nunca imprime o token):

Uso:
  python deploy/origin_ca_cloudflare.py revogar --cert-id <id>
  python deploy/origin_ca_cloudflare.py verificar   (token, fallback origin, leitura de DNS e certificados)

Autenticação confirmada na documentação oficial (developers.cloudflare.com/api/resources/
origin_ca_certificates, 28/09/2026): o endpoint aceita API Token com escopo Zone/SSL and
Certificates/Edit — o mesmo já usado por CF_API_TOKEN — mesmo com a Origin CA Key (X-Auth-User-
Service-Key) descontinuada em 30/09/2026.
"""

from __future__ import annotations

import argparse
import datetime
import logging
import sys
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import provisionamento_comum  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("origin_ca_cloudflare")

_CF_API_BASE = "https://api.cloudflare.com/client/v4"
_VALIDADE_DIAS_PADRAO = 5475
_FALLBACK_ORIGIN_ESPERADO = "gateway.qion.site"
_POR_PAGINA = 50
_MAX_PAGINAS = 20


class OriginCaError(Exception):
    pass


def hostname_interno(slug: str) -> str:
    return f"{slug}.origins.qion.site"


def gerar_chave_e_csr(hostname: str) -> tuple[str, str]:
    chave = ec.generate_private_key(ec.SECP256R1())
    chave_pem = chave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)]))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False)
        .sign(chave, hashes.SHA256())
    )
    csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode()
    return chave_pem, csr_pem


def emitir_certificado(
    cf_token: str, hostname: str, csr_pem: str, validade_dias: int = _VALIDADE_DIAS_PADRAO
) -> tuple[str, str]:
    resp = httpx.post(
        f"{_CF_API_BASE}/certificates",
        headers={"Authorization": f"Bearer {cf_token}"},
        json={
            "hostnames": [hostname],
            "csr": csr_pem,
            "request_type": "origin-ecc",
            "requested_validity": validade_dias,
        },
        timeout=30,
    )
    dados = resp.json()
    if resp.status_code >= 400 or not dados.get("success"):
        raise OriginCaError(
            f"Falha ao emitir certificado Origin CA para {hostname} (status {resp.status_code}): {dados.get('errors')}"
        )
    resultado = dados["result"]
    return resultado["id"], resultado["certificate"]


def revogar_certificado(cf_token: str, cert_id: str) -> bool:
    try:
        resp = httpx.delete(
            f"{_CF_API_BASE}/certificates/{cert_id}", headers={"Authorization": f"Bearer {cf_token}"}, timeout=30
        )
    except httpx.HTTPError as exc:
        _log.warning("Revogação do certificado %s falhou (%s).", cert_id, type(exc).__name__)
        return False
    try:
        dados = resp.json()
    except ValueError:
        return False
    return resp.status_code < 400 and bool(dados.get("success"))


def consultar(cf_token: str, caminho: str, params: dict | None = None) -> tuple[int, dict]:
    try:
        resp = httpx.get(
            f"{_CF_API_BASE}{caminho}", headers={"Authorization": f"Bearer {cf_token}"}, params=params, timeout=30
        )
    except httpx.HTTPError as exc:
        return 0, {"errors": [type(exc).__name__]}
    try:
        dados = resp.json()
    except ValueError:
        dados = {}
    return resp.status_code, dados if isinstance(dados, dict) else {}


def descrever_falha(status: int, dados: dict) -> str:
    erros = dados.get("errors") or []
    return f"HTTP {status}: {erros[0] if erros else 'sem detalhe'}"


def listar_paginado(
    cf_token: str, caminho: str, params: dict, por_pagina: int = _POR_PAGINA, max_paginas: int = _MAX_PAGINAS
) -> tuple[list[dict], str | None]:
    itens: list[dict] = []
    pagina, total = 1, 1
    while pagina <= min(total, max_paginas):
        consulta = {**params, "page": pagina, "per_page": por_pagina}
        status, dados = consultar(cf_token, caminho, consulta)
        if status != 200 or not dados.get("success", True):
            return itens, descrever_falha(status, dados)
        itens.extend(dados.get("result") or [])
        total = int((dados.get("result_info") or {}).get("total_pages") or 1)
        pagina += 1
    return itens, None


def verificar_configuracao(cf_token: str, zone_id: str) -> dict[str, dict]:
    resultados: dict[str, dict] = {}

    status, dados = consultar(cf_token, "/user/tokens/verify")
    estado = (dados.get("result") or {}).get("status")
    resultados["token_ativo"] = {
        "ok": status == 200 and estado == "active",
        "obtido": estado if status == 200 else descrever_falha(status, dados),
    }

    status, dados = consultar(cf_token, f"/zones/{zone_id}/custom_hostnames/fallback_origin")
    fallback = dados.get("result") or {}
    resultados["fallback_origin"] = {
        "ok": status == 200
        and fallback.get("origin") == _FALLBACK_ORIGIN_ESPERADO
        and fallback.get("status") == "active",
        "obtido": (
            f"{fallback.get('origin')} ({fallback.get('status')})" if status == 200 else descrever_falha(status, dados)
        ),
    }

    # Leitura de DNS: o provisionador cria o registro A da origem (item 19.36), que exige Zone → DNS → Edit;
    # só a leitura é conferível sem criar nada.
    status, dados = consultar(cf_token, f"/zones/{zone_id}/dns_records", {"per_page": 1})
    resultados["permissao_dns"] = {
        "ok": status == 200 and bool(dados.get("success")),
        "obtido": "leitura OK" if status == 200 else descrever_falha(status, dados),
    }

    certificados, falha = listar_paginado(cf_token, "/certificates", {"zone_id": zone_id})
    ativos = [item for item in certificados if not item.get("revoked_at")]
    wildcard = [item for item in ativos if any(h.startswith("*.") for h in item.get("hostnames") or [])]
    resultados["sem_wildcard_origem"] = {
        "ok": falha is None and not wildcard,
        "obtido": falha or f"{len(ativos)} ativo(s), {len(wildcard)} wildcard",
    }
    return resultados


def gerar_autoassinado(hostname: str, validade_dias: int = 1) -> tuple[str, str]:
    chave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)])
    agora = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora)
        .not_valid_after(agora + datetime.timedelta(days=validade_dias))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False)
        .sign(chave, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    chave_pem = chave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return cert_pem, chave_pem


def main() -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(description="Certificado Origin CA da Cloudflare, por cliente.")
    sub = parser.add_subparsers(dest="comando", required=True)
    p_revogar = sub.add_parser("revogar", help="Revoga um certificado Origin CA (offboarding)")
    p_revogar.add_argument("--cert-id", required=True)
    sub.add_parser("verificar", help="Confere token, Cloudflare for SaaS e certificados de origem (só leitura)")
    args = parser.parse_args()

    try:
        cf = contas_provedor.carregar_cloudflare()
    except contas_provedor.ContaError as exc:
        _log.error(str(exc))
        return 1

    if args.comando == "revogar":
        if not revogar_certificado(cf["CF_API_TOKEN"], args.cert_id):
            _log.error("Falha ao revogar o certificado %s.", args.cert_id)
            return 1
        _log.info("Certificado %s revogado.", args.cert_id)
        return 0
    if args.comando == "verificar":
        resultados = verificar_configuracao(cf["CF_API_TOKEN"], cf["CF_ZONE_ID"])
        for nome, item in resultados.items():
            print(f"{'OK' if item['ok'] else 'FALHA'}  {nome}: {item['obtido']}")
        return 0 if all(item["ok"] for item in resultados.values()) else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
