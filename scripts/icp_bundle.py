#!/usr/bin/env python3
"""
Utilitário ICP-Brasil: monta o bundle PEM da cadeia de confiança e valida variáveis de ambiente.

Uso:
  python scripts/icp_bundle.py build   [--from-dir DIR | --from-archive ZIP | --url URL]
                                        [--out PATH] [--skip-hash-check]
  python scripts/icp_bundle.py deploy  [--from-dir DIR | --from-archive ZIP | --url URL]
                                        [--out PATH] [--skip-hash-check]
  python scripts/icp_bundle.py validate

Só entram no bundle as raízes de _RAIZES_ICP e as ACs com assinatura conferida até uma delas (item 19.46 do
Backlog QiON). O ITI não publica as impressões digitais: as da lista foram calculadas dos .crt da página
"Repositório AC-Raiz" (acraiz.icpbrasil.gov.br/credenciadas/RAIZ/), baixados em 02/12/2026 com o certificado
do site conferido, e são as mesmas raízes do ACcompactado.zip do mesmo dia; a v10 confere também com a lista
do Microsoft Trusted Root Program. Raiz nova do ITI: docs/manual_configuracao.md, "Raízes aceitas no bundle".
"""

import argparse
import hashlib
import io
import logging
import os
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("icp_bundle")
# O httpx registra em INFO a URL de cada requisição, e a do heartbeat não pode ir para o log.
logging.getLogger("httpx").setLevel(logging.WARNING)

_PROJ_DIR = Path(__file__).parent.parent
if str(_PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(_PROJ_DIR))

# Domínios permitidos para download via --url (HTTPS obrigatório)
_ALLOWED_DOMAINS = frozenset({"acraiz.icpbrasil.gov.br"})
_ALLOWED_DOMAIN_SUFFIXES = (".gov.br",)

_RAIZES_ICP = {
    "caa53fc6091c6951887c976e378f6ef89aa6377c55d97b6475422b71ed7e9b17": "Autoridade Certificadora Raiz Brasileira v5",
    "3bdb9b509352f1d3d71c2bf64d9a38a4e6cebda27809d77f7ac476cbde6e314a": "Autoridade Certificadora Raiz Brasileira v6",
    "5657e70580eb678983f3ed7dfce091d84cae6549389a47fccda8d0e4dc2cf576": "Autoridade Certificadora Raiz Brasileira v7",
    "6e0bff069a26994c15de2c4888cc54af84882e5495b7fbf66be9ccffec7489f6": "Autoridade Certificadora Raiz Brasileira v10",
    "1406710058180fa4081aab3f246f1702429c552a11fa3143b84c88cb3ab8e5e7": "Autoridade Certificadora Raiz Brasileira v11",
    "d8478e37ce19c690cf657381e68fe600e4e1a042536830f06847e03e554c4b01": "Autoridade Certificadora Raiz Brasileira v12",
}

# Mesmo aviso do Healthchecks do deploy/backup.sh; a URL nunca vai para o log.
_HEARTBEAT_ARQUIVO = Path("/etc/qion/backup-heartbeat.url")


class ICPBundleError(Exception):
    """Erro de operação do utilitário — convertido em exit code pelos cmd_*."""


def _default_out() -> Path:
    env_path = os.getenv("QUION_ICP_TRUST_BUNDLE_PATH", "")
    return Path(env_path) if env_path else _PROJ_DIR / "data" / "icp_brasil_bundle.pem"


def _cert_subject(cert) -> str:
    try:
        from cryptography.x509.oid import NameOID

        return cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    except Exception:
        return f"serial={cert.serial_number}"


def _is_root(cert) -> bool:
    return cert.subject == cert.issuer


def _fingerprint_set(certs: list) -> frozenset:
    from cryptography.hazmat.primitives.serialization import Encoding

    return frozenset(hashlib.sha256(c.public_bytes(Encoding.DER)).hexdigest() for c in certs)


