#!/usr/bin/env python3
"""
QiON — Inventário versionado de certificados (item 3.3 do painel Gestão de Certificados).

Mantém `inventario/certificados.json` no repositório privado qion-operacao: um arquivo NÃO secreto com cada
Origin CA vigente (hostname, cert_id, serial, vencimento, provedor/conta/instância) e cada Custom Hostname.
Os provisionadores e instalar_origin_ca.py gravam nele sozinhos; o offboarding revoga o cert_id daqui e
verificar_certificados.py --inventario cruza o arquivo com a API da Cloudflare. Sem IP, chave ou token.
Depois de qualquer alteração, commitar o qion-operacao.

Uso (só GET na Cloudflare; o arquivo padrão é <qion-operacao>/inventario/certificados.json):
  python deploy/inventario_certificados.py listar
  python deploy/inventario_certificados.py registrar-origin-ca --cert-id <id> --provedor {vultr,digitalocean} \
      --conta <conta> --instancia <id da instância> --nome-instancia <nome>
  python deploy/inventario_certificados.py registrar-custom-hostname --dominio <dominio>
  python deploy/inventario_certificados.py remover --hostname <slug>.origins.qion.site
--inventario CAMINHO (antes do subcomando) troca o arquivo.
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402

_CAMPOS_ORIGIN_CA = ("hostname", "cert_id", "serial", "expira_em", "provedor", "conta", "instancia", "nome_instancia")
_CAMPOS_CUSTOM = ("dominio", "id", "origem")
_PROVEDORES = ("vultr", "digitalocean")


class InventarioError(Exception):
    pass


def caminho_padrao() -> Path:
    return contas_provedor.diretorio_operacao() / "inventario" / "certificados.json"


def _vazio() -> dict:
    return {"versao": 1, "origin_ca": [], "custom_hostnames": []}


def _validar(dados: object) -> dict:
    if not isinstance(dados, dict) or dados.get("versao") != 1:
        raise InventarioError("Inventário inválido: versão ausente ou diferente de 1.")
    for lista, campos in (("origin_ca", _CAMPOS_ORIGIN_CA), ("custom_hostnames", _CAMPOS_CUSTOM)):
        entradas = dados.get(lista)
        if not isinstance(entradas, list):
            raise InventarioError(f"Inventário inválido: lista '{lista}' ausente.")
        for posicao, entrada in enumerate(entradas):
            faltando = [c for c in campos if not isinstance(entrada, dict) or not entrada.get(c)]
            if faltando:
                raise InventarioError(f"Inventário inválido: '{lista}'[{posicao}] sem {', '.join(faltando)}.")
    return dados


def carregar(caminho: Path, permitir_ausente: bool = False) -> dict:
    try:
        texto = Path(caminho).read_text(encoding="utf-8")
    except FileNotFoundError:
        if permitir_ausente:
            return _vazio()
        raise InventarioError(f"Inventário não encontrado: {caminho}") from None
    except OSError as exc:
        raise InventarioError(f"Inventário ilegível ({type(exc).__name__}): {caminho}") from exc
    try:
        dados = json.loads(texto)
    except ValueError as exc:
        raise InventarioError(f"Inventário com JSON inválido: {exc}") from exc
    return _validar(dados)


def gravar(caminho: Path, dados: dict) -> None:
    _validar(dados)
    ordenado = {
        "versao": 1,
        "origin_ca": sorted(dados["origin_ca"], key=lambda e: e["hostname"]),
        "custom_hostnames": sorted(dados["custom_hostnames"], key=lambda e: e["dominio"]),
    }
    conteudo = (json.dumps(ordenado, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, nome_tmp = tempfile.mkstemp(dir=caminho.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as arquivo:
            arquivo.write(conteudo)
        os.replace(nome_tmp, caminho)
    except BaseException:
        Path(nome_tmp).unlink(missing_ok=True)
        raise


def _serial_e_vencimento(cert_pem: str) -> tuple[str, str]:
    try:
        cert = x509.load_pem_x509_certificate(cert_pem.encode())
    except ValueError as exc:
        raise InventarioError("Certificado PEM inválido: não foi possível ler serial e vencimento.") from exc
    return format(cert.serial_number, "X"), cert.not_valid_after_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def entrada_origin_ca(
    hostname: str, cert_id: str, cert_pem: str, provedor: str, conta: str, instancia: str, nome_instancia: str
) -> dict:
    serial, expira_em = _serial_e_vencimento(cert_pem)
    return {
        "hostname": hostname,
        "cert_id": cert_id,
        "serial": serial,
        "expira_em": expira_em,
        "provedor": provedor,
        "conta": conta,
        "instancia": instancia,
        "nome_instancia": nome_instancia,
    }


def registrar_origin_ca(dados: dict, entrada: dict) -> None:
    dados["origin_ca"] = [e for e in dados["origin_ca"] if e["hostname"] != entrada["hostname"]] + [entrada]


def registrar_custom_hostname(dados: dict, dominio: str, hostname_id: str, origem: str) -> None:
    entrada = {"dominio": dominio, "id": hostname_id, "origem": origem}
    dados["custom_hostnames"] = [e for e in dados["custom_hostnames"] if e["dominio"] != dominio] + [entrada]


def atualizar_certificado(dados: dict, hostname: str, cert_id: str, cert_pem: str) -> bool:
    for entrada in dados["origin_ca"]:
        if entrada["hostname"] == hostname:
            entrada["cert_id"] = cert_id
            entrada["serial"], entrada["expira_em"] = _serial_e_vencimento(cert_pem)
            return True
    return False


def remover(dados: dict, hostname: str) -> bool:
    antes = len(dados["origin_ca"]) + len(dados["custom_hostnames"])
    dados["origin_ca"] = [e for e in dados["origin_ca"] if e["hostname"] != hostname]
    dados["custom_hostnames"] = [e for e in dados["custom_hostnames"] if e["origem"] != hostname]
    return len(dados["origin_ca"]) + len(dados["custom_hostnames"]) < antes


def registrar_provisionamento(
    hostname: str,
    cert_id: str,
    cert_pem: str,
    provedor: str,
    conta: str,
    instancia: str,
    nome_instancia: str,
    dominio: str,
    hostname_id: str,
) -> Path:
    caminho = caminho_padrao()
    dados = carregar(caminho, permitir_ausente=True)
    registrar_origin_ca(
        dados, entrada_origin_ca(hostname, cert_id, cert_pem, provedor, conta, instancia, nome_instancia)
    )
    registrar_custom_hostname(dados, dominio, hostname_id, hostname)
    gravar(caminho, dados)
    return caminho


def registrar_provisionamento_ou_avisar(
    hostname: str,
    cert_id: str,
    cert_pem: str,
    provedor: str,
    conta: str,
    instancia: str,
    nome_instancia: str,
    dominio: str,
    hostname_id: str,
) -> bool:
    try:
        caminho = registrar_provisionamento(
            hostname, cert_id, cert_pem, provedor, conta, instancia, nome_instancia, dominio, hostname_id
        )
    except (InventarioError, contas_provedor.ContaError, OSError) as exc:
        print(f"INVENTÁRIO NÃO ATUALIZADO ({exc}). Registre à mão, a partir do qion:")
        print(
            f"  python deploy/inventario_certificados.py registrar-origin-ca --cert-id {cert_id} --provedor {provedor} "
            f"--conta {conta} --instancia {instancia} --nome-instancia {nome_instancia}"
        )
        print(f"  python deploy/inventario_certificados.py registrar-custom-hostname --dominio {dominio}")
        return False
    print(f"Inventário de certificados atualizado: {caminho} (commitar no qion-operacao).")
    return True


def _listar(dados: dict) -> int:
    for e in dados["origin_ca"]:
        print(
            f"origin-ca  {e['hostname']}  cert_id {e['cert_id']}  serial {e['serial']}  vence {e['expira_em']}  "
            f"{e['provedor']}/{e['conta']}  {e['nome_instancia']} ({e['instancia']})"
        )
    for e in dados["custom_hostnames"]:
        print(f"custom-hostname  {e['dominio']}  id {e['id']}  origem {e['origem']}")
    return 0


def _registrar_origin_ca(args: argparse.Namespace, caminho: Path, cf: dict[str, str]) -> int:
    status, resposta = origin_ca_cloudflare.consultar(cf["CF_API_TOKEN"], f"/certificates/{args.cert_id}")
    if status != 200:
        print(f"Consulta do certificado falhou: {origin_ca_cloudflare.descrever_falha(status, resposta)}")
        return 1
    item = resposta.get("result") or {}
    hostnames = item.get("hostnames") or []
    if item.get("revoked_at") or len(hostnames) != 1:
        print("Certificado recusado: revogado ou sem exatamente um hostname.")
        return 1
    entrada = entrada_origin_ca(
        hostnames[0],
        args.cert_id,
        item.get("certificate") or "",
        args.provedor,
        args.conta,
        args.instancia,
        args.nome_instancia,
    )
    dados = carregar(caminho, permitir_ausente=True)
    registrar_origin_ca(dados, entrada)
    gravar(caminho, dados)
    print(f"Origin CA registrado: {entrada['hostname']} serial {entrada['serial']} vence {entrada['expira_em']}")
    return 0


def _registrar_custom_hostname(args: argparse.Namespace, caminho: Path, cf: dict[str, str]) -> int:
    status, resposta = origin_ca_cloudflare.consultar(
        cf["CF_API_TOKEN"], f"/zones/{cf['CF_ZONE_ID']}/custom_hostnames", {"hostname": args.dominio}
    )
    if status != 200:
        print(f"Consulta do Custom Hostname falhou: {origin_ca_cloudflare.descrever_falha(status, resposta)}")
        return 1
    itens = [i for i in resposta.get("result") or [] if i.get("hostname") == args.dominio]
    if not itens or not itens[0].get("id") or not itens[0].get("custom_origin_server"):
        print(f"Custom Hostname {args.dominio} não encontrado (ou sem origem) na Cloudflare.")
        return 1
    dados = carregar(caminho, permitir_ausente=True)
    registrar_custom_hostname(dados, args.dominio, itens[0]["id"], itens[0]["custom_origin_server"])
    gravar(caminho, dados)
    print(f"Custom Hostname registrado: {args.dominio} origem {itens[0]['custom_origin_server']}")
    return 0


def _remover(args: argparse.Namespace, caminho: Path) -> int:
    dados = carregar(caminho)
    if not remover(dados, args.hostname):
        print(f"Nada a remover para {args.hostname}.")
        return 1
    gravar(caminho, dados)
    print(f"Removido do inventário: {args.hostname} (e Custom Hostnames com essa origem).")
    return 0


def _montar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inventário versionado de certificados do QiON.")
    parser.add_argument("--inventario", type=Path)
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("listar")
    p_origin = sub.add_parser("registrar-origin-ca")
    p_origin.add_argument("--cert-id", required=True)
    p_origin.add_argument("--provedor", required=True, choices=_PROVEDORES)
    p_origin.add_argument("--conta", required=True)
    p_origin.add_argument("--instancia", required=True)
    p_origin.add_argument("--nome-instancia", required=True)
    p_custom = sub.add_parser("registrar-custom-hostname")
    p_custom.add_argument("--dominio", required=True)
    p_remover = sub.add_parser("remover")
    p_remover.add_argument("--hostname", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    provisionamento_comum.preparar_console()
    args = _montar_parser().parse_args(argv)
    try:
        caminho = args.inventario or caminho_padrao()
        if args.comando == "listar":
            return _listar(carregar(caminho))
        if args.comando == "remover":
            return _remover(args, caminho)
        cf = contas_provedor.carregar_cloudflare()
        if args.comando == "registrar-origin-ca":
            return _registrar_origin_ca(args, caminho, cf)
        return _registrar_custom_hostname(args, caminho, cf)
    except (contas_provedor.ContaError, InventarioError) as exc:
        print(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
