#!/usr/bin/env python3
"""
QiON — Provisionamento de instância dedicada para um cliente novo (DigitalOcean).

Fora da oferta a cliente novo da QiON, que usa só a Vultr (contrato de prestação de serviços, §3.4,
deploy/provisionar_cliente_vultr.py). Segue mantido como suporte técnico, para quem implanta o QiON por conta
própria (docs/runbook_deploy_multicliente.md).

Automatiza o Deploy Multi-Cliente descrito em docs/runbook_deploy_multicliente.md, Fase 3:
  1. Emite um certificado Origin CA próprio do cliente (deploy/origin_ca_cloudflare.py), só para
     `<slug>.origins.qion.site` — isolamento total entre clientes (item 19.32).
  2. Gera o cloud-init do cliente a partir do template (deploy/cloud-init-cliente.yaml.tmpl).
  3. Cria a Droplet, a partir do snapshot da conta (se --snapshot-id) ou de um Ubuntu 22.04 limpo
     (via doctl).
  4. Cria o registro A com proxy `<slug>.origins.qion.site` -> IP da Droplet na zona qion.site e
     cadastra o Custom Hostname (Cloudflare for SaaS) com esse hostname como custom_origin_server
     (a Cloudflare não aceita IP) — item 19.36.
  5. Aguarda (poll) o certificado do Custom Hostname ficar "active".
  6. Imprime o CNAME que o cliente deve criar no próprio DNS.
Qualquer falha antes do fim do passo 4 desfaz, na ordem inversa, o que já foi criado (a Droplet, se
já criada, sai como RECURSO ÓRFÃO para remoção manual).

Uso:
  # Planejamento (não cria nada): Cloudflare e nomes livres; região/tamanho/imagem do doctl.
  python deploy/provisionar_cliente.py \
      --conta exemplo \
      --slug exemplo \
      --dominio app.exemplo.com.br \
      --contato-email contato@exemplo.com.br \
      --release-tag v1.53.0
      # --snapshot-id <snapshot-id-da-conta>   (opcional — conta com várias instâncias)

  # Execução (cria recursos; só com aprovação explícita de Augusto, CLAUDE.md): o mesmo comando com --executar.

  # Só checar o Custom Hostname já cadastrado e o acesso a https://<dominio>/ (sem criar Droplet, sem --conta):
  python deploy/provisionar_cliente.py --apenas-poll --slug exemplo --dominio app.exemplo.com.br

Credenciais: cada cliente tem a própria conta no provedor (item 19.16).
--conta seleciona o arquivo cifrado do cofre de operação
(deploy/contas_provedor.py) que fornece DIGITALOCEAN_TOKEN, passado ao `doctl` só no `env` do
subprocesso (nunca na linha de comando); as credenciais da Cloudflare da própria QiON (CF_API_TOKEN,
CF_ZONE_ID) vêm do cofre de operação (plataforma/.env.cloudflare.enc), a mesma conta Cloudflare para
todos os clientes. Nunca hardcode em arquivo versionado.

Pré-requisitos: `doctl` instalado; `httpx` (já é dependência do projeto, requirements.txt); `sops`/
`age` e o repositório privado `qion-operacao` (docs/runbook_gestao_segredos.md).
"""

import argparse
import logging
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codigo_primeiro_acesso  # noqa: E402
import contas_provedor  # noqa: E402
import deploy_key_github  # noqa: E402
import inventario_certificados  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("provisionar_cliente")

_REGIAO_PADRAO = "nyc1"
_TAMANHO_PADRAO = "s-1vcpu-2gb"
_IMAGEM_PADRAO = "ubuntu-22-04-x64"
_SSH_KEY_PADRAO = "qion-deploy"

ProvisionamentoError = provisionamento_comum.ProvisionamentoError


