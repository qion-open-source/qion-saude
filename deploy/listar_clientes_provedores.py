#!/usr/bin/env python3
"""
QiON — Lista, por conta do cofre de operação, as instâncias de cliente em cada provedor: Clássico
(`qion-app`) e Multicliente (`*-qion`). Só leitura; nunca cria, altera ou destrói recurso. Usado pelo
Passo 13.1 de docs/prompt_governanca_versao.md — cada cliente tem a própria conta no provedor
(item 19.16), então a descoberta de clientes não pode mais presumir uma única credencial global.

Uso:
  python deploy/listar_clientes_provedores.py
  python deploy/listar_clientes_provedores.py --help
"""

import argparse
import logging
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import provisionamento_comum  # noqa: E402
import vultr_api  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("listar_clientes_provedores")


def _classificar(nome: str) -> str | None:
    if nome == "qion-app":
        return "Clássico"
    if nome.endswith("-qion"):
        return "Multicliente"
    return None


def _listar_vultr(chave: str) -> list[dict]:
    linhas = []
    for instancia in vultr_api.listar_instancias(chave):
        tipo = _classificar(instancia.get("label", ""))
        if not tipo:
            continue
        linhas.append(
            {
                "tipo": tipo,
                "nome": instancia.get("label"),
                "id": instancia.get("id"),
                "ip": instancia.get("main_ip"),
                "status": instancia.get("status"),
            }
        )
    return linhas


def _listar_digitalocean(token: str) -> list[dict]:
    env = dict(os.environ)
    env["DIGITALOCEAN_ACCESS_TOKEN"] = token
    resultado = subprocess.run(
        ["doctl", "compute", "droplet", "list", "--format", "ID,Name,PublicIPv4,Status", "--no-header"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if resultado.returncode != 0:
        raise RuntimeError(resultado.stderr.strip())
    linhas = []
    for linha in resultado.stdout.splitlines():
        partes = linha.split()
        if len(partes) != 4:
            continue
        droplet_id, nome, ip, status = partes
        tipo = _classificar(nome)
        if not tipo:
            continue
        linhas.append({"tipo": tipo, "nome": nome, "id": droplet_id, "ip": ip, "status": status})
    return linhas


def main(argv: list[str] | None = None) -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(
        description="Lista, por conta do cofre de operação, as instâncias de cliente em cada provedor. Só leitura."
    )
    parser.parse_args(argv)
    contas = contas_provedor.listar_contas()
    if not contas:
        _log.error("Nenhuma conta encontrada no cofre de operação — nunca presumir que não há clientes.")
        return 1

    falharam = []
    for conta in contas:
        try:
            dados = contas_provedor.carregar_conta(conta)
            if dados["PROVEDOR"] == "vultr":
                instancias = _listar_vultr(dados["VULTR_API_KEY"])
            elif dados["PROVEDOR"] == "digitalocean":
                instancias = _listar_digitalocean(dados["DIGITALOCEAN_TOKEN"])
            else:
                raise RuntimeError(f"PROVEDOR desconhecido: {dados['PROVEDOR']}")
        except Exception as exc:
            _log.error("Conta %s falhou: %s", conta, exc)
            falharam.append(conta)
            continue
        for item in instancias:
            print(
                f"{conta}\t{dados['PROVEDOR']}\t{item['tipo']}\t{item['nome']}\t"
                f"{item['id']}\t{item['ip']}\t{item['status']}"
            )

    if falharam:
        _log.error("Contas com falha (%d): %s", len(falharam), ", ".join(falharam))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
