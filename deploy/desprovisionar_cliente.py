#!/usr/bin/env python3
"""
QiON — Remoção de uma instância de cliente: offboarding ou instância temporária de teste (item 19.50).

Desfaz o que deploy/provisionar_cliente.py (DigitalOcean) e deploy/provisionar_cliente_vultr.py (Vultr)
criam, na ordem da Fase 6 de docs/runbook_deploy_multicliente_vultr.md e docs/runbook_deploy_multicliente.md:
  1. Custom Hostname do domínio na Cloudflare for SaaS (o endereço deixa de chegar à instância).
  2. Registro A com proxy <slug>.origins.qion.site na zona qion.site.
  3. Instância <slug>-qion na conta do cliente (Vultr pela API; DigitalOcean pelo doctl).
  4. Deploy key <slug>-qion do repositório no GitHub (gh).
  5. Certificados Origin CA não revogados de <slug>.origins.qion.site.
  6. Entradas do inventário de certificados do qion-operacao (só quando os passos 1 a 5 terminam sem pendência).
Cada remoção é conferida por uma nova leitura, sem confiar no corpo da resposta da API. Um passo que falha
não interrompe os seguintes: o script sai com 1 e lista o que ficou; rodar de novo remove só o que sobrou.

Uso:
  # Planejamento (não remove nada): o que existe, as conferências e o que será removido.
  python deploy/desprovisionar_cliente.py --conta exemplo --slug exemplo --dominio app.exemplo.com.br

  # Remoção (irreversível; só com aprovação explícita de Augusto, CLAUDE.md):
  python deploy/desprovisionar_cliente.py --conta exemplo --slug exemplo --dominio app.exemplo.com.br \
      --executar --confirmar exemplo --backup-final dispensado
  # --backup-final feito: cliente real, backup final já copiado para fora da instância (Fase 6, passo 1).
  # --backup-final dispensado: instância temporária de teste, sem dado a guardar.

Credenciais: as mesmas dos provisionadores (deploy/contas_provedor.py) — a conta do cliente no cofre de
operação e a Cloudflare da QiON —, mais o gh autenticado com administração do repositório (deploy keys).
Nenhum token é impresso.
"""

import argparse
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import deploy_key_github  # noqa: E402
import inventario_certificados  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402
import vultr_api  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("desprovisionar_cliente")

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_TENTATIVAS_CONFIRMACAO = 10
_INTERVALO_CONFIRMACAO_S = 6
_ERROS_CONHECIDOS = (
    provisionamento_comum.ProvisionamentoError,
    contas_provedor.ContaError,
    vultr_api.VultrError,
    origin_ca_cloudflare.OriginCaError,
    deploy_key_github.DeployKeyError,
    inventario_certificados.InventarioError,
)

ProvisionamentoError = provisionamento_comum.ProvisionamentoError


def _esperar(segundos: float) -> None:
    time.sleep(segundos)


