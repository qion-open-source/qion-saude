#!/usr/bin/env python3
"""
QiON — Prova automatizada de provisionamento (Vultr): cria uma instância descartável numa conta do
cofre de operação, confere que o cloud-init termina, a release pedida sobe e o serviço responde, e
destrói tudo no `finally` (mesmo em falha ou Ctrl+C) — itens 19.9/19.16 do backlog. Sem --executar,
só planeja (permissões da API key, custo estimado contra o teto) sem criar nada.

Uso:
  # Planejamento (não cria nada):
  python deploy/prova_provisionamento_vultr.py --conta exemplo --release-tag v1.53.0

  # Execução (cria e destrói uma instância descartável "prova<AAAAMMDDhhmm>-prova"):
  python deploy/prova_provisionamento_vultr.py --conta exemplo --release-tag v1.53.0 --executar

Saída: 0 = planejamento OK (sem --executar) ou todas as verificações e a limpeza OK (com --executar);
1 = falta permissão/custo acima do teto (planejamento) ou alguma verificação falhou com limpeza OK;
2 = a limpeza falhou — RECURSO ÓRFÃO impresso com o id do recurso para remoção manual.
"""

import argparse
import base64
import datetime
import hashlib
import json
import logging
import math
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codigo_primeiro_acesso  # noqa: E402
import contas_provedor  # noqa: E402
import deploy_key_github  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402
import vultr_api  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("prova_provisionamento_vultr")

_DEPLOY_DIR = Path(__file__).resolve().parent
_TETO_USD_PADRAO = 0.05
_DURACAO_MAX_MIN_PADRAO = 45
_CHAVE_SSH_PADRAO = Path.home() / ".ssh" / "qion_deploy"
_OS_ID_UBUNTU_2204 = 1743
_HTTP_CODES_OK = {"200", "301", "302", "307", "308"}
_NOME_CHAVE_SSH_CONTA = "qion_deploy"
_DOMINIO_PROVA = "prova.invalid"
_SSH_CONNECT_TIMEOUT_S = 10
_SSH_RETRY_INTERVAL_S = 15

_CMD_ERRO_CLOUD_INIT = (
    "if test -r /var/log/cloud-init-output.log; then grep -c 'QION:' /var/log/cloud-init-output.log || true; "
    "else echo AUSENTE; fi"
)
_MARCADOR_PROVISIONAMENTO = "/var/lib/qion/provisionamento-concluido"
_CMD_ESTADO_PROVISIONAMENTO = (
    "if test -f /var/lib/qion/provisionamento-concluido; then echo CONCLUIDO; "
    "elif grep -qs 'QION:' /var/log/cloud-init-output.log "
    "|| grep -qs 'config-scripts-user: FAIL' /var/log/cloud-init.log; then echo FALHOU; "
    "else echo AGUARDANDO; fi"
)
_CMD_FALHA_SCRIPTS_USER = (
    "if test -r /var/log/cloud-init.log; then grep -c 'config-scripts-user: FAIL' /var/log/cloud-init.log "
    "|| true; else echo AUSENTE; fi"
)
_PROVISIONAMENTO_INTERVALO_S = 15
_DIAGNOSTICO = (
    ("cloud_init_status", "cloud-init status --long"),
    ("cloud_init_versao", "cloud-init --version"),
    ("user_data_recebido", "cd /var/lib/cloud/instance && wc -c < user-data.txt; sha256sum user-data.txt"),
    ("usuario_qion", "id qion"),
    ("arvore_opt", "ls -la /opt /opt/qion /opt/qion-ssh"),
    ("scripts_runcmd", "ls -la /var/lib/cloud/instance/scripts"),
    ("saida_cloud_init", "tail -n 80 /var/log/cloud-init-output.log"),
    ("erros_cloud_init", "grep -iE 'warning|error|traceback|fail' /var/log/cloud-init.log | tail -n 40"),
    ("schema", "cloud-init schema --system 2>&1 | tail -n 20"),
)
_DIAGNOSTICO_MAX_CHARS = 3000
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_LINHA_SENSIVEL_RE = re.compile(r"private key|secret|fernet|token", re.IGNORECASE)


class ProvaError(Exception):
    pass