def _impressao(cert) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding

    return hashlib.sha256(cert.public_bytes(Encoding.DER)).hexdigest()


def _raiz_da_lista(cert) -> bool:
    return _impressao(cert) in _RAIZES_ICP


# Nomes comparados como na RFC 5280: a AC SAFEWEB CD V12 cita o emissor em PrintableString, e ele usa UTF8String
def _nome_normalizado(nome) -> tuple:
    return tuple((a.oid.dotted_string, " ".join(str(a.value).split()).casefold()) for a in nome)


def _assinado_por(cert, emissor) -> bool:
    from cryptography.hazmat.primitives.asymmetric import ec, ed448, ed25519, rsa

    if _nome_normalizado(cert.issuer) != _nome_normalizado(emissor.subject):
        return False
    try:
        chave = emissor.public_key()
        if isinstance(chave, ed25519.Ed25519PublicKey | ed448.Ed448PublicKey):
            chave.verify(cert.signature, cert.tbs_certificate_bytes)
        elif isinstance(chave, rsa.RSAPublicKey):
            chave.verify(
                cert.signature,
                cert.tbs_certificate_bytes,
                cert.signature_algorithm_parameters,
                cert.signature_hash_algorithm,
            )
        elif isinstance(chave, ec.EllipticCurvePublicKey):
            chave.verify(cert.signature, cert.tbs_certificate_bytes, cert.signature_algorithm_parameters)
        else:
            return False
    except Exception:
        return False
    return True


def _filtrar_pela_lista(certs: list) -> tuple[list, list[str]]:
    aceitos = [c for c in certs if _is_root(c) and _raiz_da_lista(c)]
    avisos = [
        f"raiz fora da lista descartada: {_cert_subject(c)} (sha256 {_impressao(c)})"
        for c in certs
        if _is_root(c) and not _raiz_da_lista(c)
    ]
    pendentes = [c for c in certs if not _is_root(c)]
    mudou = True
    while mudou:
        mudou = False
        for cert in list(pendentes):
            if any(_assinado_por(cert, emissor) for emissor in aceitos):
                aceitos.append(cert)
                pendentes.remove(cert)
                mudou = True
    if pendentes:
        nomes = ", ".join(_cert_subject(c) for c in pendentes[:5])
        avisos.append(f"{len(pendentes)} certificado(s) sem cadeia até uma raiz da lista descartado(s): {nomes}")
    impressoes = {_impressao(c) for c in aceitos}
    return [c for c in certs if _impressao(c) in impressoes], avisos


def _avisar_heartbeat(texto: str) -> None:
    import httpx

    arquivo = Path(os.getenv("QION_HEARTBEAT_ARQUIVO", "") or _HEARTBEAT_ARQUIVO)
    try:
        linhas = arquivo.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    url = linhas[0].strip() if linhas else ""
    if not url:
        return
    for _ in range(3):
        try:
            httpx.post(f"{url}/fail", content=texto[:2000].encode("utf-8"), timeout=10).raise_for_status()
            return
        except Exception:
            continue
    _log.warning("Ping do heartbeat falhou (aviso: %s)", texto[:200])