def _rodar_doctl(*args: str, token: str) -> subprocess.CompletedProcess:
    # O token vai só no env do subprocesso, nunca na linha de comando.
    env = dict(os.environ)
    env["DIGITALOCEAN_ACCESS_TOKEN"] = token
    _log.info("doctl %s", " ".join(args))
    return subprocess.run(["doctl", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def listar_droplets(token: str) -> list[dict]:
    resultado = _rodar_doctl("compute", "droplet", "list", "--format", "ID,Name", "--no-header", token=token)
    if resultado.returncode != 0:
        raise ProvisionamentoError(f"doctl droplet list falhou: {resultado.stderr.strip()}")
    droplets = []
    for linha in resultado.stdout.splitlines():
        partes = linha.split()
        if len(partes) == 2:
            droplets.append({"id": partes[0], "nome": partes[1]})
    return droplets


def localizar_instancias(provedor: str, chave: str, nome: str) -> list[str]:
    if provedor == "vultr":
        return [str(item.get("id")) for item in vultr_api.listar_instancias(chave) if item.get("label") == nome]
    return [item["id"] for item in listar_droplets(chave) if item["nome"] == nome]


def remover_instancia(provedor: str, chave: str, instancia_id: str) -> bool:
    if provedor == "vultr":
        return vultr_api.destruir_instancia(chave, instancia_id)
    resultado = _rodar_doctl("compute", "droplet", "delete", instancia_id, "--force", token=chave)
    if resultado.returncode != 0:
        _log.error("doctl droplet delete %s falhou: %s", instancia_id, resultado.stderr.strip())
        return False
    for tentativa in range(_TENTATIVAS_CONFIRMACAO):
        if instancia_id not in [item["id"] for item in listar_droplets(chave)]:
            return True
        if tentativa + 1 < _TENTATIVAS_CONFIRMACAO:
            _esperar(_INTERVALO_CONFIRMACAO_S)
    return False


def certificados_ativos(cf_token: str, zone_id: str, hostname: str) -> list[str]:
    itens, falha = origin_ca_cloudflare.listar_paginado(cf_token, "/certificates", {"zone_id": zone_id})
    if falha:
        raise ProvisionamentoError(f"Consulta dos certificados Origin CA falhou: {falha}")
    return [item["id"] for item in itens if item.get("hostnames") == [hostname] and not item.get("revoked_at")]


def revogar_e_conferir(cf_token: str, cert_id: str) -> bool:
    origin_ca_cloudflare.revogar_certificado(cf_token, cert_id)
    status, dados = origin_ca_cloudflare.consultar(cf_token, f"/certificates/{cert_id}")
    return status == 200 and bool((dados.get("result") or {}).get("revoked_at"))


def remover_custom_hostname_e_conferir(cf_token: str, zone_id: str, dominio: str, hostname_id: str) -> bool:
    provisionamento_comum.remover_custom_hostname(cf_token, zone_id, hostname_id)
    restantes = provisionamento_comum.listar_custom_hostnames(cf_token, zone_id, dominio)
    return all(item.get("id") != hostname_id for item in restantes)


def remover_registro_e_conferir(cf_token: str, zone_id: str, nome: str, registro_id: str) -> bool:
    provisionamento_comum.remover_registro_dns(cf_token, zone_id, registro_id)
    restantes = provisionamento_comum.listar_registros_dns(cf_token, zone_id, nome)
    return all(item.get("id") != registro_id for item in restantes)


def remover_deploy_key_e_conferir(repo: str, key_id: int) -> bool:
    deploy_key_github.remover_deploy_key(repo, key_id)
    return all(item["id"] != key_id for item in deploy_key_github.listar_deploy_keys(repo))


def levantar(
    provedor: str, chave: str, cf_token: str, zone_id: str, dominio: str, origem: str, nome: str, repo: str
) -> dict:
    return {
        "custom_hostnames": provisionamento_comum.listar_custom_hostnames(cf_token, zone_id, dominio),
        "registros": provisionamento_comum.listar_registros_dns(cf_token, zone_id, origem),
        "instancias": localizar_instancias(provedor, chave, nome),
        "deploy_keys": [item for item in deploy_key_github.listar_deploy_keys(repo) if item["title"] == nome],
        "certificados": certificados_ativos(cf_token, zone_id, origem),
    }


def conferir(levantado: dict, inventario: dict, conta: str, provedor: str, dominio: str, origem: str) -> dict:
    checagens = {}
    for item in levantado["custom_hostnames"]:
        checagens[f"Custom Hostname {dominio} aponta para {origem}"] = item.get("custom_origin_server") == origem
    checagens["no máximo 1 instância com o nome do cliente"] = len(levantado["instancias"]) <= 1
    for entrada in inventario["origin_ca"]:
        if entrada["hostname"] != origem:
            continue
        checagens[f"inventário: conta {entrada['conta']} = {conta}"] = entrada["conta"] == conta
        checagens[f"inventário: provedor {entrada['provedor']} = {provedor}"] = entrada["provedor"] == provedor
        if levantado["instancias"]:
            checagens[f"inventário: instância {entrada['instancia']} = encontrada"] = (
                entrada["instancia"] in levantado["instancias"]
            )
    for entrada in inventario["custom_hostnames"]:
        if entrada["origem"] == origem:
            checagens[f"inventário: domínio {entrada['dominio']} = {dominio}"] = entrada["dominio"] == dominio
    return checagens


def montar_passos(
    levantado: dict, provedor: str, chave: str, cf_token: str, zone_id: str, dominio: str, origem: str, repo: str
) -> list[tuple]:
    passos = []
    for item in levantado["custom_hostnames"]:
        passos.append(
            (
                f"Custom Hostname {dominio} (id {item['id']})",
                lambda i=item["id"]: remover_custom_hostname_e_conferir(cf_token, zone_id, dominio, i),
            )
        )
    for item in levantado["registros"]:
        passos.append(
            (
                f"registro DNS {origem} (id {item['id']})",
                lambda i=item["id"]: remover_registro_e_conferir(cf_token, zone_id, origem, i),
            )
        )
    for instancia_id in levantado["instancias"]:
        passos.append(
            (
                f"instância {provedor} id {instancia_id}",
                lambda i=instancia_id: remover_instancia(provedor, chave, i),
            )
        )
    for item in levantado["deploy_keys"]:
        passos.append(
            (
                f"deploy key {item['title']} (id {item['id']}, repo {repo})",
                lambda i=item["id"]: remover_deploy_key_e_conferir(repo, i),
            )
        )
    for cert_id in levantado["certificados"]:
        passos.append((f"certificado Origin CA id {cert_id}", lambda i=cert_id: revogar_e_conferir(cf_token, i)))
    return passos


def executar_passos(passos: list[tuple]) -> list[str]:
    pendentes = []
    for descricao, acao in passos:
        try:
            ok = bool(acao())
        except _ERROS_CONHECIDOS as exc:
            ok = False
            _log.error("Falha em %s: %s", descricao, exc)
        except Exception as exc:
            ok = False
            _log.error("Falha em %s: %s", descricao, type(exc).__name__)
        _log.info("%s  %s", "REMOVIDO" if ok else "PENDENTE", descricao)
        if not ok:
            pendentes.append(descricao)
    return pendentes


def _imprimir_plano(args: argparse.Namespace, provedor: str, origem: str, nome: str, repo: str, levantado, checagens):
    print("Plano de remoção:")
    print(f"  conta: {args.conta} ({provedor})   slug: {args.slug}   domínio: {args.dominio}")
    print(f"  origem: {origem}   instância: {nome}   repositório: {repo}")
    for item in levantado["custom_hostnames"]:
        print(f"  remover  Custom Hostname {args.dominio} id {item['id']} (origem {item.get('custom_origin_server')})")
    for item in levantado["registros"]:
        print(f"  remover  registro DNS {origem} id {item['id']}")
    for instancia_id in levantado["instancias"]:
        print(f"  remover  instância {provedor} id {instancia_id}")
    for item in levantado["deploy_keys"]:
        print(f"  remover  deploy key {item['title']} id {item['id']}")
    for cert_id in levantado["certificados"]:
        print(f"  revogar  certificado Origin CA id {cert_id}")
    for nome_checagem, ok in checagens.items():
        print(f"  {'OK' if ok else 'FALHA'}  {nome_checagem}")
    print("  Backup final (cliente real): Fase 6, passo 1 do runbook, antes de --executar.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove a instância QiON de um cliente e o que foi criado para ela.")
    parser.add_argument("--conta", required=True, help="Nome da conta do cliente no cofre de operação")
    parser.add_argument("--slug", required=True, help="Identificador do cliente usado no provisionamento")
    parser.add_argument("--dominio", required=True, help="Domínio público ligado à instância, ex.: app.exemplo.com.br")
    parser.add_argument("--executar", action="store_true", help="Remove os recursos (sem ele, só planeja)")
    parser.add_argument("--confirmar", default="", help="Com --executar: repetir o slug")
    parser.add_argument(
        "--backup-final",
        choices=("feito", "dispensado"),
        help="Com --executar: 'feito' (cliente real, backup copiado para fora) ou 'dispensado' (instância de teste)",
    )
    args = parser.parse_args()
    provisionamento_comum.preparar_console()

    try:
        if not _SLUG_RE.match(args.slug):
            raise ProvisionamentoError(f"Slug inválido: {args.slug!r} (esperado: {_SLUG_RE.pattern}).")
        if args.executar and args.confirmar != args.slug:
            raise ProvisionamentoError("--executar exige --confirmar com o mesmo valor de --slug.")
        if args.executar and not args.backup_final:
            raise ProvisionamentoError("--executar exige --backup-final feito ou --backup-final dispensado.")

        cf = contas_provedor.carregar_cloudflare()
        cf_token, zone_id = cf["CF_API_TOKEN"], cf["CF_ZONE_ID"]
        dados_conta = contas_provedor.carregar_conta(args.conta)
        provedor = dados_conta["PROVEDOR"]
        chave = dados_conta["VULTR_API_KEY"] if provedor == "vultr" else dados_conta["DIGITALOCEAN_TOKEN"]
        origem = origin_ca_cloudflare.hostname_interno(args.slug)
        nome = f"{args.slug}-qion"
        repo = deploy_key_github.repo_git()
        caminho_inventario = inventario_certificados.caminho_padrao()
        inventario = inventario_certificados.carregar(caminho_inventario, permitir_ausente=True)

        levantado = levantar(provedor, chave, cf_token, zone_id, args.dominio, origem, nome, repo)
        checagens = conferir(levantado, inventario, args.conta, provedor, args.dominio, origem)
        _imprimir_plano(args, provedor, origem, nome, repo, levantado, checagens)
        no_inventario = any(e["hostname"] == origem for e in inventario["origin_ca"]) or any(
            e["origem"] == origem for e in inventario["custom_hostnames"]
        )
        passos = montar_passos(levantado, provedor, chave, cf_token, zone_id, args.dominio, origem, repo)
        if not passos and not no_inventario:
            print("Nada a remover para este cliente.")
            return 0
        ok_plano = all(checagens.values())
        if not args.executar:
            return 0 if ok_plano else 1
        if not ok_plano:
            print("Conferência falhou — nada foi removido.")
            return 1

        _log.info("Removendo (backup final: %s)...", args.backup_final)
        pendentes = executar_passos(passos)
        if pendentes:
            print("Ficou pendente (rodar de novo ou remover à mão pela Fase 6 do runbook):")
            for descricao in pendentes:
                print(f"  {descricao}")
            print("Inventário de certificados mantido.")
            return 1
        if no_inventario:
            dados = inventario_certificados.carregar(caminho_inventario)
            inventario_certificados.remover(dados, origem)
            inventario_certificados.gravar(caminho_inventario, dados)
            print(f"Inventário de certificados atualizado: {caminho_inventario} (commitar no qion-operacao).")
        print(f"Remoção concluída: {args.slug} ({args.dominio}). O cliente pode apagar o CNAME do próprio DNS.")
        return 0

    except _ERROS_CONHECIDOS as exc:
        _log.error(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