def _planejar(args: argparse.Namespace, cf_token: str, zone_id: str, origem: str) -> bool:
    cloudflare = origin_ca_cloudflare.verificar_configuracao(cf_token, zone_id)
    livres = provisionamento_comum.checar_cloudflare_livre(cf_token, zone_id, args.dominio, origem)
    checagens = {f"Cloudflare {nome}": item["ok"] for nome, item in cloudflare.items()}
    checagens.update({f"Cloudflare {nome}": livre for nome, livre in livres.items()})
    print("Plano de provisionamento (DigitalOcean):")
    print(f"  conta: {args.conta}   slug: {args.slug}   domínio: {args.dominio}   release: {args.release_tag}")
    print(f"  região: {args.regiao}   tamanho: {args.tamanho}   imagem: {args.snapshot_id or _IMAGEM_PADRAO}")
    print(f"  origem: {origem}   CNAME do cliente: {args.dominio} -> {provisionamento_comum.FALLBACK_ORIGIN}")
    for nome, ok in checagens.items():
        print(f"  {'OK' if ok else 'FALHA'}  {nome}")
    return all(checagens.values())


def _rodar_doctl(*args: str, token: str | None = None) -> str:
    """Executa `doctl` e retorna stdout; levanta ProvisionamentoError em falha.

    O token, quando informado, vai só no `env` do subprocesso — nunca na linha de comando (que
    aparece em lista de processos) nem em log.
    """
    cmd = ["doctl", *args]
    _log.info("doctl %s", " ".join(args))
    env = dict(os.environ)
    if token:
        env["DIGITALOCEAN_ACCESS_TOKEN"] = token
    resultado = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if resultado.returncode != 0:
        raise ProvisionamentoError(f"doctl falhou: {resultado.stderr.strip()}")
    return resultado.stdout.strip()


