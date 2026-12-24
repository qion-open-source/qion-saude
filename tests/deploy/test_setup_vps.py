import re
from pathlib import Path

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_SETUP = _DEPLOY / "setup-vps.sh"
_NGINX = _DEPLOY / "nginx.conf"
_PROIBIDO = re.compile(r"certbot|letsencrypt|let's encrypt", re.IGNORECASE)


def _texto(caminho):
    return caminho.read_text(encoding="utf-8")


def test_setup_e_nginx_nao_usam_lets_encrypt():
    for caminho in (_SETUP, _NGINX):
        assert not _PROIBIDO.search(_texto(caminho)), caminho.name


def test_nginx_le_certificado_origin_ca():
    linhas = _texto(_NGINX).splitlines()
    assert "    ssl_certificate     /etc/ssl/qion-origin/origin.pem;" in linhas
    assert "    ssl_certificate_key /etc/ssl/qion-origin/origin-key.pem;" in linhas


def test_setup_chama_firewall_com_nginx_http():
    chamada = 'bash "$APP_DIR/deploy/configurar-firewall-cliente.sh" "$APP_DIR/deploy/nginx-http.conf"'
    assert chamada in _texto(_SETUP).splitlines()


def test_setup_nao_instala_o_site_https_nem_substitui_dominio():
    texto = _texto(_SETUP)
    assert 'deploy/nginx.conf" /etc/nginx/sites-available' not in texto
    assert "sed -i" not in texto
    assert 'cp "$APP_DIR/deploy/nginx-http.conf" /etc/nginx/conf.d/qion.conf' in texto


def test_setup_orienta_instalar_origin_ca_nos_proximos_passos():
    assert "deploy/instalar_origin_ca.py --hostname $DOMAIN --ip" in _texto(_SETUP)


def test_setup_nao_cria_pasta_morta_var_qion_files():
    texto = _texto(_SETUP)
    assert "/var/qion/files" not in texto
    assert "FILES_DIR" not in texto


def test_setup_orienta_rsync_com_dono_qion():
    linhas_rsync = [linha for linha in _texto(_SETUP).splitlines() if "rsync -az" in linha]
    assert len(linhas_rsync) == 2
    assert all("rsync -az --chown=qion:qion " in linha for linha in linhas_rsync)


def test_setup_nao_copia_arquivo_sobre_ele_mesmo():
    texto = _texto(_SETUP)
    app_dir = re.search(r'^APP_DIR="([^"]+)"$', texto, re.MULTILINE).group(1)
    copias = [linha.split() for linha in texto.splitlines() if linha.startswith("cp ")]
    for _, origem, destino in copias:
        assert origem.strip('"').replace("$APP_DIR", app_dir) != destino.strip('"'), destino
    assert len(copias) == 2


def test_setup_mantem_execucao_e_cron_de_backup_e_manutencao():
    linhas = _texto(_SETUP).splitlines()
    assert "chmod +x /opt/qion/deploy/backup.sh" in linhas
    assert "chmod +x /opt/qion/deploy/manutencao-sqlite.sh" in linhas
    assert sum("/opt/qion/deploy/backup.sh >> /var/log/qion-backup.log" in linha for linha in linhas) == 1
    assert sum("/opt/qion/deploy/manutencao-sqlite.sh " in linha and "crontab -" in linha for linha in linhas) == 2


def test_setup_define_fuso_de_brasilia_e_reinicia_cron_depois_do_crontab():
    linhas = _texto(_SETUP).splitlines()
    assert "timedatectl set-timezone America/Sao_Paulo" in linhas
    crontabs = [i for i, linha in enumerate(linhas) if linha.endswith("| crontab -u qion -")]
    assert crontabs
    assert linhas.index("systemctl restart cron") > crontabs[-1]


def test_setup_instala_rsync_para_o_backup_incremental():
    assert "apt install -y nginx sqlite3 rsync" in _texto(_SETUP).splitlines()


def test_setup_agenda_backup_e_manutencao_no_crontab_de_qion():
    linhas = _texto(_SETUP).splitlines()
    agendamentos = [linha for linha in linhas if linha.startswith("(crontab ")]
    assert len(agendamentos) == 3
    assert all(linha.startswith("(crontab -u qion -l 2>/dev/null; ") for linha in agendamentos)
    assert all(linha.endswith("| crontab -u qion -") for linha in agendamentos)


