#!/usr/bin/env bash
# QiON — firewall da instância de cliente (item 19.38 do backlog): entrada negada por padrão,
# SSH (22) aberto e HTTPS (443) só das faixas de borda da Cloudflare. A Vultr entrega o Ubuntu
# com o ufw ativo e só a 22 liberada; sem a 443, a Cloudflare responde 522.
# As faixas vêm dos set_real_ip_from de deploy/nginx-http.conf, a mesma lista conferida por
# scripts/check_cloudflare_ips_freshness.py. Converge: acrescenta as faixas atuais (o ufw ignora regra
# repetida) e apaga as regras da 443 com comentário cloudflare cuja faixa saiu do arquivo; nunca toca
# na 22 nem em regra sem esse comentário. A convergência roda antes do enable porque o
# ufw show added lista as regras mesmo com o firewall inativo.
# Uso (cloud-init, como root): bash /opt/qion/deploy/configurar-firewall-cliente.sh /opt/qion/deploy/nginx-http.conf
set -euo pipefail

CONF="${1:?informe o caminho do nginx-http.conf}"
command -v ufw >/dev/null || { echo "QION: ufw ausente" >&2; exit 1; }
mapfile -t FAIXAS < <(sed -n 's/^[[:space:]]*set_real_ip_from[[:space:]]\+\([0-9a-fA-F:./]\+\);.*/\1/p' "$CONF")
if [ "${#FAIXAS[@]}" -eq 0 ]; then
    echo "QION: nenhuma faixa set_real_ip_from em $CONF" >&2
    exit 1
fi

ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
for faixa in "${FAIXAS[@]}"; do
    ufw allow proto tcp from "$faixa" to any port 443 comment cloudflare
done
mapfile -t ADICIONADAS < <(ufw show added)
for regra in "${ADICIONADAS[@]}"; do
    [[ "$regra" == *"to any port 443"* && "$regra" == *"comment 'cloudflare'"* ]] || continue
    [[ "$regra" =~ from[[:space:]]+([^[:space:]]+) ]] || continue
    origem="${BASH_REMATCH[1]}"
    manter=0
    for faixa in "${FAIXAS[@]}"; do
        if [ "$faixa" = "$origem" ]; then manter=1; break; fi
    done
    [ "$manter" -eq 1 ] && continue
    ufw --force delete allow proto tcp from "$origem" to any port 443
    echo "QION: faixa retirada da 443: $origem"
done
ufw --force enable
echo "QION: firewall com ${#FAIXAS[@]} faixa(s) da Cloudflare na 443"
