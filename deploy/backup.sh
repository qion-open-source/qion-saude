#!/bin/bash
# QiON — Backup diário
# Executado pelo cron (horário no crontab de cada servidor, no fuso America/Sao_Paulo), sempre no crontab
# de qion: em app.qion.site pelo setup-vps.sh e nos clientes pelo cloud-init. Na mão, rodar como root
# ou com sudo -u qion: a pasta do dia fica sempre com o dono de /var/qion/backups.
set -euo pipefail

DATA_DIR="/var/qion/data"
ANEXOS_DIR="$DATA_DIR/anexos"
UPLOADS_PERFIL_DIR="$DATA_DIR/uploads_perfil"
DOCUMENTOS_DIR="$DATA_DIR/documentos"
UPLOADS_EDITOR_DIR="$DATA_DIR/uploads_editor"
MIDIAS_WAPP_DIR="$DATA_DIR/uploads_wapp"
MARCA_DIR="/var/qion/marca"
BACKUP_ROOT="/var/qion/backups"
DATE=$(date +%Y-%m-%d)
DEST="$BACKUP_ROOT/$DATE"
B2_DESTINO_ARQUIVO="/etc/qion/b2-destino"
HEARTBEAT_ARQUIVO="/etc/qion/backup-heartbeat.url"
# Uso do disco (em %) a partir do qual o backup avisa disco quase cheio (item 24.100 do Backlog QiON).
LIMITE_DISCO_PCT=80

# Configuração do rclone fora de /opt/qion (home do qion e árvore do git); sem o arquivo, vale o padrão.
if [ -z "${RCLONE_CONFIG:-}" ] && [ -f /etc/qion/rclone.conf ]; then
    export RCLONE_CONFIG=/etc/qion/rclone.conf
fi

# Aviso externo de backup parado (Healthchecks); a URL de ping fica fora da árvore do git, como o rclone.conf.
# Sem o arquivo, não há aviso. Quem tem a URL marca o backup como feito: ela nunca vai para o log.
# O texto opcional ($2) vai no corpo do ping e aparece no evento e na notificação do Healthchecks.
avisar_heartbeat() {
    [ -r "$HEARTBEAT_ARQUIVO" ] || return 0
    local url
    url=$(head -n 1 "$HEARTBEAT_ARQUIVO" | tr -d '[:space:]')
    [ -n "$url" ] || return 0
    curl -fs -m 10 --retry 5 -o /dev/null --data-raw "${2:-}" "$url${1:-}" 2>/dev/null ||
        echo "[$(date -Is)] AVISO: ping do heartbeat falhou" >&2
}

# Texto do aviso quando o disco de $1 chega ao limite; nada abaixo dele ou se o df falhar.
aviso_disco() {
    local uso
    uso=$(df -P "$1" 2>/dev/null | awk 'NR == 2 { sub("%", "", $5); print $5 }') || return 0
    case "$uso" in
        '' | *[!0-9]*) return 0 ;;
    esac
    if [ "$uso" -ge "$LIMITE_DISCO_PCT" ]; then
        printf 'disco %s%% ocupado em %s (limite %s%%)\n' "$uso" "$1" "$LIMITE_DISCO_PCT"
    fi
}

# Rodando como root, a pasta do dia volta ao dono de $BACKUP_ROOT (qion) na saída, com sucesso ou não:
# sem isso, uma execução seguinte como qion no mesmo dia falha ao regravar o qion.db da pasta.
ajustar_dono() {
    if [ "$(id -u)" -eq 0 ] && [ -d "$DEST" ]; then
        chown -R --reference="$BACKUP_ROOT" "$DEST" ||
            echo "[$(date -Is)] AVISO: não foi possível devolver $DEST ao dono de $BACKUP_ROOT" >&2
    fi
}
trap ajustar_dono EXIT

