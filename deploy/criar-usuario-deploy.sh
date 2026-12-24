#!/usr/bin/env bash
# QiON — cria ou atualiza o usuário qion-ci, com que os workflows de deploy entram no servidor no lugar do
# root (item 20.7). Sudo: como qion, qualquer comando; como root, só "systemctl restart qion".
# Uso, como root: bash criar-usuario-deploy.sh '<linha da chave pública ssh-ed25519 do DEPLOY_CI_SSH_KEY>'
# Rodar de novo troca a chave e regrava as regras. As variáveis QION_CI_* só existem para
# tests/deploy/test_criar_usuario_deploy.py.
set -euo pipefail

USUARIO="qion-ci"
CASA="${QION_CI_CASA:-/home/qion-ci}"
SUDOERS="${QION_CI_SUDOERS:-/etc/sudoers.d/qion-ci}"
PADRAO='^ssh-ed25519 [A-Za-z0-9+/]+={0,3}( [^[:space:]]+)?$'

if [[ $# -ne 1 || ! "$1" =~ $PADRAO ]]; then
    echo "QION: informe uma única linha de chave pública ssh-ed25519 (a do segredo DEPLOY_CI_SSH_KEY)" >&2
    exit 1
fi
CHAVE="$1"
if ! id -u qion >/dev/null 2>&1; then
    echo "QION: usuário qion ausente; este servidor não tem o QiON instalado" >&2
    exit 1
fi
id -u "$USUARIO" >/dev/null 2>&1 || useradd -m -d "$CASA" -s /bin/bash "$USUARIO"

NOVO="$SUDOERS.novo"
cat > "$NOVO" <<'REGRAS'
# QiON — usuário dos workflows de deploy (item 20.7); gerado por deploy/criar-usuario-deploy.sh.
qion-ci ALL=(qion) NOPASSWD: ALL
qion-ci ALL=(root) NOPASSWD: /usr/bin/systemctl restart qion
REGRAS
chmod 0440 "$NOVO"
if ! visudo -cf "$NOVO" >/dev/null; then
    rm -f "$NOVO"
    echo "QION: o visudo recusou as regras de sudo; nada foi trocado em $SUDOERS" >&2
    exit 1
fi
mv "$NOVO" "$SUDOERS"

mkdir -p "$CASA/.ssh"
printf 'restrict %s\n' "$CHAVE" > "$CASA/.ssh/authorized_keys"
chmod 0700 "$CASA/.ssh"
chmod 0600 "$CASA/.ssh/authorized_keys"
chown -R "$USUARIO:$USUARIO" "$CASA/.ssh"
echo "QION: usuário $USUARIO pronto (chave gravada e regras de sudo aprovadas pelo visudo)"