def _slug_prova(agora: datetime.datetime) -> str:
    return f"prova{agora.strftime('%Y%m%d%H%M')}"


def _montar_plano(args: argparse.Namespace, provedor: str, regiao: str, plano_vultr: str, ram_mb, escolha: str) -> dict:
    plano = {
        "conta": args.conta,
        "provedor": provedor,
        "regiao": regiao,
        "plano_vultr": plano_vultr,
        "ram_mb": ram_mb,
        "escolha": escolha,
        "release_tag": args.release_tag,
    }
    if args.snapshot_id:
        plano["snapshot_id"] = args.snapshot_id
    else:
        plano["os_id"] = _OS_ID_UBUNTU_2204
    return plano


def _checar_planejamento(args: argparse.Namespace, dados_conta: dict) -> tuple[bool, dict]:
    chave = dados_conta["VULTR_API_KEY"]
    escolha_automatica = not args.regiao and not args.tamanho
    planos = vultr_api.listar_planos(chave)
    regiao, plano_vultr = vultr_api.resolver_regiao_plano(chave, args.regiao, args.tamanho, planos=planos)
    status_endpoints = vultr_api.verificar_permissoes(chave)
    dados_plano = vultr_api.plano_por_id(planos, plano_vultr)
    preco_hora = vultr_api.preco_hora(dados_plano)
    horas = math.ceil(args.duracao_max_min / 60)
    custo_estimado = round(preco_hora * horas, 4)
    ram_mb = dados_plano.get("ram")
    escolha = f"automática ({' → '.join(vultr_api.REGIOES_PREFERIDAS)})" if escolha_automatica else "manual"
    plano = _montar_plano(args, dados_conta["PROVEDOR"], regiao, plano_vultr, ram_mb, escolha)
    ok_permissoes = all(status == 200 for status in status_endpoints.values())
    ok_custo = custo_estimado <= args.teto_usd

    print("Plano de execução:")
    for endpoint, status in status_endpoints.items():
        print(f"  permissão {endpoint}: {status}")
    for chave_plano, valor in plano.items():
        print(f"  {chave_plano}: {valor}")
    print(f"  custo estimado: US$ {custo_estimado:.4f}  (teto: US$ {args.teto_usd:.2f})")
    if not ok_permissoes:
        print("FALHA: API key sem permissão em algum endpoint.")
    if not ok_custo:
        print("FALHA: custo estimado acima do teto.")

    return (ok_permissoes and ok_custo), {
        "custo_estimado_usd": custo_estimado,
        "plano": plano,
        "regiao": regiao,
        "plano_vultr": plano_vultr,
    }


def _tempo_restante_s(inicio: datetime.datetime, duracao_max_min: int, minimo_s: int = 30) -> int:
    decorrido = (datetime.datetime.now(datetime.UTC) - inicio).total_seconds()
    restante = duracao_max_min * 60 - decorrido
    return max(int(restante), minimo_s)