# Pasta do dia com item sem permissão de escrita (criada por root numa versão anterior deste script):
# para aqui com mensagem clara, em vez do "attempt to write a readonly database" do sqlite3.
if [ -e "$DEST" ] && [ -n "$(find "$DEST" ! -writable -print -quit 2>/dev/null)" ]; then
    echo "[$(date -Is)] ERRO: $DEST tem itens sem permissão de escrita para $(id -un) — rode como root." >&2
    avisar_heartbeat /fail
    exit 1
fi

mkdir -p "$DEST"

echo "[$(date -Is)] Iniciando backup — $DATE"

# Backup do SQLite com .backup (seguro para WAL mode, sem lock)
sqlite3 "$DATA_DIR/qion.db" ".backup '$DEST/qion.db'"
echo "[$(date -Is)] qion.db OK"

# Verificação de integridade da cópia gerada — melhor descobrir corrupção
# agora do que na hora de uma restauração real.
INTEGRIDADE=$(sqlite3 "$DEST/qion.db" "PRAGMA integrity_check;")
if [ "$INTEGRIDADE" != "ok" ]; then
    echo "[$(date -Is)] ERRO: integrity_check falhou na cópia de backup: $INTEGRIDADE" >&2
    avisar_heartbeat /fail
    exit 1
fi
echo "[$(date -Is)] integrity_check OK"

# Arquivos vinculados a pessoas/pacientes — cinco diretórios reais (ver §1.4 de
# docs/runbook_reset_ambiente_teste_app_qion_site.md para o levantamento completo); uploads_editor/
# guarda as imagens do editor de texto (app/services/editor_imagens.py) e uploads_wapp/, a mídia recebida
# pelo WhatsApp (app/whatsapp/midias.py).
# "$FILES_DIR"/"/var/qion/files" nunca existiu de fato — a aplicação nunca lê essa
# variável nem grava nesse caminho; removida desta versão do script.
# Cópia incremental: a pasta do dia fica completa, mas o arquivo igual ao do backup anterior vira hardlink
# (rsync --link-dest) e não ocupa disco de novo. Não usar a opção inplace do rsync: gravaria no arquivo
# compartilhado com os backups anteriores. O du de uma pasta do dia mostra o tamanho cheio; o du de
# $BACKUP_ROOT conta cada arquivo uma vez.
if ! command -v rsync >/dev/null 2>&1; then
    echo "[$(date -Is)] ERRO: rsync ausente — instale com apt-get install -y rsync (o banco do dia já foi copiado)." >&2
    avisar_heartbeat /fail
    exit 1
fi

# Pasta de mesmo nome no backup anterior mais recente pelo nome, inclusive as guardas com sufixo
# (AAAA-MM-DD-pos-importacao); sem nenhuma, a cópia é completa.
backup_anterior() {
    local nome="$1" candidato
    while IFS= read -r candidato; do
        if [ -d "$candidato/$nome" ]; then
            printf '%s\n' "$candidato/$nome"
            return 0
        fi
    done < <(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name "????-??-??*" ! -path "$DEST" | LC_ALL=C sort -r)
}

copiar_pasta() {
    local origem="$1" nome="$2" anterior
    if [ ! -d "$origem" ] || [ -z "$(ls -A "$origem")" ]; then
        return 0
    fi
    anterior=$(backup_anterior "$nome")
    mkdir -p "$DEST/$nome"
    if [ -n "$anterior" ]; then
        rsync -a --delete --link-dest="$anterior" "$origem/" "$DEST/$nome/"
    else
        rsync -a --delete "$origem/" "$DEST/$nome/"
    fi
    echo "[$(date -Is)] $nome/ OK"
}

copiar_pasta "$ANEXOS_DIR" anexos
copiar_pasta "$UPLOADS_PERFIL_DIR" uploads_perfil
copiar_pasta "$DOCUMENTOS_DIR" documentos
copiar_pasta "$UPLOADS_EDITOR_DIR" uploads_editor
copiar_pasta "$MIDIAS_WAPP_DIR" uploads_wapp

# Marca da instalação (QUION_MARCA_DIR; docs/runbook_deploy_multicliente_vultr.md, Fase 4.1): fica fora
# de $DATA_DIR, mas um servidor restaurado com QUION_MARCA_DIR no .env e sem a pasta não inicia.
copiar_pasta "$MARCA_DIR" marca