def _criar_droplet(
    slug: str, token: str, snapshot_id: str, cloud_init_path: Path, regiao: str, tamanho: str
) -> tuple[str, str]:
    nome = f"{slug}-qion"
    imagem = snapshot_id or _IMAGEM_PADRAO
    _rodar_doctl(
        "compute",
        "droplet",
        "create",
        nome,
        "--image",
        imagem,
        "--region",
        regiao,
        "--size",
        tamanho,
        "--ssh-keys",
        _SSH_KEY_PADRAO,
        "--user-data-file",
        str(cloud_init_path),
        "--wait",
        "--format",
        "ID,PublicIPv4",
        "--no-header",
        token=token,
    )
    saida = _rodar_doctl(
        "compute",
        "droplet",
        "list",
        "--format",
        "ID,PublicIPv4",
        "--no-header",
        token=token,
    )
    for linha in saida.splitlines():
        partes = linha.split()
        if len(partes) == 2:
            droplet_id, ip = partes
            # Confirma que é a droplet recém-criada checando o nome via get
            info = _rodar_doctl("compute", "droplet", "get", droplet_id, "--format", "Name", "--no-header", token=token)
            if info.strip() == nome:
                return droplet_id, ip
    raise ProvisionamentoError(f"Não foi possível localizar o IP da droplet {nome} recém-criada.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Provisiona uma instância QiON dedicada para um cliente novo.")
    parser.add_argument("--conta", help="Nome da conta no cofre de operação (obrigatório, exceto em --apenas-poll)")
    parser.add_argument(
        "--slug", required=True, help="Identificador curto do cliente (sem espaços/acentos), ex.: exemplo"
    )
    parser.add_argument(
        "--dominio", help="Domínio público do cliente, ex.: app.exemplo.com.br (obrigatório exceto em --apenas-poll)"
    )
    parser.add_argument("--contato-email", default="", help="E-mail de contato do cliente (Nominatim/geocodificação)")
    parser.add_argument("--release-tag", default="", help="Tag do repositório qion a implantar, ex.: v1.53.0")
    parser.add_argument(
        "--snapshot-id",
        default="",
        help="Snapshot ID da imagem-base da conta (opcional — otimização para conta com várias instâncias)",
    )
    parser.add_argument("--regiao", default=_REGIAO_PADRAO)
    parser.add_argument("--tamanho", default=_TAMANHO_PADRAO)
    parser.add_argument(
        "--apenas-poll",
        action="store_true",
        help="Só verifica o Custom Hostname já cadastrado e o acesso a https://<dominio>/, sem criar nada",
    )
    parser.add_argument("--executar", action="store_true", help="Cria os recursos (sem ele, só planeja)")
    args = parser.parse_args()
    provisionamento_comum.preparar_console()

    try:
        cf = contas_provedor.carregar_cloudflare()
        cf_token, zone_id = cf["CF_API_TOKEN"], cf["CF_ZONE_ID"]

        if args.apenas_poll:
            if not args.dominio:
                raise ProvisionamentoError(
                    "--dominio é obrigatório mesmo em --apenas-poll (para localizar o Custom Hostname)."
                )
            hostname_id = provisionamento_comum.buscar_custom_hostname_id(cf_token, zone_id, args.dominio)
            status = provisionamento_comum.poll_status(cf_token, zone_id, hostname_id, _log, tentativas=1)
            _log.info("Status atual: %s", status)
            if status != "active":
                return 1
            codigo = provisionamento_comum.verificar_acesso_externo(args.dominio, _log, tentativas=1)
            return 0 if codigo in provisionamento_comum.HTTP_ACESSO_OK else 1

        for obrigatorio, nome in (
            (args.conta, "--conta"),
            (args.dominio, "--dominio"),
            (args.release_tag, "--release-tag"),
        ):
            if not obrigatorio:
                raise ProvisionamentoError(f"{nome} é obrigatório para provisionar um cliente novo.")

        dados_conta = contas_provedor.carregar_conta(args.conta)
        if dados_conta["PROVEDOR"] != "digitalocean":
            raise ProvisionamentoError(
                f"A conta {args.conta} é do provedor {dados_conta['PROVEDOR']!r}, não 'digitalocean' "
                "(use deploy/provisionar_cliente_vultr.py para Vultr)."
            )
        do_token = dados_conta["DIGITALOCEAN_TOKEN"]
        sni_interno = origin_ca_cloudflare.hostname_interno(args.slug)
        ok_plano = _planejar(args, cf_token, zone_id, sni_interno)
        if not args.executar:
            return 0 if ok_plano else 1
        if not ok_plano:
            print("Planejamento falhou — nada foi criado.")
            return 1

        admin_secret = secrets.token_hex(32)
        codigo_acesso, hash_acesso = codigo_primeiro_acesso.gerar()
        wapp_fernet_key = Fernet.generate_key().decode()
        origin_chave_pem, origin_csr_pem = origin_ca_cloudflare.gerar_chave_e_csr(sni_interno)

        desfazer = provisionamento_comum.Desfazer(_log)
        try:
            cert_id, origin_cert_pem = origin_ca_cloudflare.emitir_certificado(cf_token, sni_interno, origin_csr_pem)
            desfazer.registrar(
                f"origin-ca id={cert_id} (hostname {sni_interno})",
                lambda: origin_ca_cloudflare.revogar_certificado(cf_token, cert_id),
            )
            _log.info("Certificado Origin CA emitido: hostname=%s id=%s", sni_interno, cert_id)

            repo = deploy_key_github.repo_git()
            titulo_chave = f"{args.slug}-qion"
            chave_privada, chave_publica = deploy_key_github.gerar_par_chave(titulo_chave)
            known_hosts = deploy_key_github.known_hosts_github(httpx)

            cloud_init = provisionamento_comum.gerar_cloud_init(
                args.slug,
                args.release_tag,
                args.contato_email,
                admin_secret,
                wapp_fernet_key,
                args.dominio,
                deploy_key_github.url_git_ssh(repo),
                chave_privada,
                known_hosts,
                origin_cert_pem,
                origin_chave_pem,
                primeiro_acesso_hash=hash_acesso,
            )

            chave_id = deploy_key_github.registrar_deploy_key(repo, titulo_chave, chave_publica)
            desfazer.registrar(
                f"deploy-key id={chave_id} (repo {repo})",
                lambda: deploy_key_github.remover_deploy_key(repo, chave_id),
            )
            _log.info("Deploy key %s registrada em %s (id=%s).", titulo_chave, repo, chave_id)

            _log.info(
                "Criando droplet %s-qion (conta %s, snapshot=%s)...", args.slug, args.conta, args.snapshot_id or "—"
            )
            fd, nome_tmp = tempfile.mkstemp(suffix="-cloud-init.yaml")
            cloud_init_path = Path(nome_tmp)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as arquivo:
                    arquivo.write(cloud_init)
                droplet_id, ip = _criar_droplet(
                    args.slug, do_token, args.snapshot_id, cloud_init_path, args.regiao, args.tamanho
                )
            finally:
                cloud_init_path.unlink(missing_ok=True)
            # Sem rotina de destruição de Droplet neste script: se o passo seguinte falhar, ela sai como órfã.
            desfazer.registrar(f"droplet id={droplet_id} (conta {args.conta})", lambda: False)
            _log.info("Droplet criada: id=%s ip=%s", droplet_id, ip)
            hostname_id = provisionamento_comum.ligar_cloudflare(
                cf_token, zone_id, args.dominio, sni_interno, ip, desfazer, _log
            )
        except Exception:
            desfazer.executar()
            raise

        inventario_ok = inventario_certificados.registrar_provisionamento_ou_avisar(
            sni_interno,
            cert_id,
            origin_cert_pem,
            "digitalocean",
            args.conta,
            str(droplet_id),
            f"{args.slug}-qion",
            args.dominio,
            hostname_id,
        )

        _log.info("Aguardando o cliente criar o CNAME e o certificado ficar ativo (pode levar minutos)...")
        status = provisionamento_comum.poll_status(cf_token, zone_id, hostname_id, _log)
        codigo = None
        if status == "active":
            _log.info("Conferindo o acesso externo a https://%s/ (o cloud-init pode levar minutos)...", args.dominio)
            codigo = provisionamento_comum.verificar_acesso_externo(args.dominio, _log)

        print("\n" + "=" * 60)
        print(f" Conta: {args.conta}   Cliente: {args.slug}")
        print(f" Droplet: {droplet_id}  IP: {ip}")
        print(f" Domínio: {args.dominio}")
        print(f" Status SSL do Custom Hostname: {status}")
        print(f" Deploy key (somente-leitura) em {repo}: {titulo_chave}  id: {chave_id}")
        print(f" Certificado Origin CA ({sni_interno}) id: {cert_id}")
        situacao = "atualizado — commitar o qion-operacao" if inventario_ok else "NÃO atualizado (ver aviso acima)"
        print(f" Inventário de certificados: {situacao}")
        print(f" Origem na Cloudflare: {sni_interno} (registro A com proxy)")
        print(" QUION_ADMIN_SECRET: gravado só no .env da instância (não exibido)")
        print(f" Código de primeiro acesso (uso único; entregar ao administrador do cliente): {codigo_acesso}")
        if status == "active":
            print(f" Acesso externo https://{args.dominio}/: {codigo if codigo is not None else 'sem resposta'}")
        print()
        if status != "active":
            print(" Peça ao cliente para criar, no DNS que já usa, o registro:")
            print(f"   Tipo: CNAME   Nome: (o subdomínio escolhido)   Valor: {provisionamento_comum.FALLBACK_ORIGIN}")
            print()
            print(" AVISO: certificado ainda não está 'active'. Reexecute com --apenas-poll")
            print("        depois que o cliente confirmar a criação do CNAME:")
            print(
                f"        python deploy/provisionar_cliente.py --apenas-poll --slug {args.slug} "
                f"--dominio {args.dominio}"
            )
        elif codigo not in provisionamento_comum.HTTP_ACESSO_OK:
            print(" AVISO: o site não respondeu 200 nem redirect. Os recursos foram mantidos; siga o checklist")
            print("        de go-live do runbook (cloud-init, ufw, nginx e serviço qion) e reexecute com")
            print("        --apenas-poll para conferir de novo.")
            print("=" * 60)
            return 1
        print("=" * 60)
        return 0

    except (
        ProvisionamentoError,
        contas_provedor.ContaError,
        origin_ca_cloudflare.OriginCaError,
        deploy_key_github.DeployKeyError,
    ) as exc:
        _log.error(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