def _rodar_ssh(
    comando: str, ip: str, chave_privada: Path, known_hosts: Path, timeout: int
) -> subprocess.CompletedProcess:
    cmd = [
        "ssh",
        "-i",
        str(chave_privada),
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"UserKnownHostsFile={known_hosts}",
        "-o",
        "BatchMode=yes",
        "-o",
        f"ConnectTimeout={_SSH_CONNECT_TIMEOUT_S}",
        f"root@{ip}",
        comando,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def _aguardar_ssh_pronto(
    ip: str,
    chave_privada: Path,
    known_hosts: Path,
    tentativas: int,
    intervalo_s: int = _SSH_RETRY_INTERVAL_S,
    dormir=time.sleep,
) -> None:
    for _ in range(tentativas):
        try:
            r = _rodar_ssh("true", ip, chave_privada, known_hosts, _SSH_CONNECT_TIMEOUT_S)
            if r.returncode == 0:
                return
        except subprocess.TimeoutExpired:
            pass
        dormir(intervalo_s)
    raise ProvaError(f"SSH em {ip} não ficou pronto após {tentativas} tentativas.")


def _redigir(texto: str) -> str:
    linhas = []
    for linha in texto.splitlines():
        if _LINHA_SENSIVEL_RE.search(linha):
            linhas.append("<linha redigida>")
        else:
            linhas.append(_IPV4_RE.sub("<ip>", linha))
    return "\n".join(linhas)


def _diagnostico(ip: str, chave_privada: Path, known_hosts: Path) -> dict:
    resultado: dict[str, dict] = {}
    for nome, comando in _DIAGNOSTICO:
        try:
            r = _rodar_ssh(comando, ip, chave_privada, known_hosts, 30)
            resultado[nome] = {"rc": r.returncode, "saida": _redigir(r.stdout + r.stderr)[-_DIAGNOSTICO_MAX_CHARS:]}
        except Exception as exc:
            resultado[nome] = {"erro": _redigir(str(exc))}
    return resultado


def _aguardar_provisionamento(
    ip: str, chave_privada: Path, known_hosts: Path, inicio: datetime.datetime, duracao_max_min: int
) -> str:
    limite = inicio + datetime.timedelta(minutes=duracao_max_min)
    while True:
        r = _rodar_ssh(_CMD_ESTADO_PROVISIONAMENTO, ip, chave_privada, known_hosts, 30)
        estado = r.stdout.strip()
        if estado in ("CONCLUIDO", "FALHOU"):
            return estado
        proxima = datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=_PROVISIONAMENTO_INTERVALO_S)
        if proxima >= limite:
            return "TEMPO_ESGOTADO"
        time.sleep(_PROVISIONAMENTO_INTERVALO_S)


def _verificacoes(
    ip: str, chave_privada: Path, known_hosts: Path, inicio: datetime.datetime, duracao_max_min: int, release_tag: str
) -> dict:
    resultados: dict[str, dict] = {}

    r = _rodar_ssh(
        "cloud-init status --wait", ip, chave_privada, known_hosts, _tempo_restante_s(inicio, duracao_max_min)
    )
    resultados["cloud_init_terminou"] = {"ok": r.returncode == 0, "status": r.stdout.strip()[-200:]}

    estado = _aguardar_provisionamento(ip, chave_privada, known_hosts, inicio, duracao_max_min)
    resultados["provisionamento_concluido"] = {"ok": estado == "CONCLUIDO", "estado": estado}

    r = _rodar_ssh("test -d /opt/qion/.git", ip, chave_privada, known_hosts, 30)
    resultados["clone_presente"] = {"ok": r.returncode == 0}

    r = _rodar_ssh("sudo -u qion git -C /opt/qion describe --tags", ip, chave_privada, known_hosts, 30)
    tag_obtida = r.stdout.strip()
    resultados["release_correta"] = {
        "ok": r.returncode == 0 and tag_obtida == release_tag,
        "obtido": tag_obtida,
        "erro": _redigir(r.stderr.strip())[-_DIAGNOSTICO_MAX_CHARS:],
    }

    r = _rodar_ssh("systemctl is-active qion", ip, chave_privada, known_hosts, 30)
    resultados["servico_ativo"] = {"ok": r.stdout.strip() == "active"}

    r = _rodar_ssh("nginx -t", ip, chave_privada, known_hosts, 30)
    resultados["nginx_ok"] = {"ok": r.returncode == 0}

    r = _rodar_ssh("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/", ip, chave_privada, known_hosts, 30)
    codigo = r.stdout.strip()
    resultados["http_responde"] = {"ok": codigo in _HTTP_CODES_OK, "http_code": codigo}

    r = _rodar_ssh("ufw status", ip, chave_privada, known_hosts, 30)
    regras_443 = [linha for linha in r.stdout.splitlines() if linha.startswith("443/tcp")]
    resultados["firewall_https_cloudflare"] = {
        "ok": "Status: active" in r.stdout and bool(regras_443) and not any("Anywhere" in x for x in regras_443),
        "regras_443": len(regras_443),
    }

    r = _rodar_ssh(_CMD_ERRO_CLOUD_INIT, ip, chave_privada, known_hosts, 30)
    resultados["sem_erro_cloud_init"] = {"ok": r.stdout.strip() == "0"}

    r = _rodar_ssh(_CMD_FALHA_SCRIPTS_USER, ip, chave_privada, known_hosts, 30)
    resultados["sem_falha_scripts_user"] = {"ok": r.stdout.strip() == "0"}

    return resultados


