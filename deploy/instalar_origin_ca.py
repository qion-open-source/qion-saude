#!/usr/bin/env python3
"""
QiON — Instala (ou rotaciona) o certificado Origin CA da Cloudflare num host que já existe.

As instâncias de cliente recebem o certificado pelo cloud-init (deploy/provisionar_cliente*.py);
este script cobre o que o cloud-init não alcança: o `qion-app` (app.qion.site), que passou a usar Origin CA,
e a reemissão do certificado de um cliente (chave comprometida, revogação por engano, vencimento).
Emite um certificado ECDSA P-256 só para o hostname dado (deploy/origin_ca_cloudflare.py),
com a chave gerada em memória e enviada por SSH (stdin do ssh, nunca na linha de comando, nunca em disco
local), troca os arquivos em /etc/ssl/qion-origin/ com backup, valida `nginx -t`, recarrega o nginx e confere
no próprio servidor que o serial servido é o do certificado novo. Qualquer falha restaura o backup e revoga o
certificado novo. O certificado antigo (--revogar-anterior) só é revogado depois da conferência.

Uso:
  # Planejamento (padrão, só leitura): token, SSH, nginx -t, certificado servido hoje, diff do site.
  python deploy/instalar_origin_ca.py --hostname app.qion.site --ip <ip> --aplicar-nginx

  # Execução (emite certificado e altera o servidor; só com aprovação explícita de Augusto, CLAUDE.md).
  python deploy/instalar_origin_ca.py --hostname app.qion.site --ip <ip> --aplicar-nginx \
      --revogar-anterior <cert_id> --executar

  # Rotação num cliente: o nginx dele já lê /etc/ssl/qion-origin/, então sem --aplicar-nginx.
  python deploy/instalar_origin_ca.py --hostname <slug>.origins.qion.site --ip <ip> \
      --revogar-anterior <cert_id antigo> --executar

--aplicar-nginx também instala deploy/nginx.conf (com o domínio trocado) em sites-available/qion e ativa o
site. Credenciais: CF_API_TOKEN e CF_ZONE_ID do cofre de operação (deploy/contas_provedor.py); nada é impresso.
Depois do sucesso, o inventário de certificados do qion-operacao é atualizado (commitar lá).
"""

import argparse
import datetime
import difflib
import ipaddress
import logging
import re
import subprocess
import sys
import time
from pathlib import Path

from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contas_provedor  # noqa: E402
import inventario_certificados  # noqa: E402
import origin_ca_cloudflare  # noqa: E402
import provisionamento_comum  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("instalar_origin_ca")

_NGINX_CONF = Path(__file__).resolve().parent / "nginx.conf"
_DOMINIO_MODELO = "qion.seudominio.com.br"
_HOST_RE = re.compile(r"^[a-z0-9.-]+\.qion\.site$")
_DIR_CERT = "/etc/ssl/qion-origin"
_ORIGIN = f"{_DIR_CERT}/origin.pem"
_CHAVE = f"{_DIR_CERT}/origin-key.pem"
_SITE = "/etc/nginx/sites-available/qion"
_SITE_ATIVO = "/etc/nginx/sites-enabled/qion"
_SITE_PADRAO = "/etc/nginx/sites-enabled/default"
_SSH_KEY_PADRAO = "~/.ssh/qion_deploy"
# Servidor que não responde: o ssh desiste da conexão em 15 s, sem esperar o limite de 120 s do comando.
_SSH_CONNECT_TIMEOUT_S = 15
# Item 19.81: a leitura do certificado servido desiste em 15 s no próprio servidor; o timeout devolve 124.
_OPENSSL_TIMEOUT_S = 15
_CODIGO_TEMPO_ESGOTADO = 124
# Pausa antes da nova tentativa de quem pede mais de uma (só leituras; o instalador fica com uma).
_INTERVALO_NOVA_TENTATIVA_S = 5
# O reload do nginx só sinaliza o master; um worker antigo ainda pode servir o certificado velho por instantes.
_TENTATIVAS_SERIAL = 5
_INTERVALO_SERIAL_S = 2


def renderizar_nginx(hostname: str) -> str:
    return _NGINX_CONF.read_text(encoding="utf-8").replace(_DOMINIO_MODELO, hostname)


def motivo_ssh(resp: subprocess.CompletedProcess, ip: str) -> str:
    linhas = [linha.strip() for linha in resp.stderr.splitlines() if linha.strip()]
    if not linhas:
        return "sem mensagem do ssh"
    return linhas[-1].replace(ip, "<ip>")[:200]


