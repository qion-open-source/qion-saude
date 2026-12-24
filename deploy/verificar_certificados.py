"""Verificador de certificados TLS do QiON (item 4.2 do painel Gestão de Certificados).

Confere, pela API da Cloudflare e pela borda: (a) o vencimento de cada Origin CA ativo da zona, lido do
PEM; (b) o status e o SSL dos Custom Hostnames; (c) o TLS de borda de cada domínio público. Não lê o
certificado instalado no servidor (a origem só aceita as faixas da Cloudflare).

Limiares, em dias restantes: origem 30/14/7 = AVISO/ALERTA/CRITICO; borda 14/7 = ALERTA/CRITICO (a
Cloudflare renova a borda 30 dias antes do vencimento, então um aviso aos 30 dispararia em todo ciclo).
Saída: 0 = tudo OK; 1 = AVISO ou ALERTA; 2 = algum CRITICO, nada verificado ou erro inesperado.

Com --inventario CAMINHO (inventario/certificados.json do qion-operacao, deploy/inventario_certificados.py), cruza
o arquivo com a API: do inventário e ausente/revogado/divergente na API = CRITICO (em uso, daria 526); ativo na
API e fora do inventário = ALERTA (órfão ou registro faltando). Também confere que o Origin CA cobre o hostname
do inventário e que o registro DNS desse hostname existe com proxy (CRITICO se não). Sem a opção, nada disso é
consultado.

Credenciais: CF_API_TOKEN e CF_ZONE_ID do ambiente (GitHub Actions do qion-operacao, token só leitura); sem elas,
o cofre `qion-operacao` via contas_provedor (uso local). Uso local:
    .venv/Scripts/python.exe deploy/verificar_certificados.py [--host dominio] [--simular-dias N]
--simular-dias N compara os vencimentos com a data de hoje + N dias, para provar que o alerta dispara.
Os domínios públicos da borda vêm de --host (repetível) ou de --hosts-arquivo (um por linha, # comenta); sem
eles, a borda cobre só os Custom Hostnames.
"""

import argparse
import dataclasses
import datetime
import math
import os
import socket
import ssl
import sys
import traceback
from pathlib import Path

from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import inventario_certificados  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402

_TIPOS_ORIGEM = ("A", "AAAA", "CNAME")
_LIMIARES = {"origem": (30, 14, 7), "borda": (None, 14, 7)}
_NIVEIS = ("OK", "AVISO", "ALERTA", "CRITICO")


@dataclasses.dataclass(frozen=True)
class Resultado:
    nivel: str
    tipo: str
    host: str
    detalhe: str


def classificar(dias: int, tipo: str) -> str:
    aviso, alerta, critico = _LIMIARES[tipo]
    if dias <= critico:
        return "CRITICO"
    if dias <= alerta:
        return "ALERTA"
    if aviso is not None and dias <= aviso:
        return "AVISO"
    return "OK"


def codigo_saida(resultados: list[Resultado]) -> int:
    niveis = {r.nivel for r in resultados}
    if not niveis or "CRITICO" in niveis:
        return 2
    return 1 if niveis & {"AVISO", "ALERTA"} else 0


def _dias_restantes(fim: datetime.datetime, agora: datetime.datetime) -> int:
    return math.floor((fim - agora).total_seconds() / 86400)


def verificar_origin_ca(cf_token: str, zone_id: str, agora: datetime.datetime) -> list[Resultado]:
    itens, falha = origin_ca_cloudflare.listar_paginado(cf_token, "/certificates", {"zone_id": zone_id})
    if falha:
        return [Resultado("CRITICO", "origin-ca", "-", f"consulta falhou: {falha}")]
    ativos = [item for item in itens if not item.get("revoked_at")]
    if not ativos:
        return [Resultado("CRITICO", "origin-ca", "-", "nenhum Origin CA ativo na zona")]
    resultados = []
    for item in ativos:
        cert_id = item.get("id", "?")
        host = ",".join(item.get("hostnames") or []) or "-"
        try:
            cert = x509.load_pem_x509_certificate((item.get("certificate") or "").encode())
        except ValueError:
            resultados.append(Resultado("CRITICO", "origin-ca", host, f"id {cert_id}, certificado ausente ou inválido"))
            continue
        fim = cert.not_valid_after_utc
        dias = _dias_restantes(fim, agora)
        detalhe = f"id {cert_id}, serial {format(cert.serial_number, 'X')}, vence {fim:%Y-%m-%d} ({dias} dias)"
        resultados.append(Resultado(classificar(dias, "origem"), "origin-ca", host, detalhe))
    return resultados


