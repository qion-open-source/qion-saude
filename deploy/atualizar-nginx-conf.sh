#!/usr/bin/env bash
# QiON — recopia deploy/nginx-http.conf na atualização de versão (item 1.88). Só recarrega o nginx se o
# nginx -t passar; se falhar, volta a cópia anterior e sai com erro (o nginx em execução não foi recarregado).
# Uso, como root, com a versão já em /opt/qion: bash /opt/qion/deploy/atualizar-nginx-conf.sh
# As variáveis QION_NGINX_* só existem para tests/deploy/test_atualizar_nginx_conf.py.
set -euo pipefail

ORIGEM="${QION_NGINX_ORIGEM:-/opt/qion/deploy/nginx-http.conf}"
DESTINO="${QION_NGINX_DESTINO:-/etc/nginx/conf.d/qion.conf}"
ANTERIOR="${QION_NGINX_ANTERIOR:-/etc/nginx/qion.conf.anterior}"

if cmp -s "$ORIGEM" "$DESTINO"; then
    echo "QION: nginx-http.conf igual ao instalado; nginx não recarregado"
    exit 0
fi
cp -p "$DESTINO" "$ANTERIOR"
cp "$ORIGEM" "$DESTINO"
if nginx -t; then
    systemctl reload nginx
    echo "QION: nginx-http.conf atualizado e nginx recarregado"
else
    cp -p "$ANTERIOR" "$DESTINO"
    echo "QION: nginx -t falhou com o nginx-http.conf novo; cópia anterior restaurada, nginx não recarregado" >&2
    exit 1
fi