class _Servidor:
    def __init__(self, chave: str, ip: str, tentativas: int = 1) -> None:
        self._chave = str(Path(chave).expanduser())
        self._ip = ip
        self._tentativas = tentativas

    def rodar(self, comando: str, entrada: str | None = None) -> subprocess.CompletedProcess:
        resp = self._rodar_uma_vez(comando, entrada)
        for _ in range(self._tentativas - 1):
            if resp.returncode != 255:
                break
            time.sleep(_INTERVALO_NOVA_TENTATIVA_S)
            resp = self._rodar_uma_vez(comando, entrada)
        return resp

    def _rodar_uma_vez(self, comando: str, entrada: str | None) -> subprocess.CompletedProcess:
        argv = [
            "ssh",
            "-i",
            self._chave,
            "-o",
            "BatchMode=yes",
            "-o",
            f"ConnectTimeout={_SSH_CONNECT_TIMEOUT_S}",
            "-o",
            "StrictHostKeyChecking=accept-new",
            f"root@{self._ip}",
            comando,
        ]
        # Bytes nas duas pontas: no Windows o modo texto grava o stdin em cp1252 e converte LF em CRLF.
        dados = entrada.encode("utf-8") if entrada is not None else None
        try:
            resp = subprocess.run(argv, input=dados, capture_output=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as exc:
            _log.error("Falha ao executar no servidor (%s): %s", type(exc).__name__, comando)
            return subprocess.CompletedProcess(argv, 255, "", type(exc).__name__)
        return subprocess.CompletedProcess(
            argv,
            resp.returncode,
            resp.stdout.decode("utf-8", errors="replace"),
            resp.stderr.decode("utf-8", errors="replace"),
        )

    def ok(self, comando: str, entrada: str | None = None) -> bool:
        return self.rodar(comando, entrada).returncode == 0

    def certificado_servido(self, hostname: str) -> dict[str, str]:
        comando = (
            f"saida=$(timeout {_OPENSSL_TIMEOUT_S} openssl s_client -connect 127.0.0.1:443 -servername {hostname}"
            f" </dev/null 2>/dev/null); [ $? -eq {_CODIGO_TEMPO_ESGOTADO} ] && exit {_CODIGO_TEMPO_ESGOTADO};"
            ' printf "%s\\n" "$saida" | openssl x509 -noout -issuer -serial -enddate'
        )
        resp = self.rodar(comando)
        # Item 19.81: sem resposta não é certificado ilegível; a falha vai num campo próprio.
        if resp.returncode == _CODIGO_TEMPO_ESGOTADO:
            return {"falha": f"o servidor não respondeu na 443 em {_OPENSSL_TIMEOUT_S} s"}
        if resp.returncode == 255:
            return {"falha": "o SSH não respondeu"}
        campos: dict[str, str] = {}
        if resp.returncode == 0:
            for linha in resp.stdout.splitlines():
                chave, _, valor = linha.partition("=")
                campos[chave.strip()] = valor.strip()
        return campos


def _conferir_serial(servidor: _Servidor, hostname: str, esperado: int) -> bool:
    for tentativa in range(_TENTATIVAS_SERIAL):
        if _serial_servido(servidor.certificado_servido(hostname)) == esperado:
            return True
        if tentativa < _TENTATIVAS_SERIAL - 1:
            time.sleep(_INTERVALO_SERIAL_S)
    return False


def _serial_servido(campos: dict[str, str]) -> int | None:
    try:
        return int(campos["serial"], 16)
    except (KeyError, ValueError):
        return None


def _certificado_antigo_ok(cf_token: str, hostname: str, cert_id: str) -> tuple[bool, str]:
    status, dados = origin_ca_cloudflare.consultar(cf_token, f"/certificates/{cert_id}")
    resultado = dados.get("result") or {}
    if status != 200 or not resultado:
        return False, origin_ca_cloudflare.descrever_falha(status, dados)
    if hostname not in (resultado.get("hostnames") or []):
        return False, "o certificado não é deste hostname"
    if resultado.get("revoked_at"):
        return False, f"já revogado em {resultado['revoked_at']}"
    return True, "ativo e do hostname"


def _planejar(args: argparse.Namespace, cf: dict[str, str], servidor: _Servidor) -> bool:
    checagens: dict[str, tuple[bool, str]] = {}
    verificacao = origin_ca_cloudflare.verificar_configuracao(cf["CF_API_TOKEN"], cf["CF_ZONE_ID"])
    checagens["Cloudflare token ativo"] = (verificacao["token_ativo"]["ok"], verificacao["token_ativo"]["obtido"])
    ssh_ok = servidor.ok("echo ok")
    checagens["SSH responde"] = (ssh_ok, "ok" if ssh_ok else "sem resposta")
    nginx_ok = ssh_ok and servidor.ok("nginx -t")
    checagens["nginx -t atual"] = (nginx_ok, "ok" if nginx_ok else "falhou")
    print("Plano de instalação do Origin CA:")
    print(f"  hostname: {args.hostname}   ip: {args.ip}   aplicar nginx: {'sim' if args.aplicar_nginx else 'não'}")
    if ssh_ok:
        atual = servidor.certificado_servido(args.hostname)
        if "falha" in atual:
            print(f"  certificado servido hoje: não lido ({atual['falha']})")
        else:
            print(
                f"  certificado servido hoje: {atual.get('issuer', 'nenhum')} serial {atual.get('serial', '-')}"
                f" vence {atual.get('notAfter', '-')}"
            )
    if ssh_ok and args.aplicar_nginx:
        listagem = servidor.rodar("ls /etc/nginx/sites-enabled/")
        extras = sorted(set(listagem.stdout.split()) - {"qion"})
        checagens["sites-enabled só com qion"] = (listagem.returncode == 0 and not extras, ", ".join(extras) or "ok")
        site_atual = servidor.rodar(f"cat {_SITE} 2>/dev/null; true").stdout
        print("  diff do site nginx (servidor -> renderizado):")
        diff = difflib.unified_diff(
            site_atual.splitlines(keepends=True),
            renderizar_nginx(args.hostname).splitlines(keepends=True),
            "servidor",
            "renderizado",
        )
        print("".join(linha if linha.endswith("\n") else linha + "\n" for linha in diff), end="")
    if args.revogar_anterior:
        checagens[f"certificado anterior {args.revogar_anterior}"] = _certificado_antigo_ok(
            cf["CF_API_TOKEN"], args.hostname, args.revogar_anterior
        )
    for nome, (ok, detalhe) in checagens.items():
        print(f"  {'OK' if ok else 'FALHA'}  {nome}: {detalhe}")
    return all(ok for ok, _ in checagens.values())


def _comando_restaurar(backup: str, aplicar_nginx: bool) -> str:
    alvos = [_ORIGIN, _CHAVE] + ([_SITE] if aplicar_nginx else [])
    partes = [
        f"if [ -e {backup}/{Path(alvo).name} ]; then cp -p {backup}/{Path(alvo).name} {alvo}; else rm -f {alvo}; fi"
        for alvo in alvos
    ]
    partes.append(f"rm -f {_ORIGIN}.novo {_CHAVE}.novo {_SITE}.novo")
    if aplicar_nginx:
        partes.append(f"[ -e {backup}/qion ] || rm -f {_SITE_ATIVO}")
    return "; ".join(partes)


def _comando_trocar(aplicar_nginx: bool) -> str:
    partes = [
        f"mv {_ORIGIN}.novo {_ORIGIN}",
        f"mv {_CHAVE}.novo {_CHAVE}",
        f"chmod 0644 {_ORIGIN}",
        f"chmod 0600 {_CHAVE}",
        f"chown root:root {_ORIGIN} {_CHAVE}",
    ]
    if aplicar_nginx:
        partes += [
            f"mv {_SITE}.novo {_SITE}",
            f"chmod 0644 {_SITE}",
            f"chown root:root {_SITE}",
            f"ln -sf {_SITE} {_SITE_ATIVO}",
            f"rm -f {_SITE_PADRAO}",
        ]
    return " && ".join(partes)


def _instalar(args: argparse.Namespace, cf_token: str, servidor: _Servidor, desfazer) -> tuple[str, str] | None:
    chave_pem, csr_pem = origin_ca_cloudflare.gerar_chave_e_csr(args.hostname)
    cert_id, cert_pem = origin_ca_cloudflare.emitir_certificado(cf_token, args.hostname, csr_pem)
    desfazer.registrar(
        f"certificado Origin CA {cert_id}", lambda: origin_ca_cloudflare.revogar_certificado(cf_token, cert_id)
    )
    certificado = x509.load_pem_x509_certificate(cert_pem.encode())
    backup = f"/root/backup-origin-ca-{datetime.datetime.now():%Y%m%d%H%M%S}"
    copia = f"{{ cp -p {_ORIGIN} {_CHAVE} {_SITE} {backup}/ 2>/dev/null; true; }}"
    if not servidor.ok(f"mkdir -m 0700 {backup} && mkdir -p {_DIR_CERT} && {copia}"):
        _log.error("Não foi possível criar o backup em %s.", backup)
        return None

    def _reverter() -> None:
        servidor.ok(_comando_restaurar(backup, args.aplicar_nginx))
        servidor.ok("nginx -t && systemctl reload nginx")

    try:
        envios = [(f"{_ORIGIN}.novo", cert_pem), (f"{_CHAVE}.novo", chave_pem)]
        if args.aplicar_nginx:
            envios.append((f"{_SITE}.novo", renderizar_nginx(args.hostname)))
        for destino, conteudo in envios:
            if not servidor.ok(f"umask 077; cat > {destino}", conteudo):
                _log.error("Falha ao enviar %s.", destino)
                _reverter()
                return None
        if not servidor.ok(_comando_trocar(args.aplicar_nginx)) or not servidor.ok("nginx -t"):
            _log.error("Troca de arquivos ou nginx -t falhou; restaurando o backup.")
            _reverter()
            return None
        if not servidor.ok("systemctl reload nginx"):
            _log.error("systemctl reload nginx falhou; restaurando o backup.")
            _reverter()
            return None
        if not _conferir_serial(servidor, args.hostname, certificado.serial_number):
            _log.error("O serial servido não é o do certificado novo; restaurando o backup.")
            _reverter()
            return None
        servidor.ok(f"rm -f {backup}/origin-key.pem")
        _imprimir_resumo(args.hostname, cert_id, certificado, backup)
        return cert_id, cert_pem
    except Exception:
        _reverter()
        raise


def _imprimir_resumo(hostname: str, cert_id: str, certificado: x509.Certificate, backup: str) -> None:
    print("Certificado Origin CA instalado:")
    print(f"  hostname: {hostname}")
    print(f"  cert_id: {cert_id}")
    print(f"  serial: {certificado.serial_number:X}")
    print(f"  vencimento: {certificado.not_valid_after_utc.date().isoformat()}")
    print(f"  backup no servidor: {backup}")


def _atualizar_inventario(hostname: str, instalado: tuple[str, str]) -> None:
    cert_id, cert_pem = instalado
    comando = (
        "python deploy/inventario_certificados.py registrar-origin-ca "
        f"--cert-id {cert_id} --provedor <provedor> --conta <conta> --instancia <id> --nome-instancia <nome>"
    )
    try:
        caminho = inventario_certificados.caminho_padrao()
        dados = inventario_certificados.carregar(caminho, permitir_ausente=True)
        if not inventario_certificados.atualizar_certificado(dados, hostname, cert_id, cert_pem):
            print(f"INVENTÁRIO NÃO ATUALIZADO: {hostname} não consta no inventário. Registre com:")
            print(f"  {comando}")
            return
        inventario_certificados.gravar(caminho, dados)
    except (inventario_certificados.InventarioError, contas_provedor.ContaError, OSError) as exc:
        print(f"INVENTÁRIO NÃO ATUALIZADO ({exc}). Registre com:")
        print(f"  {comando}")
        return
    print(f"Inventário de certificados atualizado: {caminho} (commitar no qion-operacao).")


def _executar(args: argparse.Namespace, cf: dict[str, str], servidor: _Servidor) -> int:
    if not _planejar(args, cf, servidor):
        _log.error("O planejamento falhou; nada foi criado.")
        return 1
    desfazer = provisionamento_comum.Desfazer(_log)
    try:
        instalado = _instalar(args, cf["CF_API_TOKEN"], servidor, desfazer)
    except Exception as exc:
        _log.error(str(exc) if isinstance(exc, origin_ca_cloudflare.OriginCaError) else type(exc).__name__)
        instalado = None
    if not instalado:
        desfazer.executar()
        return 1
    _atualizar_inventario(args.hostname, instalado)
    anterior = args.revogar_anterior
    if anterior and not origin_ca_cloudflare.revogar_certificado(cf["CF_API_TOKEN"], anterior):
        _log.warning(
            "RECURSO ÓRFÃO: certificado anterior %s — o novo está instalado; revogar o antigo manualmente.",
            anterior,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    provisionamento_comum.preparar_console()
    parser = argparse.ArgumentParser(description="Instala ou rotaciona o certificado Origin CA num host existente.")
    parser.add_argument("--hostname", required=True)
    parser.add_argument("--ip", required=True)
    parser.add_argument("--ssh-key", default=_SSH_KEY_PADRAO)
    parser.add_argument("--aplicar-nginx", action="store_true")
    parser.add_argument("--revogar-anterior", metavar="CERT_ID")
    parser.add_argument("--executar", action="store_true")
    args = parser.parse_args(argv)

    if not _HOST_RE.match(args.hostname):
        _log.error("--hostname deve ser minúsculo, só [a-z0-9.-] e terminar em .qion.site.")
        return 1
    try:
        ipaddress.ip_address(args.ip)
    except ValueError:
        _log.error("--ip inválido.")
        return 1
    try:
        cf = contas_provedor.carregar_cloudflare()
    except contas_provedor.ContaError as exc:
        _log.error(str(exc))
        return 1

    servidor = _Servidor(args.ssh_key, args.ip)
    if args.executar:
        return _executar(args, cf, servidor)
    return 0 if _planejar(args, cf, servidor) else 1


if __name__ == "__main__":
    sys.exit(main())