def _escrever_relatorio(slug: str, relatorio: dict) -> Path:
    destino = _DEPLOY_DIR / f"_gerado_prova-{slug}.json"
    destino.write_text(json.dumps(relatorio, indent=2, ensure_ascii=False), encoding="utf-8")
    _log.info("Relatório gravado em %s", destino)
    return destino


def _executar(args: argparse.Namespace, dados_conta: dict, info_planejamento: dict) -> int:
    chave_vultr = dados_conta["VULTR_API_KEY"]
    regiao = info_planejamento["regiao"]
    plano_vultr = info_planejamento["plano_vultr"]
    inicio = datetime.datetime.now(datetime.UTC)
    slug_prova = _slug_prova(inicio)
    nome_instancia = f"{slug_prova}-prova"

    relatorio = {
        "conta": args.conta,
        "provedor": "vultr",
        "release_tag": args.release_tag,
        "regiao": regiao,
        "plano_vultr": plano_vultr,
        "snapshot_id": args.snapshot_id or None,
        "os_id": None if args.snapshot_id else _OS_ID_UBUNTU_2204,
        "origin_ca": "autoassinado",
        "custo_estimado_usd": info_planejamento["custo_estimado_usd"],
        "inicio": inicio.isoformat(),
        "fim": None,
        "instance_id": None,
        "verificacoes": {},
        "limpeza": {},
    }

    repo = deploy_key_github.repo_git()
    chave_id: int | None = None
    instance_id: str | None = None
    known_hosts_tmp: Path | None = None
    ip: str | None = None
    saida = 1

    chave_ssh_privada = Path(args.chave_ssh).expanduser()
    chave_ssh_publica = chave_ssh_privada.with_name(chave_ssh_privada.name + ".pub")

    try:
        chave_privada, chave_publica = deploy_key_github.gerar_par_chave(nome_instancia)
        known_hosts_github = deploy_key_github.known_hosts_github(httpx)
        admin_secret = secrets.token_hex(32)
        wapp_fernet_key = Fernet.generate_key().decode()

        cert_autoassinado_pem, chave_autoassinada_pem = origin_ca_cloudflare.gerar_autoassinado(
            origin_ca_cloudflare.hostname_interno(slug_prova)
        )

        cloud_init = provisionamento_comum.gerar_cloud_init(
            slug_prova,
            args.release_tag,
            "prova@qion.invalid",
            admin_secret,
            wapp_fernet_key,
            _DOMINIO_PROVA,
            deploy_key_github.url_git_ssh(repo),
            chave_privada,
            known_hosts_github,
            cert_autoassinado_pem,
            chave_autoassinada_pem,
            primeiro_acesso_hash=codigo_primeiro_acesso.gerar()[1],
        )

        chave_id = deploy_key_github.registrar_deploy_key(repo, nome_instancia, chave_publica)

        ssh_key_id = vultr_api.resolver_chave_ssh(chave_vultr, _NOME_CHAVE_SSH_CONTA, chave_ssh_publica)

        dados_user_data = cloud_init.encode("utf-8")
        relatorio["user_data"] = {"bytes": len(dados_user_data), "sha256": hashlib.sha256(dados_user_data).hexdigest()}

        instance_id = vultr_api.criar_instancia(
            chave_vultr,
            nome=nome_instancia,
            regiao=regiao,
            plano=plano_vultr,
            ssh_key_id=ssh_key_id,
            user_data_b64=base64.b64encode(dados_user_data).decode(),
            snapshot_id=args.snapshot_id or None,
        )
        relatorio["instance_id"] = instance_id

        try:
            fd, nome_tmp = tempfile.mkstemp(suffix="-known_hosts")
            os.close(fd)
            known_hosts_tmp = Path(nome_tmp)

            ip = vultr_api.aguardar_instancia(
                chave_vultr, instance_id, tentativas=args.duracao_max_min * 4, intervalo_s=15
            )
            _aguardar_ssh_pronto(ip, chave_ssh_privada, known_hosts_tmp, tentativas=args.duracao_max_min * 4)
            resultados = _verificacoes(
                ip, chave_ssh_privada, known_hosts_tmp, inicio, args.duracao_max_min, args.release_tag
            )
            relatorio["verificacoes"] = resultados
            saida = 0 if all(item["ok"] for item in resultados.values()) else 1
            if saida != 0:
                relatorio["diagnostico"] = _diagnostico(ip, chave_ssh_privada, known_hosts_tmp)
        except Exception as exc:
            _log.error("Verificação da prova falhou: %s", exc)
            relatorio["verificacoes"] = {"erro": str(exc)}
            saida = 1
            if ip is not None:
                relatorio["diagnostico"] = _diagnostico(ip, chave_ssh_privada, known_hosts_tmp)

    except Exception as exc:
        _log.error("Prova falhou antes de concluir a criação: %s", exc)
        relatorio.setdefault("verificacoes", {})["erro_preparo"] = str(exc)
        saida = 1

    finally:
        limpeza: dict[str, bool] = {}
        if instance_id:
            try:
                confirmado = vultr_api.destruir_instancia(chave_vultr, instance_id)
            except Exception as exc:
                confirmado = False
                _log.error("Falha ao destruir a instância %s: %s", instance_id, exc)
            limpeza["instancia_destruida"] = confirmado
            if not confirmado:
                print(f"RECURSO ÓRFÃO: instância Vultr id={instance_id} não confirmada como destruída.")
        if chave_id is not None:
            removida = deploy_key_github.remover_deploy_key(repo, chave_id)
            limpeza["deploy_key_removida"] = removida
            if not removida:
                print(f"RECURSO ÓRFÃO: deploy key id={chave_id} em {repo} não removida.")
        if known_hosts_tmp is not None and known_hosts_tmp.exists():
            known_hosts_tmp.unlink()
            limpeza["known_hosts_apagado"] = True

        relatorio["limpeza"] = limpeza
        relatorio["fim"] = datetime.datetime.now(datetime.UTC).isoformat()
        _escrever_relatorio(slug_prova, relatorio)

        limpeza_ok = limpeza.get("instancia_destruida", True) and limpeza.get("deploy_key_removida", True)
        if not limpeza_ok:
            saida = 2

    return saida