def verificar_custom_hostnames(cf_token: str, zone_id: str) -> tuple[list[Resultado], list[str]]:
    itens, falha = origin_ca_cloudflare.listar_paginado(cf_token, f"/zones/{zone_id}/custom_hostnames", {})
    if falha:
        return [Resultado("CRITICO", "custom-hostname", "-", f"consulta falhou: {falha}")], []
    resultados, hostnames = [], []
    for item in itens:
        host = item.get("hostname", "?")
        hostnames.append(host)
        status = item.get("status")
        ssl_status = (item.get("ssl") or {}).get("status")
        nivel = "OK" if status == "active" and ssl_status == "active" else "CRITICO"
        resultados.append(Resultado(nivel, "custom-hostname", host, f"status {status}, ssl {ssl_status}"))
    return resultados, hostnames


def _conferir_origin_ca(cf_token: str, zone_id: str, entrada: dict, item: dict | None) -> Resultado:
    host, cert_id = entrada["hostname"], entrada["cert_id"]
    if item is None:
        detalhe = f"Origin CA {cert_id} do inventário ausente ou revogado na Cloudflare"
        return Resultado("CRITICO", "inventario", host, detalhe)
    hostnames = item.get("hostnames") or []
    if host not in hostnames:
        detalhe = f"Origin CA {cert_id} cobre {','.join(hostnames) or '-'} na Cloudflare, não o hostname do inventário"
        return Resultado("CRITICO", "inventario", host, detalhe)
    caminho = f"/zones/{zone_id}/dns_records"
    registros, falha = origin_ca_cloudflare.listar_paginado(cf_token, caminho, {"name": host})
    if falha:
        return Resultado("CRITICO", "inventario", host, f"consulta do registro de origem falhou: {falha}")
    origem = [r for r in registros if r.get("name") == host and r.get("type") in _TIPOS_ORIGEM]
    if not origem:
        return Resultado("CRITICO", "inventario", host, "registro DNS de origem (A/AAAA/CNAME) ausente na zona")
    if not all(r.get("proxied") for r in origem):
        return Resultado("CRITICO", "inventario", host, "registro DNS de origem sem proxy da Cloudflare")
    return Resultado("OK", "inventario", host, f"Origin CA {cert_id} ativo, registro de origem com proxy")


def conferir_inventario(cf_token: str, zone_id: str, caminho: Path) -> list[Resultado]:
    try:
        dados = inventario_certificados.carregar(Path(caminho))
    except inventario_certificados.InventarioError as exc:
        return [Resultado("CRITICO", "inventario", "-", f"inventário ilegível: {exc}")]
    certificados, falha = origin_ca_cloudflare.listar_paginado(cf_token, "/certificates", {"zone_id": zone_id})
    if falha:
        return [Resultado("CRITICO", "inventario", "-", f"consulta de certificados falhou: {falha}")]
    custom, falha = origin_ca_cloudflare.listar_paginado(cf_token, f"/zones/{zone_id}/custom_hostnames", {})
    if falha:
        return [Resultado("CRITICO", "inventario", "-", f"consulta de custom hostnames falhou: {falha}")]

    ativos = {c.get("id"): c for c in certificados if not c.get("revoked_at")}
    resultados = []
    for entrada in dados["origin_ca"]:
        resultados.append(_conferir_origin_ca(cf_token, zone_id, entrada, ativos.get(entrada["cert_id"])))
    conhecidos = {e["cert_id"] for e in dados["origin_ca"]}
    for cert_id, item in ativos.items():
        if cert_id not in conhecidos:
            host = ",".join(item.get("hostnames") or []) or "-"
            resultados.append(Resultado("ALERTA", "inventario", host, f"Origin CA {cert_id} ativo fora do inventário"))

    na_api = {c.get("hostname"): c for c in custom}
    for entrada in dados["custom_hostnames"]:
        item = na_api.get(entrada["dominio"])
        if item is None:
            resultados.append(
                Resultado("CRITICO", "inventario", entrada["dominio"], "Custom Hostname ausente na Cloudflare")
            )
        elif item.get("custom_origin_server") != entrada["origem"]:
            detalhe = (
                f"origem na Cloudflare ({item.get('custom_origin_server')}) difere do inventário ({entrada['origem']})"
            )
            resultados.append(Resultado("CRITICO", "inventario", entrada["dominio"], detalhe))
        else:
            resultados.append(Resultado("OK", "inventario", entrada["dominio"], f"origem {entrada['origem']}"))
    conhecidos_custom = {e["dominio"] for e in dados["custom_hostnames"]}
    for dominio in sorted(set(na_api) - conhecidos_custom - {None}):
        resultados.append(Resultado("ALERTA", "inventario", dominio, "Custom Hostname ativo fora do inventário"))
    return resultados