# Remove backups com mais de 30 dias: a pasta do dia (AAAA-MM-DD) e as cópias avulsas com ponto
# (AAAA-MM-DD.<sufixo>, como a .0300-cron do runbook de reset). Sufixo com hífen
# (AAAA-MM-DD-pre-importacao) é guarda deliberada e sai à mão (docs/runbook_importacao_legado.md).
find "$BACKUP_ROOT" -maxdepth 1 -type d \( -name "????-??-??" -o -name "????-??-??.*" \) -mtime +30 \
    -exec rm -rf {} + 2>/dev/null || true

echo "[$(date -Is)] Backup concluído: $DEST"

# Disco quase cheio: conferido depois do backup local, quando o uso do dia é o maior. Acima do limite, o
# aviso vai para o log e, no lugar do ping de sucesso, para o Healthchecks como /fail com o texto.
DISCO_CHEIO=$(aviso_disco "$BACKUP_ROOT")
if [ -n "$DISCO_CHEIO" ]; then
    echo "[$(date -Is)] AVISO: $DISCO_CHEIO" >&2
fi

# Envio para armazenamento externo (Backblaze B2, via rclone) — tolerante a
# remote não configurado: o backup local acima já está completo e íntegro;
# a ausência do off-site vira aviso no log e /fail no heartbeat, não falha do backup diário.
# Remote "b2" em /etc/qion/rclone.conf (dono qion, 0600), com chave presa ao bucket e sem deleteFiles;
# destino "<bucket>/<slug>" (ou só "<bucket>") em /etc/qion/b2-destino: docs/runbook_deploy_producao_beta.md (Fase 7.1).
# No B2, o banco vai para a pasta do dia e as pastas de arquivos para o caminho fixo arquivos/<pasta>/, só
# com o que for novo ou alterado (o rclone copy não reenvia arquivo igual e nunca apaga; arquivo alterado
# vira versão nova e a anterior fica escondida). Ciclo de vida: Fase 7.1 de
# docs/runbook_deploy_producao_beta.md; restauração: docs/runbook_restore_backup.md.
enviar_b2() {
    local nome
    rclone copyto "$DEST/qion.db" "b2:$B2_DESTINO/$DATE/qion.db" || return 1
    for nome in anexos uploads_perfil documentos uploads_editor uploads_wapp marca; do
        [ -d "$DEST/$nome" ] || continue
        rclone copy "$DEST/$nome" "b2:$B2_DESTINO/arquivos/$nome/" || return 1
    done
}

if command -v rclone >/dev/null 2>&1 && rclone listremotes 2>/dev/null | grep -q "^b2:"; then
    B2_DESTINO=""
    if [ -r "$B2_DESTINO_ARQUIVO" ]; then
        B2_DESTINO=$(head -n 1 "$B2_DESTINO_ARQUIVO" | tr -d '[:space:]')
    fi
    if ! printf '%s\n' "$B2_DESTINO" | grep -Eq '^[A-Za-z0-9-]{6,63}(/[a-z0-9][a-z0-9-]{1,40})?$'; then
        echo "[$(date -Is)] AVISO: destino do B2 ausente ou inválido em $B2_DESTINO_ARQUIVO — backup só local. Ver docs/runbook_deploy_producao_beta.md (Fase 7.1)." >&2
        avisar_heartbeat /fail
    elif enviar_b2; then
        echo "[$(date -Is)] Upload B2 OK"
        if [ -n "$DISCO_CHEIO" ]; then
            avisar_heartbeat /fail "$DISCO_CHEIO"
        else
            avisar_heartbeat
        fi
    else
        echo "[$(date -Is)] AVISO: upload B2 falhou (backup local preservado)" >&2
        avisar_heartbeat /fail
    fi
else
    echo "[$(date -Is)] AVISO: rclone/remote 'b2:' não configurado — backup só local. Ver docs/runbook_deploy_producao_beta.md (Fase 7.1)."
    avisar_heartbeat /fail
fi
