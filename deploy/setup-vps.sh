#!/bin/bash
# QiON — Setup inicial do VPS (Ubuntu 22.04 / Hetzner)
# Execute como root: bash setup-vps.sh
set -euo pipefail

DOMAIN="qion.seudominio.com.br"   # ← altere aqui
APP_DIR="/opt/qion"
DATA_DIR="/var/qion/data"
BACKUP_DIR="/var/qion/backups"

echo "==> 1. Atualizando o sistema"
apt update && apt upgrade -y

echo "==> 2. Instalando Python 3.12"
apt install -y software-properties-common
add-apt-repository -y ppa:deadsnakes/ppa
apt install -y python3.12 python3.12-venv python3.12-dev build-essential

echo "==> 3. Instalando nginx, sqlite3 e rsync"
apt install -y nginx sqlite3 rsync

echo "==> 4. Criando usuário e diretórios"
id qion &>/dev/null || useradd -r -s /bin/bash -d "$APP_DIR" qion
mkdir -p "$APP_DIR" "$DATA_DIR" "$BACKUP_DIR"
chown -R qion:qion "$APP_DIR" /var/qion

echo "==> 5. Configurando swap (2 GB)"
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

echo "==> 6. Copiando código da aplicação"
echo "     → Envie o código com: rsync -az --chown=qion:qion --exclude='.env' --exclude='*.pyc' --exclude='__pycache__' \\"
echo "         ./ root@SEU_IP:$APP_DIR/"

echo "==> 7. Criando venv e instalando dependências"
echo "     → Execute como root após enviar o código:"
echo "         cd $APP_DIR && python3.12 -m venv venv && venv/bin/pip install -r requirements.txt"

echo "==> 8. Configurando .env"
cat > "$APP_DIR/.env.exemplo" << 'EOF'
QUION_DATA_DIR=/var/qion/data
QUION_HOST=127.0.0.1
QUION_PORT=8000
QUION_SECURE_COOKIES=true
QUION_SESSION_TTL_HORAS=168
# Assina a sessão; sem ele o QiON não inicia. Gere com: python3 -c "import secrets; print(secrets.token_hex(32))"
QUION_ADMIN_SECRET=
# Hash do código de primeiro acesso: gere com python3 /opt/qion/deploy/codigo_primeiro_acesso.py
QUION_PRIMEIRO_ACESSO_HASH=
QUION_WAPP_TOKEN=
QUION_WAPP_PHONE_ID=
QUION_WAPP_VERIFY_TOKEN=
QUION_WAPP_WEBHOOK_SECRET=
QUION_WAPP_WABA_ID=
QUION_WAPP_FERNET_KEY=
QUION_CONTACT_EMAIL=
QUION_ICP_CHAIN_URL=https://acraiz.icpbrasil.gov.br/credenciadas/CertificadosAC-ICP-Brasil/ACcompactado.zip
EOF
echo "     → Copie $APP_DIR/.env.exemplo para $APP_DIR/.env e preencha os valores"
chown qion:qion "$APP_DIR/.env.exemplo"
chmod 600 "$APP_DIR/.env.exemplo"

echo "==> 9. Configurando nginx"
cp "$APP_DIR/deploy/nginx-http.conf" /etc/nginx/conf.d/qion.conf
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo "==> 10. Configurando firewall (22 aberta, 443 só da Cloudflare)"
bash "$APP_DIR/deploy/configurar-firewall-cliente.sh" "$APP_DIR/deploy/nginx-http.conf"

echo "==> 10.1 SSH só por chave (sem senha, inclusive para o root)"
# Mesmo arquivo do cloud-init dos clientes (itens 24.91, 24.130 e 24.132 do Backlog QiON): o sshd usa o
# primeiro valor que lê de cada opção, e o 01- vale antes do 50-cloud-init.conf de imagens que ligam a senha.
# Entre por chave antes de rodar: a sessão aberta continua, mas conexão nova por senha passa a ser recusada.
# Configuração inválida para o script aqui (set -e).
cat > /etc/ssh/sshd_config.d/01-qion-sem-senha.conf << 'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF
chmod 0644 /etc/ssh/sshd_config.d/01-qion-sem-senha.conf
install -d -m 0755 /run/sshd && sshd -t && systemctl try-reload-or-restart ssh

echo "==> 11. Instalando systemd service"
cp "$APP_DIR/deploy/qion.service" /etc/systemd/system/qion.service
systemctl daemon-reload
systemctl enable qion

echo "==> 12. Fuso America/Sao_Paulo (agenda e WhatsApp usam a hora do servidor) e backup diário (03:00)"
timedatectl set-timezone America/Sao_Paulo
# Backup e manutenção do SQLite no crontab de qion, como no cloud-init dos clientes: como root, os arquivos
# -wal/-shm do banco poderiam nascer com dono root. /var/log é do root: os logs do cron nascem aqui com dono qion.
for f in /var/log/qion-backup.log /var/log/qion-manutencao.log; do
    touch "$f" && chown qion:qion "$f" && chmod 0640 "$f"
done
chmod +x /opt/qion/deploy/backup.sh
(crontab -u qion -l 2>/dev/null; echo "0 3 * * * /opt/qion/deploy/backup.sh >> /var/log/qion-backup.log 2>&1") | crontab -u qion -

echo "==> 13. Configurando manutenção periódica do SQLite (ANALYZE/checkpoint semanal, VACUUM INTO mensal)"
chmod +x /opt/qion/deploy/manutencao-sqlite.sh
(crontab -u qion -l 2>/dev/null; echo "0 4 * * 0 /opt/qion/deploy/manutencao-sqlite.sh semanal >> /var/log/qion-manutencao.log 2>&1") | crontab -u qion -
(crontab -u qion -l 2>/dev/null; echo "30 4 1 * * /opt/qion/deploy/manutencao-sqlite.sh mensal >> /var/log/qion-manutencao.log 2>&1") | crontab -u qion -
systemctl restart cron

echo "==> 14. Limite de 500 MB para o journal (sem ele, o journald guarda até 10% do disco, no máximo 4 GB)"
install -D -m 0644 "$APP_DIR/deploy/journald-qion.conf" /etc/systemd/journald.conf.d/qion.conf
systemctl restart systemd-journald

echo "==> 15. Rotação semanal dos logs do backup e da manutenção (8 cópias)"
install -D -m 0644 "$APP_DIR/deploy/logrotate-qion.conf" /etc/logrotate.d/qion

echo ""
echo "======================================================"
echo " Setup concluído."
echo " Próximos passos:"
echo "   1. Envie o código:  rsync -az --chown=qion:qion ./ root@SEU_IP:$APP_DIR/"
echo "   2. Crie o .env:     cp $APP_DIR/.env.exemplo $APP_DIR/.env && nano $APP_DIR/.env"
echo "   3. Instale deps:    cd $APP_DIR && python3.12 -m venv venv && venv/bin/pip install -r requirements.txt"
echo "   4. Inicie:          sudo -u qion venv/bin/python deploy/conferir_segredo_de_sessao.py .env \\"
echo "                       && systemctl start qion && systemctl status qion"
echo "   5. Certificado:     da máquina do dev, python deploy/instalar_origin_ca.py --hostname $DOMAIN --ip <IP> --aplicar-nginx"
echo "                       (planejamento) e depois o mesmo comando com --executar"
echo "   6. Acesse:          https://$DOMAIN"
echo "======================================================"