def test_setup_cria_os_logs_do_cron_com_dono_qion_antes_do_crontab():
    linhas = _texto(_SETUP).splitlines()
    laco = "for f in /var/log/qion-backup.log /var/log/qion-manutencao.log; do"
    assert '    touch "$f" && chown qion:qion "$f" && chmod 0640 "$f"' in linhas
    primeiro_crontab = min(i for i, linha in enumerate(linhas) if linha.startswith("(crontab "))
    assert laco in linhas
    assert linhas.index(laco) < primeiro_crontab


_JOURNAL = _DEPLOY / "journald-qion.conf"
_INSTALA_JOURNAL = 'install -D -m 0644 "$APP_DIR/deploy/journald-qion.conf" /etc/systemd/journald.conf.d/qion.conf'


# Item 24.100 do Backlog QiON: o journal fica limitado a 500 MB em todo servidor.
def test_limite_do_journal_fica_num_arquivo_de_deploy():
    assert _JOURNAL.is_file()
    linhas = _texto(_JOURNAL).splitlines()
    assert linhas[linhas.index("[Journal]") + 1] == "SystemMaxUse=500M"


def test_setup_instala_o_limite_do_journal_e_reinicia_o_journald():
    linhas = _texto(_SETUP).splitlines()
    assert _INSTALA_JOURNAL in linhas
    assert linhas[linhas.index(_INSTALA_JOURNAL) + 1] == "systemctl restart systemd-journald"


_ROTACAO = _DEPLOY / "logrotate-qion.conf"
_INSTALA_ROTACAO = 'install -D -m 0644 "$APP_DIR/deploy/logrotate-qion.conf" /etc/logrotate.d/qion'
_ABRE_ROTACAO = "/var/log/qion-backup.log /var/log/qion-manutencao.log {"
_REGRAS_ROTACAO = [
    "su root adm",
    "weekly",
    "rotate 8",
    "compress",
    "delaycompress",
    "missingok",
    "notifempty",
    "create 0640 qion qion",
]


# Item 24.110 do Backlog QiON: os logs do backup e da manutenção giram toda semana, com 8 cópias.
def test_rotacao_dos_logs_do_cron_fica_num_arquivo_de_deploy():
    assert _ROTACAO.is_file()
    linhas = [linha.strip() for linha in _texto(_ROTACAO).splitlines()]
    assert _ABRE_ROTACAO in linhas
    inicio = linhas.index(_ABRE_ROTACAO) + 1
    assert linhas[inicio : linhas.index("}", inicio)] == _REGRAS_ROTACAO


def test_setup_instala_a_rotacao_dos_logs_depois_de_criar_os_logs():
    linhas = _texto(_SETUP).splitlines()
    laco = "for f in /var/log/qion-backup.log /var/log/qion-manutencao.log; do"
    assert _INSTALA_ROTACAO in linhas
    assert linhas.index(laco) < linhas.index(_INSTALA_ROTACAO)


_INSTALA_SERVICO = 'cp "$APP_DIR/deploy/qion.service" /etc/systemd/system/qion.service'
_SWAP = [
    "    fallocate -l 2G /swapfile",
    "    chmod 600 /swapfile",
    "    mkswap /swapfile",
    "    swapon /swapfile",
    "    echo '/swapfile none swap sw 0 0' >> /etc/fstab",
    "    echo 'vm.swappiness=10' > /etc/sysctl.d/60-qion-swappiness.conf",
    "    sysctl -p /etc/sysctl.d/60-qion-swappiness.conf",
]


# Item 24.116 do Backlog QiON: serviço do QiON copiado para /etc/systemd/system, recarregado e habilitado.
def test_setup_instala_o_servico_do_qion_e_o_habilita():
    linhas = _texto(_SETUP).splitlines()
    assert _INSTALA_SERVICO in linhas
    idx = linhas.index(_INSTALA_SERVICO)
    assert linhas[idx + 1 : idx + 3] == ["systemctl daemon-reload", "systemctl enable qion"]


# Item 24.116 do Backlog QiON: swap de 2 GB no /etc/fstab e vm.swappiness=10 no /etc/sysctl.d.
def test_setup_cria_swap_permanente_com_swappiness_baixo():
    linhas = _texto(_SETUP).splitlines()
    assert _SWAP[0] in linhas
    inicio = linhas.index(_SWAP[0])
    assert linhas[inicio : inicio + len(_SWAP)] == _SWAP
    assert linhas.index("if [ -f /swapfile ]; then") < inicio