def _check_url_security(url: str) -> None:
    """HTTPS obrigatório + whitelist de domínio. Levanta ICPBundleError se rejeitado."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ICPBundleError(
            f"HTTPS obrigatório para download automático — URL rejeitada: {url}. "
            "Use --from-dir ou --from-archive para ambiente offline."
        )
    host = parsed.netloc.lower().split(":")[0]
    allowed = host in _ALLOWED_DOMAINS or any(host.endswith(suf) for suf in _ALLOWED_DOMAIN_SUFFIXES)
    if not allowed:
        raise ICPBundleError(
            f"Domínio não permitido: {host!r}. Apenas domínios *.gov.br são aceitos para download automático."
        )


def _httpx_get_gov(url: str, **kwargs):
    import httpx

    return httpx.get(url, **kwargs)


def _verify_zip_hash(zip_data: bytes, zip_url: str) -> None:
    """Verifica o SHA-512 do ZIP contra o hashsha512.txt do ITI (mesma origem); sem lista ou sem hash, falha."""
    dir_url = zip_url.rsplit("/", 1)[0] + "/"
    hash_url = urljoin(dir_url, "hashsha512.txt")
    zip_name = zip_url.rsplit("/", 1)[-1].lower()
    try:
        _check_url_security(hash_url)
        resp = _httpx_get_gov(hash_url, timeout=15, follow_redirects=False)
        resp.raise_for_status()
        expected = None
        for line in resp.text.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and zip_name in parts[-1].lower():
                expected = parts[0].strip().lower()
                break
        if not expected:
            raise ICPBundleError(
                f"Hash SHA-512 para '{zip_name}' não encontrado em {hash_url}. "
                "Use --skip-hash-check só para diagnóstico."
            )
        actual = hashlib.new("sha512", zip_data).hexdigest()
        if actual != expected:
            raise ICPBundleError(f"Integridade do ZIP falhou: SHA-512 esperado {expected[:16]}… obtido {actual[:16]}…")
        _log.info("Integridade verificada: SHA-512 OK.")
    except ICPBundleError:
        raise
    except Exception as exc:
        raise ICPBundleError(f"Verificação SHA-512 indisponível: {exc}") from exc


def _collect_from_dir(directory: Path) -> list[tuple[str, bytes]]:
    items = []
    for ext in ("*.crt", "*.cer", "*.pem"):
        for f in sorted(directory.rglob(ext)):
            items.append((str(f), f.read_bytes()))
    return items


def _collect_from_archive(archive: Path) -> list[tuple[str, bytes]]:
    items = []
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            if name.lower().endswith((".crt", ".cer", ".pem")):
                items.append((name, zf.read(name)))
    return items


def _collect_from_url(url: str, skip_hash_check: bool = False) -> list[tuple[str, bytes]]:
    """Baixa ZIP/PEM via HTTPS (domínio *.gov.br obrigatório); verifica hash SHA-512 do ZIP."""

    _check_url_security(url)
    _log.info("Baixando cadeia de: %s", url)

    # Segue redirects manualmente para verificar domínio de cada destino
    current_url = url
    resp = None
    for _ in range(5):
        _check_url_security(current_url)
        try:
            r = _httpx_get_gov(current_url, timeout=30, follow_redirects=False)
        except Exception as exc:
            raise ICPBundleError(
                f"Falha no download: {exc}. "
                "Baixe manualmente em https://www.gov.br/iti/ e use --from-dir ou --from-archive."
            ) from exc
        if r.is_redirect:
            loc = r.headers.get("location", "")
            if not loc.startswith(("http://", "https://")):
                base = urlparse(current_url)
                loc = f"{base.scheme}:{loc}" if loc.startswith("//") else f"{base.scheme}://{base.netloc}{loc}"
            current_url = loc
            continue
        try:
            r.raise_for_status()
        except Exception as exc:
            raise ICPBundleError(f"Servidor retornou erro: {exc}") from exc
        resp = r
        break
    else:
        raise ICPBundleError("Muitos redirecionamentos ao baixar a cadeia ICP-Brasil.")

    data = resp.content
    content_type = resp.headers.get("content-type", "")

    if "zip" in content_type or current_url.lower().endswith(".zip"):
        if not skip_hash_check:
            _verify_zip_hash(data, current_url)
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                return [
                    (name, zf.read(name)) for name in zf.namelist() if name.lower().endswith((".crt", ".cer", ".pem"))
                ]
        except Exception as exc:
            raise ICPBundleError(f"Falha ao processar ZIP: {exc}") from exc
    return [("download", data)]


def _extract_certs(items: list[tuple[str, bytes]]) -> list:
    """Extrai x509.Certificate de (nome, bytes); ignora inválidos com aviso."""
    from cryptography import x509

    certs = []
    for name, raw in items:
        if b"-----BEGIN CERTIFICATE-----" in raw:
            for block in re.findall(
                rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
                raw,
                re.DOTALL,
            ):
                try:
                    certs.append(x509.load_pem_x509_certificate(block))
                except Exception:
                    _log.warning("Bloco PEM inválido ignorado em: %s", name)
        else:
            try:
                certs.append(x509.load_der_x509_certificate(raw))
            except Exception:
                _log.warning("Certificado DER inválido ignorado: %s", name)
    return certs


def _get_source_items(args: argparse.Namespace) -> list[tuple[str, bytes]]:
    """Coleta itens brutos da fonte indicada nos args. Levanta ICPBundleError em falha."""
    if args.from_dir:
        d = Path(args.from_dir)
        if not d.is_dir():
            raise ICPBundleError(f"Diretório não encontrado: {args.from_dir}")
        return _collect_from_dir(d)
    if args.from_archive:
        a = Path(args.from_archive)
        if not a.exists():
            raise ICPBundleError(f"Arquivo não encontrado: {args.from_archive}")
        return _collect_from_archive(a)
    url = getattr(args, "url", None) or os.getenv("QUION_ICP_CHAIN_URL", "")
    if not url:
        raise ICPBundleError(
            "Nenhuma fonte especificada. Use --from-dir, --from-archive ou --url, "
            "ou defina QUION_ICP_CHAIN_URL. Baixe em https://www.gov.br/iti/"
        )
    return _collect_from_url(url, skip_hash_check=getattr(args, "skip_hash_check", False))


def _build_valid_certs(items: list[tuple[str, bytes]]) -> tuple:
    """Extrai, deduplica e filtra válidos. Levanta ICPBundleError se nenhum válido."""
    from cryptography.hazmat.primitives.serialization import Encoding

    now = datetime.now(tz=UTC)

    if not items:
        raise ICPBundleError("Nenhum arquivo de certificado encontrado na fonte.")

    all_certs = _extract_certs(items)
    if not all_certs:
        raise ICPBundleError("Nenhum certificado pôde ser carregado.")

    seen: dict[str, object] = {}
    for cert in all_certs:
        der = cert.public_bytes(Encoding.DER)
        fp = hashlib.sha256(der).hexdigest()
        seen.setdefault(fp, cert)

    valid_certs = []

    for cert in seen.values():
        not_after = cert.not_valid_after_utc
        if not_after < now:
            _log.warning(
                "Expirado, descartado: %s (venceu %s)",
                _cert_subject(cert),
                not_after.date().isoformat(),
            )
            continue
        valid_certs.append(cert)

    if not valid_certs:
        raise ICPBundleError("Nenhum certificado válido encontrado (todos expirados ou inválidos).")

    valid_certs, avisos = _filtrar_pela_lista(valid_certs)
    for aviso in avisos:
        _log.warning("%s", aviso)
    if not any(_is_root(c) for c in valid_certs):
        raise ICPBundleError("Nenhuma raiz da lista de raízes da ICP-Brasil (_RAIZES_ICP) na fonte.")
    roots = sum(1 for c in valid_certs if _is_root(c))
    intermediates = len(valid_certs) - roots
    min_valid_until = min(c.not_valid_after_utc for c in valid_certs)

    return valid_certs, roots, intermediates, min_valid_until, avisos


def cmd_build(args: argparse.Namespace) -> int:
    from cryptography.hazmat.primitives.serialization import Encoding

    try:
        items = _get_source_items(args)
        valid_certs, roots, intermediates, min_valid_until, _avisos = _build_valid_certs(items)
    except ICPBundleError as exc:
        _log.error("%s", exc)
        return 1

    out_path = Path(args.out) if args.out else _default_out()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"".join(c.public_bytes(Encoding.PEM) for c in valid_certs))

    _log.info(
        "Bundle gravado: %s | %d certificado(s) (%d raíz/raízes, %d intermediária(s)) | validade mínima: %s",
        out_path,
        len(valid_certs),
        roots,
        intermediates,
        min_valid_until.date().isoformat() if min_valid_until else "N/A",
    )
    return 0


def cmd_deploy(args: argparse.Namespace) -> int:
    from cryptography.hazmat.primitives.serialization import Encoding

    try:
        items = _get_source_items(args)
        valid_certs, roots, intermediates, min_valid_until, avisos = _build_valid_certs(items)
    except ICPBundleError as exc:
        _log.error("%s", exc)
        _avisar_heartbeat(f"ICP-Brasil: atualização da cadeia falhou: {exc}")
        return 1

    if avisos:
        _avisar_heartbeat("ICP-Brasil: " + "; ".join(avisos))
    out_path = Path(args.out) if args.out else _default_out()

    # Freshness: compara fingerprints — pula instalação se conjunto idêntico
    if out_path.exists():
        try:
            from cryptography import x509

            from app.services.icp_trust import carregar_certificados_pem

            existing_der = carregar_certificados_pem(out_path)
            if existing_der:
                existing_certs = [x509.load_der_x509_certificate(d) for d in existing_der]
                if _fingerprint_set(existing_certs) == _fingerprint_set(valid_certs):
                    _log.info("Bundle já atualizado (%d certificado(s)) — nada a fazer.", len(valid_certs))
                    return 0
        except Exception as exc:
            _log.warning("Freshness check falhou, prosseguindo com instalação: %s", exc)

    # Escrita atômica: .tmp → os.replace; backup anterior em .bak
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".tmp")
    bak_path = out_path.with_suffix(".bak")
    pem_data = b"".join(c.public_bytes(Encoding.PEM) for c in valid_certs)
    tmp_path.write_bytes(pem_data)

    if out_path.exists():
        if bak_path.exists():
            bak_path.unlink()
        out_path.rename(bak_path)

    os.replace(str(tmp_path), str(out_path))

    _log.info(
        "Bundle instalado: %s | %d certificado(s) (%d raíz/raízes, %d intermediária(s)) | validade mínima: %s",
        out_path,
        len(valid_certs),
        roots,
        intermediates,
        min_valid_until.date().isoformat() if min_valid_until else "N/A",
    )

    # Grava QUION_ICP_TRUST_BUNDLE_PATH no .env (idempotente via dotenv.set_key)
    env_path = _PROJ_DIR / ".env"
    env_path.touch(exist_ok=True)
    try:
        from dotenv import set_key

        set_key(str(env_path), "QUION_ICP_TRUST_BUNDLE_PATH", str(out_path))
        _log.info("QUION_ICP_TRUST_BUNDLE_PATH → %s", out_path)
    except Exception as exc:
        _log.warning("Não foi possível gravar QUION_ICP_TRUST_BUNDLE_PATH em .env: %s", exc)

    return 0


def cmd_validate(args: argparse.Namespace) -> int:  # noqa: ARG001
    errors = 0
    warnings_ = 0

    # 1. QUION_ICP_FERNET_KEY
    fernet_key = os.getenv("QUION_ICP_FERNET_KEY", "")
    if not fernet_key:
        _log.warning("QUION_ICP_FERNET_KEY: ausente (gerada automaticamente na 1ª importação de certificado)")
        warnings_ += 1
    else:
        try:
            from cryptography.fernet import Fernet

            Fernet(fernet_key.encode())
            _log.info("QUION_ICP_FERNET_KEY: OK")
        except Exception:
            _log.error("QUION_ICP_FERNET_KEY: INVÁLIDA (chave Fernet com formato incorreto)")
            errors += 1

    # 2. QUION_TSA_URL
    tsa_url = os.getenv("QUION_TSA_URL", "")
    if not tsa_url:
        _log.warning("QUION_TSA_URL: ausente (assinatura limitada a PAdES B-B)")
        warnings_ += 1
    else:
        parsed = urlparse(tsa_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            _log.error("QUION_TSA_URL: URL mal-formada: %s", tsa_url)
            errors += 1
        else:
            _log.info("QUION_TSA_URL: OK (%s)", tsa_url)
            try:
                import httpx

                httpx.get(tsa_url, timeout=3.0)
                _log.info("QUION_TSA_URL: conectividade OK")
            except Exception as exc:
                _log.warning("QUION_TSA_URL: probe de conectividade falhou (não fatal): %s", exc)
                warnings_ += 1

    # 3. QUION_ICP_TRUST_BUNDLE_PATH
    bundle_path = os.getenv("QUION_ICP_TRUST_BUNDLE_PATH", "")
    if not bundle_path:
        _log.warning("QUION_ICP_TRUST_BUNDLE_PATH: ausente (sem LTV; use 'deploy' para instalar o bundle)")
        warnings_ += 1
    else:
        bp = Path(bundle_path)
        if not bp.exists():
            _log.error("QUION_ICP_TRUST_BUNDLE_PATH: arquivo não encontrado: %s", bundle_path)
            errors += 1
        else:
            from app.services.icp_trust import carregar_certificados_pem

            certs_der = carregar_certificados_pem(bp)
            if not certs_der:
                _log.error("QUION_ICP_TRUST_BUNDLE_PATH: nenhum certificado no bundle: %s", bundle_path)
                errors += 1
            else:
                from cryptography import x509

                now = datetime.now(tz=UTC)
                expired_count = 0
                _aceitos, avisos = _filtrar_pela_lista([x509.load_der_x509_certificate(d) for d in certs_der])
                for aviso in avisos:
                    _log.error("QUION_ICP_TRUST_BUNDLE_PATH: %s", aviso)
                errors += 1 if avisos else 0
                for der in certs_der:
                    cert = x509.load_der_x509_certificate(der)
                    if cert.not_valid_after_utc < now:
                        _log.warning(
                            "QUION_ICP_TRUST_BUNDLE_PATH: certificado vencido: %s",
                            _cert_subject(cert),
                        )
                        expired_count += 1
                if expired_count:
                    warnings_ += expired_count
                _log.info(
                    "QUION_ICP_TRUST_BUNDLE_PATH: OK (%d certificado(s), %d vencido(s))",
                    len(certs_der),
                    expired_count,
                )

    if errors:
        _log.error("Validação: %d erro(s), %d aviso(s) — FALHA", errors, warnings_)
        return 1
    if warnings_:
        _log.warning("Validação: 0 erros, %d aviso(s) — OK com avisos", warnings_)
    else:
        _log.info("Validação: OK — todas as variáveis ICP configuradas e válidas")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Utilitário de bundle e validação ICP-Brasil")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def _add_source_args(p: argparse.ArgumentParser) -> None:
        src = p.add_mutually_exclusive_group()
        src.add_argument("--from-dir", metavar="DIR", help="Pasta com certificados DER/PEM")
        src.add_argument("--from-archive", metavar="ZIP", help="Arquivo ZIP com certificados")
        p.add_argument("--url", metavar="URL", help="URL do arquivo compactado (substitui QUION_ICP_CHAIN_URL)")
        p.add_argument("--out", metavar="PATH", help="Arquivo PEM de saída (default: data/icp_brasil_bundle.pem)")
        p.add_argument(
            "--skip-hash-check",
            action="store_true",
            dest="skip_hash_check",
            help="Pula verificação SHA-512 do ZIP (não recomendado em produção)",
        )

    _add_source_args(sub.add_parser("build", help="Monta o bundle PEM da cadeia ICP-Brasil"))
    _add_source_args(
        sub.add_parser(
            "deploy",
            help="Instala o bundle e atualiza QUION_ICP_TRUST_BUNDLE_PATH no .env",
        )
    )
    sub.add_parser("validate", help="Valida as variáveis de configuração ICP-Brasil")

    args = parser.parse_args()
    if args.cmd == "build":
        sys.exit(cmd_build(args))
    elif args.cmd == "deploy":
        sys.exit(cmd_deploy(args))
    else:
        sys.exit(cmd_validate(args))


if __name__ == "__main__":
    main()