def ler_validade_tls(host: str) -> datetime.datetime:
    contexto = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=10) as sock:
        with contexto.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    return datetime.datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), datetime.UTC)


def ler_hosts_arquivo(caminho: Path) -> list[str]:
    linhas = [linha.strip() for linha in Path(caminho).read_text(encoding="utf-8").splitlines()]
    return [linha for linha in linhas if linha and not linha.startswith("#")]


def hosts_borda(custom_hostnames: list[str], extras: list[str]) -> list[str]:
    return sorted({*custom_hostnames, *extras})


def verificar_borda(hosts: list[str], agora: datetime.datetime, ler_validade) -> list[Resultado]:
    resultados = []
    for host in hosts:
        try:
            fim = ler_validade(host)
        except (ssl.SSLError, OSError) as exc:
            resultados.append(Resultado("CRITICO", "borda", host, f"TLS falhou: {type(exc).__name__}"))
            continue
        dias = _dias_restantes(fim, agora)
        detalhe = f"vence {fim:%Y-%m-%d} ({dias} dias)"
        resultados.append(Resultado(classificar(dias, "borda"), "borda", host, detalhe))
    return resultados


def _credenciais() -> tuple[str, str]:
    token, zona = os.environ.get("CF_API_TOKEN"), os.environ.get("CF_ZONE_ID")
    if token and zona:
        return token, zona
    dados = contas_provedor.carregar_cloudflare()
    return dados["CF_API_TOKEN"], dados["CF_ZONE_ID"]


def _imprimir(resultados: list[Resultado]) -> None:
    for r in resultados:
        print(f"{r.nivel:<8} {r.tipo:<16} {r.host}  {r.detalhe}")
    resumo = ", ".join(f"{sum(r.nivel == n for r in resultados)} {n}" for n in _NIVEIS)
    print(f"Resumo: {resumo}")


def _verificar(argv: list[str] | None) -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(description="Verifica o vencimento e o status dos certificados TLS do QiON.")
    parser.add_argument("--simular-dias", type=int, default=0)
    parser.add_argument("--host", action="append", default=[])
    parser.add_argument("--inventario", type=Path)
    parser.add_argument("--hosts-arquivo", type=Path)
    args = parser.parse_args(argv)
    if args.simular_dias < 0:
        parser.error("--simular-dias deve ser >= 0")

    configuracao, hosts = [], list(args.host)
    if args.hosts_arquivo:
        try:
            hosts += ler_hosts_arquivo(args.hosts_arquivo)
        except (OSError, UnicodeDecodeError) as exc:
            detalhe = f"lista de hosts ilegível: {type(exc).__name__}"
            configuracao.append(Resultado("CRITICO", "configuracao", "-", detalhe))

    agora = datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=args.simular_dias)
    cabecalho = f"Referência: {agora:%Y-%m-%d}"
    if args.simular_dias:
        cabecalho += f" (SIMULAÇÃO: hoje + {args.simular_dias} dias)"
    print(cabecalho)

    try:
        token, zona = _credenciais()
    except contas_provedor.ContaError as exc:
        resultados = [Resultado("CRITICO", "credencial", "-", f"credenciais indisponíveis: {exc}")]
    else:
        resultados = verificar_origin_ca(token, zona, agora)
        custom, hostnames = verificar_custom_hostnames(token, zona)
        resultados += custom
        resultados += verificar_borda(hosts_borda(hostnames, hosts), agora, ler_validade_tls)
        if args.inventario:
            resultados += conferir_inventario(token, zona, args.inventario)

    resultados = configuracao + resultados
    _imprimir(resultados)
    return codigo_saida(resultados)


def main(argv: list[str] | None = None) -> int:
    try:
        return _verificar(argv)
    except Exception as exc:
        # Código 1 é AVISO/ALERTA no workflow; erro inesperado sai como CRITICO, com o traceback no relatório.
        detalhe = traceback.format_exc()
        token = os.environ.get("CF_API_TOKEN")
        if token:
            detalhe = detalhe.replace(token, "***")
        print(detalhe, end="")
        _imprimir([Resultado("CRITICO", "execucao", "-", f"erro inesperado: {type(exc).__name__}")])
        return 2


if __name__ == "__main__":
    sys.exit(main())
