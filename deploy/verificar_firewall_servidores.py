#!/usr/bin/env python3
"""
QiON — Detector de firewall e de certificado nos servidores (item 4.6 do painel Gestão de Certificados).

Para cada servidor do inventário de certificados (inventario/certificados.json do qion-operacao), resolve o IP pela
API do provedor com a credencial da conta no cofre de operação e confere por SSH, só com leitura: (a) o ufw ativo e
com entrada negada por padrão; (b) as faixas da 443 com comentário cloudflare iguais às set_real_ip_from de
deploy/nginx-http.conf (as que deploy/configurar-firewall-cliente.sh aplica); (c) nenhuma outra regra na 80 ou na
443; (d) o serial do certificado servido na origem igual ao do inventário. O verificador de certificados roda no
GitHub Actions e não alcança o servidor; este roda na máquina de operação, no Passo 8.2 do protocolo de release
(docs/prompt_governanca_versao.md), porque exige a chave SSH de root.

Níveis: ufw inativo, entrada liberada, faixa da Cloudflare sem regra, serial divergente, ilegível ou não lido, IP não
resolvido ou SSH que falha = CRITICO; faixa fora de nginx-http.conf ainda liberada ou outra regra na 80/443 = ALERTA.
Saída: 0 = tudo OK; 1 = ALERTA; 2 = algum CRITICO, nenhum servidor ou erro inesperado. O IP nunca é impresso.

Uso:
  python deploy/verificar_firewall_servidores.py [--inventario CAMINHO] [--ssh-key ~/.ssh/qion_deploy]
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import instalar_origin_ca  # noqa: E402
import inventario_certificados  # noqa: E402
import provisionamento_comum  # noqa: E402
import verificar_certificados  # noqa: E402
import vultr_api  # noqa: E402

_NGINX_HTTP = Path(__file__).resolve().parent / "nginx-http.conf"
_SSH_KEY_PADRAO = "~/.ssh/qion_deploy"
_RE_FAIXA = re.compile(r"^[ \t]*set_real_ip_from[ \t]+([0-9a-fA-F:./]+);", re.MULTILINE)
_RE_ORIGEM = re.compile(r"\bfrom\s+\S+")
_PORTAS_WEB = {"80", "443", "80/tcp", "443/tcp", "http", "https"}
_COMANDO_STATUS = "LC_ALL=C ufw status verbose"
_COMANDO_REGRAS = "LC_ALL=C ufw show added"

Resultado = verificar_certificados.Resultado


class ResolucaoError(Exception):
    pass


def faixas_esperadas(caminho: Path) -> set[str]:
    return set(_RE_FAIXA.findall(caminho.read_text(encoding="utf-8")))


def _regra_web(regra: str) -> bool:
    tokens = regra.split()
    if "port" in tokens:
        indice = tokens.index("port")
        return indice + 1 < len(tokens) and bool(set(tokens[indice + 1].split(",")) & {"80", "443"})
    return "Nginx" in regra or any(token.strip("'") in _PORTAS_WEB for token in tokens)


def analisar_firewall(status: str, regras: str, esperadas: set[str]) -> list[tuple[str, str]]:
    achados: list[tuple[str, str]] = []
    if "Status: active" not in status:
        achados.append(("CRITICO", "ufw inativo"))
    elif "deny (incoming)" not in status and "reject (incoming)" not in status:
        achados.append(("CRITICO", "entrada não negada por padrão"))
    liberadas: set[str] = set()
    outras: list[str] = []
    for linha in regras.splitlines():
        regra = linha.strip()
        if not regra.startswith("ufw ") or not _regra_web(regra):
            continue
        origem = _RE_ORIGEM.search(regra)
        if origem and "port 443" in regra and "comment 'cloudflare'" in regra:
            liberadas.add(origem.group(0).split()[1])
        else:
            outras.append(_RE_ORIGEM.sub("from <origem>", regra))
    for faixa in sorted(esperadas - liberadas):
        achados.append(("CRITICO", f"faixa da Cloudflare sem regra na 443: {faixa}"))
    for faixa in sorted(liberadas - esperadas):
        achados.append(("ALERTA", f"faixa fora de nginx-http.conf liberada na 443: {faixa}"))
    for regra in outras:
        achados.append(("ALERTA", f"regra na 80/443 sem comentário cloudflare: {regra}"))
    return achados


def servidores_do_inventario(dados: dict) -> list[dict]:
    servidores: dict[tuple[str, str, str], dict] = {}
    for entrada in dados["origin_ca"]:
        chave = (entrada["provedor"], entrada["conta"], entrada["instancia"])
        servidor = servidores.setdefault(
            chave,
            {
                "provedor": entrada["provedor"],
                "conta": entrada["conta"],
                "instancia": entrada["instancia"],
                "nome": entrada["nome_instancia"],
                "certificados": [],
            },
        )
        servidor["certificados"].append((entrada["hostname"], entrada["serial"]))
    return list(servidores.values())


def resolver_ip(servidor: dict) -> str:
    dados = contas_provedor.carregar_conta(servidor["conta"])
    if dados["PROVEDOR"] != servidor["provedor"]:
        raise ResolucaoError(f"conta {servidor['conta']} é {dados['PROVEDOR']}; inventário diz {servidor['provedor']}")
    if dados["PROVEDOR"] == "vultr":
        for instancia in vultr_api.listar_instancias(dados["VULTR_API_KEY"]):
            if instancia.get("id") == servidor["instancia"] and instancia.get("main_ip"):
                return instancia["main_ip"]
        raise ResolucaoError(f"instância {servidor['instancia']} não encontrada na conta {servidor['conta']}")
    env = dict(os.environ)
    env["DIGITALOCEAN_ACCESS_TOKEN"] = dados["DIGITALOCEAN_TOKEN"]
    resp = subprocess.run(
        ["doctl", "compute", "droplet", "get", servidor["instancia"], "--format", "PublicIPv4", "--no-header"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    ip = resp.stdout.strip()
    if resp.returncode != 0 or not ip:
        raise ResolucaoError(f"doctl não devolveu o IP da droplet {servidor['instancia']} (código {resp.returncode})")
    return ip


def conferir_serial(servidor_ssh, hostname: str, serial_inventario: str) -> tuple[str, str]:
    campos = servidor_ssh.certificado_servido(hostname)
    if "falha" in campos:
        return "CRITICO", f"{hostname}: certificado servido não lido ({campos['falha']})"
    servido = instalar_origin_ca._serial_servido(campos)
    if servido is None:
        return "CRITICO", f"{hostname}: certificado servido ilegível"
    if servido != int(serial_inventario, 16):
        return "CRITICO", f"{hostname}: serial servido {servido:X} difere do inventário {serial_inventario}"
    return "OK", f"{hostname}: serial servido = inventário"


def verificar_servidor(servidor: dict, chave_ssh: str, esperadas: set[str]) -> list[Resultado]:
    nome = servidor["nome"]
    try:
        ip = resolver_ip(servidor)
    except (ResolucaoError, contas_provedor.ContaError) as exc:
        return [Resultado("CRITICO", "ip", nome, f"IP não resolvido: {exc}")]
    except Exception as exc:
        return [Resultado("CRITICO", "ip", nome, f"IP não resolvido: {type(exc).__name__}")]
    servidor_ssh = instalar_origin_ca._Servidor(chave_ssh, ip, tentativas=2)
    status = servidor_ssh.rodar(_COMANDO_STATUS)
    regras = servidor_ssh.rodar(_COMANDO_REGRAS)
    if status.returncode != 0 or regras.returncode != 0:
        falha = status if status.returncode != 0 else regras
        motivo = instalar_origin_ca.motivo_ssh(falha, ip)
        return [Resultado("CRITICO", "ssh", nome, f"leitura do ufw falhou (código {falha.returncode}): {motivo}")]
    achados = analisar_firewall(status.stdout, regras.stdout, esperadas)
    resultados = [Resultado(nivel, "firewall", nome, detalhe) for nivel, detalhe in achados]
    if not achados:
        resultados.append(
            Resultado("OK", "firewall", nome, f"ufw ativo; {len(esperadas)} faixa(s) da Cloudflare na 443")
        )
    for hostname, serial in servidor["certificados"]:
        nivel, detalhe = conferir_serial(servidor_ssh, hostname, serial)
        resultados.append(Resultado(nivel, "certificado", nome, detalhe))
    return resultados


def _verificar(argv: list[str] | None) -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(description="Confere por SSH o ufw e o certificado dos servidores do inventário.")
    parser.add_argument("--inventario", type=Path)
    parser.add_argument("--ssh-key", default=_SSH_KEY_PADRAO)
    args = parser.parse_args(argv)

    esperadas = faixas_esperadas(_NGINX_HTTP)
    try:
        caminho = args.inventario or inventario_certificados.caminho_padrao()
        servidores = servidores_do_inventario(inventario_certificados.carregar(caminho))
    except (contas_provedor.ContaError, inventario_certificados.InventarioError) as exc:
        resultados = [Resultado("CRITICO", "inventario", "-", str(exc))]
    else:
        if esperadas:
            resultados = []
        else:
            resultados = [
                Resultado("CRITICO", "configuracao", "-", "nenhuma faixa set_real_ip_from em nginx-http.conf")
            ]
        for servidor in servidores:
            resultados += verificar_servidor(servidor, args.ssh_key, esperadas)
    verificar_certificados._imprimir(resultados)
    return verificar_certificados.codigo_saida(resultados)


def main(argv: list[str] | None = None) -> int:
    try:
        return _verificar(argv)
    except Exception as exc:
        # Sem traceback: a mensagem de uma exceção de SSH ou do doctl pode conter o IP do servidor.
        verificar_certificados._imprimir(
            [Resultado("CRITICO", "execucao", "-", f"erro inesperado: {type(exc).__name__}")]
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
