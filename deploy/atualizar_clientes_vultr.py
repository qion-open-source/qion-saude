#!/usr/bin/env python3
"""
QiON — Rolling update de clientes provisionados na Vultr.

Aplica uma release nova a uma lista de clientes (instâncias criadas por
deploy/provisionar_cliente_vultr.py), via SSH: git fetch, confere o segredo de sessão com o
deploy/conferir_segredo_de_sessao.py da tag nova (item 19.165), checkout da tag, reinstala
dependências, reinicia o serviço systemd, recopia o deploy/nginx-http.conf para o nginx
(deploy/atualizar-nginx-conf.sh, com nginx -t) e confirma /identity/login == 200. Cada cliente é
tratado de forma independente — falha em um não interrompe os demais, sem rollback
automático (docs/runbook_deploy_multicliente_vultr.md, Fase 5).

Uso:
  python deploy/atualizar_clientes_vultr.py --clientes-json clientes.json --release-tag v1.25.0

Formato de clientes.json:
  [{"slug": "exemplo", "ip": "203.0.113.10", "hostname": "app.exemplo.com.br"}, ...]

Pré-requisitos: `ssh` no PATH, chave privada com acesso root às instâncias (mesma
`~/.ssh/qion_deploy` do runbook); `httpx` (já é dependência do projeto, requirements.txt).
"""

import argparse
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provisionamento_comum  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("atualizar_clientes_vultr")

_SSH_KEY_PADRAO = "~/.ssh/qion_deploy"
# Servidor que não responde: o ssh desiste da conexão em 15 s em vez de esperar o limite do sistema.
_SSH_CONNECT_TIMEOUT_S = 15
# Rota leve, sem login, que responde 200; o QiON não tem rota de saúde própria.
_ROTA_CONFERENCIA = "/identity/login"
# Tag anterior ao item 1.88 não tem o script; nesse caso a atualização segue sem mexer no nginx.
_ATUALIZAR_NGINX = (
    "if [ -f /opt/qion/deploy/atualizar-nginx-conf.sh ]; then bash /opt/qion/deploy/atualizar-nginx-conf.sh; "
    "else echo 'Versao sem deploy/atualizar-nginx-conf.sh: nginx nao atualizado'; fi"
)
_CONFERIDOR = "deploy/conferir_segredo_de_sessao.py"


class AtualizacaoError(Exception):
    """Erro ao atualizar um cliente — capturado por cliente, não interrompe o lote."""


def _ler_clientes(caminho: Path) -> list[dict]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    for cliente in dados:
        for campo in ("slug", "ip", "hostname"):
            if campo not in cliente:
                raise AtualizacaoError(f"Cliente sem campo obrigatório '{campo}': {cliente}")
    return dados


def _rodar_ssh(ip: str, comando: str, ssh_key: str) -> str:
    cmd = [
        "ssh",
        "-i",
        ssh_key,
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"ConnectTimeout={_SSH_CONNECT_TIMEOUT_S}",
        f"root@{ip}",
        comando,
    ]
    resultado = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if resultado.returncode != 0:
        raise AtualizacaoError(f"SSH falhou em {ip}: {resultado.stderr.strip()}")
    return resultado.stdout.strip()


def _conferir_segredo(release_tag: str) -> str:
    # Tag anterior ao item 19.165 não tem o conferidor; nesse caso a atualização segue sem conferir.
    objeto = f"{release_tag}:{_CONFERIDOR}"
    return (
        f"if sudo -u qion git cat-file -e {objeto} 2>/dev/null; then "
        f"sudo -u qion git show {objeto} | sudo -u qion venv/bin/python -I - /opt/qion/.env; "
        f"else echo 'Versao sem {_CONFERIDOR}: segredo de sessao nao conferido'; fi"
    )


def _atualizar_release(ip: str, release_tag: str, ssh_key: str) -> None:
    comando = (
        "cd /opt/qion && sudo -u qion git fetch --tags && "
        f"{_conferir_segredo(release_tag)} && "
        f"sudo -u qion git checkout {release_tag} && "
        "sudo -u qion venv/bin/pip install -r requirements.txt && "
        f"systemctl restart qion && {_ATUALIZAR_NGINX}"
    )
    _rodar_ssh(ip, comando, ssh_key)


def _verificar_health(hostname: str, tentativas: int = 5, intervalo_s: int = 3) -> bool:
    for i in range(tentativas):
        try:
            resp = httpx.get(f"https://{hostname}{_ROTA_CONFERENCIA}", timeout=10)
            if resp.status_code == 200:
                return True
            _log.warning("Tentativa %d/%d — %s respondeu %d", i + 1, tentativas, _ROTA_CONFERENCIA, resp.status_code)
        except httpx.HTTPError as exc:
            _log.warning("Tentativa %d/%d — erro de rede: %s", i + 1, tentativas, exc)
        time.sleep(intervalo_s)
    return False


def _atualizar_cliente(cliente: dict, release_tag: str, ssh_key: str) -> bool:
    slug = cliente["slug"]
    try:
        _log.info("[%s] Atualizando para %s...", slug, release_tag)
        _atualizar_release(cliente["ip"], release_tag, ssh_key)
    except AtualizacaoError as exc:
        _log.error("[%s] FALHA -- %s", slug, exc)
        return False

    if _verificar_health(cliente["hostname"]):
        _log.info("[%s] OK -- %s respondeu 200.", slug, _ROTA_CONFERENCIA)
        return True
    _log.error("[%s] FALHA -- %s não respondeu 200 após o restart.", slug, _ROTA_CONFERENCIA)
    return False


def main() -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(description="Aplica rolling update de release a clientes Vultr, por SSH.")
    parser.add_argument("--clientes-json", required=True, help="Caminho do JSON com a lista de clientes.")
    parser.add_argument("--release-tag", required=True, help="Tag de release do repositório qion a implantar.")
    parser.add_argument("--ssh-key", default=_SSH_KEY_PADRAO, help="Chave SSH privada usada para conectar.")
    args = parser.parse_args()

    try:
        clientes = _ler_clientes(Path(args.clientes_json))
    except AtualizacaoError as exc:
        _log.error(str(exc))
        return 1

    sucesso: list[str] = []
    falha: list[str] = []
    for cliente in clientes:
        if _atualizar_cliente(cliente, args.release_tag, args.ssh_key):
            sucesso.append(cliente["slug"])
        else:
            falha.append(cliente["slug"])

    print("\n" + "=" * 60)
    print(f" Sucesso: {len(sucesso)}  {sucesso}")
    print(f" Falha:   {len(falha)}  {falha}")
    print("=" * 60)
    return 1 if falha else 0


if __name__ == "__main__":
    sys.exit(main())
