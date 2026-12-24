#!/bin/bash
# QiON — Manutenção periódica do SQLite (Fase 1 — Performance)
# Uso: manutencao-sqlite.sh semanal|mensal
# Executado pelo cron depois do backup diário (horário no crontab de cada servidor, no fuso America/Sao_Paulo).
set -euo pipefail

DATA_DIR="/var/qion/data"
DB="$DATA_DIR/qion.db"
VACUUM_DIR="/var/qion/backups/vacuum"
HEARTBEAT_ARQUIVO="${QION_HEARTBEAT_ARQUIVO:-/etc/qion/backup-heartbeat.url}"
MODO="${1:-}"

if [ "$MODO" != "semanal" ] && [ "$MODO" != "mensal" ]; then
    echo "Uso: $0 semanal|mensal" >&2
    exit 1
fi

# Falha de qualquer passo vira /fail no aviso do backup (Healthchecks), com o texto do passo (item 19.68 do
# Backlog QiON); o backup do dia seguinte devolve o aviso a "em dia". A URL é lida como no deploy/backup.sh
# e nunca vai para o log; QION_HEARTBEAT_ARQUIVO só existe para o teste.
avisar_falha() {
    [ -r "$HEARTBEAT_ARQUIVO" ] || return 0
    local url
    url=$(head -n 1 "$HEARTBEAT_ARQUIVO" | tr -d '[:space:]')
    [ -n "$url" ] || return 0
    curl -fs -m 10 --retry 5 -o /dev/null --data-raw "$1" "$url/fail" 2>/dev/null ||
        echo "[$(date -Is)] AVISO: ping do heartbeat falhou" >&2
}
trap 'avisar_falha "manutenção do SQLite ($MODO) falhou na linha $LINENO"' ERR

echo "[$(date -Is)] Manutenção SQLite ($MODO) — início"

if [ "$MODO" = "semanal" ]; then
    sqlite3 "$DB" "ANALYZE;"
    echo "[$(date -Is)] ANALYZE OK"
    sqlite3 "$DB" "PRAGMA wal_checkpoint(TRUNCATE);"
    echo "[$(date -Is)] wal_checkpoint(TRUNCATE) OK"
fi

if [ "$MODO" = "mensal" ]; then
    mkdir -p "$VACUUM_DIR"
    DESTINO="$VACUUM_DIR/qion-$(date +%Y-%m).db"
    # VACUUM INTO gera cópia compactada sem exigir lock exclusivo no arquivo em
    # produção — VACUUM direto reescreve o arquivo original e trava a aplicação
    # inteira, por isso nunca é usado aqui.
    sqlite3 "$DB" "VACUUM INTO '$DESTINO';"
    echo "[$(date -Is)] VACUUM INTO $DESTINO OK"
    find "$VACUUM_DIR" -maxdepth 1 -type f -name "qion-*.db" -mtime +90 -delete 2>/dev/null || true
fi

echo "[$(date -Is)] Manutenção SQLite ($MODO) — concluída"