_COPIA_NGINX_HTTP = 'cp "$APP_DIR/deploy/nginx-http.conf" /etc/nginx/conf.d/qion.conf'
_REMOVE_SITE_PADRAO = "rm -f /etc/nginx/sites-enabled/default"


# Item 24.117 do Backlog QiON: site padrão do nginx removido depois do contexto http e antes do reload.
def test_setup_remove_o_site_padrao_do_nginx_antes_do_reload():
    linhas = _texto(_SETUP).splitlines()
    assert _REMOVE_SITE_PADRAO in linhas
    idx = linhas.index(_REMOVE_SITE_PADRAO)
    assert linhas[idx - 1 : idx + 2] == [_COPIA_NGINX_HTTP, _REMOVE_SITE_PADRAO, "nginx -t && systemctl reload nginx"]


_ARQUIVO_SSHD = [
    "cat > /etc/ssh/sshd_config.d/01-qion-sem-senha.conf << 'EOF'",
    "PasswordAuthentication no",
    "KbdInteractiveAuthentication no",
    "PermitRootLogin prohibit-password",
    "EOF",
    "chmod 0644 /etc/ssh/sshd_config.d/01-qion-sem-senha.conf",
]
_RECARREGA_SSHD = "install -d -m 0755 /run/sshd && sshd -t && systemctl try-reload-or-restart ssh"
_FIREWALL = 'bash "$APP_DIR/deploy/configurar-firewall-cliente.sh" "$APP_DIR/deploy/nginx-http.conf"'
_SYSTEMD = 'cp "$APP_DIR/deploy/qion.service" /etc/systemd/system/qion.service'


def _posicao(linhas, linha):
    return linhas.index(linha) if linha in linhas else -1


def test_setup_grava_o_arquivo_do_sshd_sem_senha():
    linhas = _texto(_SETUP).splitlines()
    inicio = _posicao(linhas, _ARQUIVO_SSHD[0])

    assert inicio >= 0
    assert linhas[inicio : inicio + len(_ARQUIVO_SSHD)] == _ARQUIVO_SSHD


def test_setup_confere_e_recarrega_o_sshd_depois_do_firewall_e_antes_do_systemd():
    linhas = _texto(_SETUP).splitlines()
    posicoes = [_posicao(linhas, linha) for linha in (_FIREWALL, _RECARREGA_SSHD, _SYSTEMD)]

    assert -1 < posicoes[0] < posicoes[1] < posicoes[2]


def test_modelo_do_env_nao_traz_valor_para_o_segredo_de_sessao():
    linhas = [linha for linha in _texto(_SETUP).splitlines() if linha.startswith("QUION_ADMIN_SECRET=")]
    assert linhas == ["QUION_ADMIN_SECRET="]


def test_setup_orienta_conferir_o_segredo_de_sessao_antes_de_iniciar():
    texto = _texto(_SETUP)

    posicao_conferencia = texto.find("sudo -u qion venv/bin/python deploy/conferir_segredo_de_sessao.py .env")
    posicao_inicio = texto.find("systemctl start qion")

    assert -1 < posicao_conferencia < posicao_inicio
    # Item 19.190: o && impede a partida quando a conferência recusa o segredo.
    assert '&& systemctl start qion && systemctl status qion"' in texto


# Item 19.195: os próximos passos mandavam usar o venv sem mandar criá-lo.
def test_setup_orienta_criar_o_venv_antes_de_instalar_as_dependencias():
    passo = next(linha for linha in _texto(_SETUP).splitlines() if "3. Instale deps:" in linha)
    assert "python3.12 -m venv venv && venv/bin/pip install -r requirements.txt" in passo


# Item 19.195: o README não repete o roteiro (a cópia ficou fora de ordem); aponta para os runbooks.
def test_readme_aponta_para_os_runbooks_de_instalacao():
    readme = _texto(_DEPLOY.parent / "README.md")
    trecho = readme.split("### Modo VPS — cliente único (Linux)")[1].split("### ")[0]
    assert "docs/runbook_instalacao_propria.md" in trecho
    assert "docs/runbook_deploy_producao_beta.md" in trecho
    assert "```" not in trecho
