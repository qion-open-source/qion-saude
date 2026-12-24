#!/bin/bash
# QiON — Instala, de forma idempotente, a base que antes só vinha do snapshot da imagem-base
# (docs/runbook_deploy_multicliente_vultr.md, Fase 0/2): Python 3.12, nginx, dependências de
# sistema do WeasyPrint, usuário `qion`, diretórios /var/qion/*, swap e venv. Roda como root, uma
# vez por instância, chamado pelo cloud-init (deploy/cloud-init-cliente.yaml.tmpl) antes do clone
# do código. Instância criada a partir de um snapshot que já tem a base: sai cedo no passo 1.
set -euo pipefail

APP_DIR="/opt/qion"
DATA_DIR="/var/qion/data"
BACKUP_DIR="/var/qion/backups"
MARCADOR="/etc/qion-base-pronta"

if [ -f "$MARCADOR" ]; then
    echo "==> Base já preparada (snapshot ou execução anterior), pulando."
    exit 0
fi

export DEBIAN_FRONTEND=noninteractive
# l = só lista; "a" reinicia serviços, inclusive o cloud-final.service que roda este script (prova de 01/10/2026)
export NEEDRESTART_MODE=l

# O unattended-upgrades do 1º boot segura o lock do dpkg e o apt-get falhava na hora (prova de 01/10/2026, 12:36).
# Com este timeout, todo apt-get espera o lock por até 10 min; o arquivo fica na instância.
printf 'DPkg::Lock::Timeout "600";\n' > /etc/apt/apt.conf.d/90qion-lock-timeout

# O apt-get update também pode achar a lista ocupada (apt-daily): tenta de novo por até 10 min.
apt_update() {
    local tentativa
    for tentativa in $(seq 1 20); do
        apt-get update && return 0
        echo "     → apt-get update falhou (tentativa $tentativa de 20), nova tentativa em 30 s"
        sleep 30
    done
    return 1
}

# O Launchpad (PPA) e os espelhos do Ubuntu podem responder 503 por alguns minutos (R1 de 04/11/2026: o
# cloud-init parou aqui e a instância ficou sem base). Tenta de novo por até 5 min; o comando é idempotente.
com_nova_tentativa() {
    local tentativa
    for tentativa in $(seq 1 10); do
        "$@" && return 0
        echo "     → $1 falhou (tentativa $tentativa de 10), nova tentativa em 30 s"
        sleep 30
    done
    return 1
}

echo "==> 1. Atualizando o sistema"
apt_update
com_nova_tentativa apt-get -y upgrade

echo "==> 2. Instalando Python 3.12, nginx e dependências"
com_nova_tentativa apt-get install -y software-properties-common
com_nova_tentativa add-apt-repository -y -n ppa:deadsnakes/ppa
apt_update
com_nova_tentativa apt-get install -y \
    python3.12 python3.12-venv python3.12-dev build-essential \
    nginx sqlite3 git rsync \
    libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
    libffi-dev libxml2 libxslt1.1 fonts-liberation fonts-dejavu

echo "==> 3. Criando usuário e diretórios"
id qion &>/dev/null || useradd -r -s /bin/bash -d "$APP_DIR" qion
mkdir -p "$APP_DIR" "$DATA_DIR" "$BACKUP_DIR"
chown -R qion:qion "$APP_DIR" /var/qion

echo "==> 4. Configurando swap (2 GB)"
if [ -f /swapfile ]; then
    echo "     → /swapfile já existe, pulando"
else
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
    echo 'vm.swappiness=10' > /etc/sysctl.d/60-qion-swappiness.conf
    sysctl -p /etc/sysctl.d/60-qion-swappiness.conf
fi

echo "==> 5. Criando o venv"
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    sudo -u qion python3.12 -m venv "$APP_DIR/venv"
fi

touch "$MARCADOR"
echo "==> Base pronta."