def main() -> int:
    provisionamento_comum.preparar_console()

    parser = argparse.ArgumentParser(description="Prova automatizada de provisionamento QiON (Vultr).")
    parser.add_argument("--conta", required=True, help="Nome da conta no cofre de operação")
    parser.add_argument("--release-tag", required=True, help="Tag do repositório qion a validar, ex.: v1.53.0")
    parser.add_argument("--snapshot-id", default="", help="Snapshot ID da conta (opcional)")
    parser.add_argument(
        "--regiao", default="", help="Vazio = escolha automática (2 GB primeiro, regiões sao -> scl -> mia)"
    )
    parser.add_argument(
        "--tamanho", default="", help="Vazio = escolha automática (2 GB primeiro, regiões sao -> scl -> mia)"
    )
    parser.add_argument("--teto-usd", type=float, default=_TETO_USD_PADRAO)
    parser.add_argument("--duracao-max-min", type=int, default=_DURACAO_MAX_MIN_PADRAO)
    parser.add_argument(
        "--chave-ssh", default=str(_CHAVE_SSH_PADRAO), help="Chave privada SSH (a pública é <chave>.pub)"
    )
    parser.add_argument("--executar", action="store_true", help="Cria e destrói uma instância descartável")
    args = parser.parse_args()

    try:
        dados_conta = contas_provedor.carregar_conta(args.conta)
    except contas_provedor.ContaError as exc:
        _log.error(str(exc))
        return 1
    if dados_conta["PROVEDOR"] != "vultr":
        _log.error("A conta %s não é 'vultr' — a prova automatizada é só Vultr por enquanto.", args.conta)
        return 1

    try:
        ok_planejamento, info_planejamento = _checar_planejamento(args, dados_conta)
    except vultr_api.VultrError as exc:
        _log.error(str(exc))
        return 1

    if not args.executar:
        return 0 if ok_planejamento else 1
    if not ok_planejamento:
        print("Planejamento falhou — nada foi criado.")
        return 1

    return _executar(args, dados_conta, info_planejamento)


if __name__ == "__main__":
    sys.exit(main())
