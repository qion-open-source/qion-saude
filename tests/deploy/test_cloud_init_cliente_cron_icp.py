import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_TEMPLATE = Path(__file__).parent.parent.parent / "deploy" / "cloud-init-cliente.yaml.tmpl"
_LOG_BACKUP = "/var/log/qion-backup.log"
_LOG_MANUTENCAO = "/var/log/qion-manutencao.log"
_BACKUP_DIARIO = "0 3 * * * /opt/qion/deploy/backup.sh >> /var/log/qion-backup.log 2>&1"
_SEMANAL = "0 4 * * 0 /bin/bash /opt/qion/deploy/manutencao-sqlite.sh semanal >> /var/log/qion-manutencao.log 2>&1"
_MENSAL = "30 4 1 * * /bin/bash /opt/qion/deploy/manutencao-sqlite.sh mensal >> /var/log/qion-manutencao.log 2>&1"
_PASTA_RCLONE = "install -d -o qion -g qion -m 0700 /etc/qion"
_CLONE = "git clone"
_PIP = "pip install -r /opt/qion/requirements.txt"
_SO_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("sh"), reason="exige sh no Linux"
)


def _runcmd():
    linhas = _TEMPLATE.read_text(encoding="utf-8").splitlines()
    inicio = linhas.index("runcmd:")
    return [linha[4:] for linha in linhas[inicio + 1 :] if linha.startswith("  - ")]


def _indice(passos, trecho):
    return next((i for i, passo in enumerate(passos) if trecho in passo), -1)


def test_logs_do_cron_nascem_com_dono_qion_antes_do_crontab():
    passos = _runcmd()
    idx_logs = next((i for i, p in enumerate(passos) if _LOG_BACKUP in p and _LOG_MANUTENCAO in p), -1)
    assert idx_logs >= 0
    assert "chown qion:qion" in passos[idx_logs]
    assert "chmod 0640" in passos[idx_logs]
    assert idx_logs < _indice(passos, "crontab -u qion")


def test_manutencao_semanal_e_mensal_so_no_crontab_de_qion_com_bash():
    passos = [p for p in _runcmd() if "manutencao-sqlite.sh" in p]
    assert len(passos) == 2
    assert all(p.startswith("(crontab -u qion -l") and p.endswith("| crontab -u qion -") for p in passos)
    assert any(_SEMANAL in p for p in passos)
    assert any(_MENSAL in p for p in passos)


def test_manutencao_depois_do_backup_e_antes_do_marcador():
    passos = _runcmd()
    idx_backup = _indice(passos, "deploy/backup.sh >>")
    idx_semanal = _indice(passos, "manutencao-sqlite.sh semanal")
    idx_mensal = _indice(passos, "manutencao-sqlite.sh mensal")
    idx_marcador = _indice(passos, "provisionamento-concluido")
    assert 0 <= idx_backup < idx_semanal < idx_mensal < idx_marcador


def test_bundle_icp_usa_a_url_do_env_e_falha_visivel():
    texto = _TEMPLATE.read_text(encoding="utf-8")
    url = re.search(r"^\s*QUION_ICP_CHAIN_URL=(\S+)$", texto, re.MULTILINE).group(1)
    passos = _runcmd()
    passo = passos[_indice(passos, "icp_bundle.py deploy")]
    assert f"--url {url} " in passo
    assert "|| true" not in passo
    assert 'echo "QION: bundle ICP falhou"; exit 1' in passo


def test_backup_diario_as_03_no_crontab_de_qion():
    passos = [p for p in _runcmd() if "deploy/backup.sh >>" in p]
    assert len(passos) == 1
    assert _BACKUP_DIARIO in passos[0]
    assert passos[0].endswith("| crontab -u qion -")


def test_pasta_da_configuracao_do_rclone_antes_do_crontab():
    passos = _runcmd()
    assert _PASTA_RCLONE in passos
    assert passos.index(_PASTA_RCLONE) < _indice(passos, "crontab -u qion")


def test_agendamento_icp_falha_visivel():
    passos = _runcmd()
    passo = passos[_indice(passos, "icp_schedule.py install")]
    assert "|| true" not in passo
    assert 'echo "QION: agendamento ICP falhou"; exit 1' in passo


def test_cloud_init_nao_cria_pasta_morta_var_qion_files():
    assert "/var/qion/files" not in _TEMPLATE.read_text(encoding="utf-8")


def test_fuso_do_servidor_e_america_sao_paulo():
    texto = _TEMPLATE.read_text(encoding="utf-8")
    assert re.search(r"^timezone: America/Sao_Paulo$", texto, re.MULTILINE)


def test_cron_reinicia_depois_do_crontab_e_antes_do_marcador():
    passos = _runcmd()
    idx_restart = passos.index("systemctl restart cron")
    idx_mensal = _indice(passos, "manutencao-sqlite.sh mensal")
    idx_marcador = _indice(passos, "provisionamento-concluido")
    assert 0 <= idx_mensal < idx_restart < idx_marcador


def _passo_unico(trecho):
    passos = [p for p in _runcmd() if trecho in p]
    assert len(passos) == 1
    return passos[0]


def _rodar_passo(tmp_path, trecho, falhas):
    passo = _passo_unico(trecho)
    if passo.startswith("'") and passo.endswith("'"):
        passo = passo[1:-1]
    bin_falso = tmp_path / "bin"
    bin_falso.mkdir()
    chamadas = tmp_path / "chamadas"
    chamadas.touch()
    falsos = {
        "sudo": f'echo x >> "{chamadas}"\n[ "$(wc -l < "{chamadas}")" -gt {falhas} ]\n',
        "install": "exit 0\n",
        "sleep": "exit 0\n",
    }
    for nome, corpo in falsos.items():
        falso = bin_falso / nome
        falso.write_text("#!/bin/sh\n" + corpo, encoding="utf-8")
        falso.chmod(0o755)
    comando = passo.replace("/opt/qion-src", str(tmp_path / "src"))
    ambiente = {**os.environ, "PATH": f"{bin_falso}:{os.environ['PATH']}"}
    resultado = subprocess.run(["sh", "-c", comando], env=ambiente, capture_output=True, text=True)
    return resultado.returncode, len(chamadas.read_text().splitlines()), resultado.stdout


def test_clone_tem_nova_tentativa_numa_pasta_vazia_e_falha_visivel():
    passo = _passo_unico(_CLONE)
    assert passo.startswith("'for t in 1 2 3 4 5; do rm -rf /opt/qion-src && ")
    assert "install -d -o qion -g qion /opt/qion-src && sudo -u qion git clone " in passo
    assert 'echo "QION: clone falhou"; exit 1' in passo
    assert "install -d -o qion -g qion /opt/qion-src" not in _runcmd()


def test_pip_tem_nova_tentativa_e_falha_visivel():
    passo = _passo_unico(_PIP)
    assert passo.startswith("'for t in 1 2 3; do sudo -u qion /opt/qion/venv/bin/pip install ")
    assert 'echo "QION: dependências falharam"; exit 1' in passo


@_SO_LINUX
@pytest.mark.parametrize("trecho", [_CLONE, _PIP])
def test_nova_tentativa_segue_quando_o_comando_volta_a_funcionar(tmp_path, trecho):
    codigo, chamadas, _saida = _rodar_passo(tmp_path, trecho, 2)
    assert (codigo, chamadas) == (0, 3)


@_SO_LINUX
@pytest.mark.parametrize(
    ("trecho", "tentativas", "mensagem"),
    [(_CLONE, 5, "QION: clone falhou"), (_PIP, 3, "QION: dependências falharam")],
)
def test_nova_tentativa_desiste_com_falha_visivel(tmp_path, trecho, tentativas, mensagem):
    codigo, chamadas, saida = _rodar_passo(tmp_path, trecho, 99)
    assert (codigo, chamadas) == (1, tentativas)
    assert saida.splitlines()[-1] == mensagem


_JOURNAL = (
    "install -D -m 0644 /opt/qion/deploy/journald-qion.conf /etc/systemd/journald.conf.d/qion.conf"
    " && systemctl restart systemd-journald"
)


# Item 24.100 do Backlog QiON: limite de 500 MB do journal, sem parar o boot se falhar.
def test_limite_do_journal_depois_do_codigo_e_antes_do_marcador():
    passos = _runcmd()
    idx = _indice(passos, _JOURNAL)
    assert _indice(passos, "rsync -a /opt/qion-src/ /opt/qion/") < idx < _indice(passos, "provisionamento-concluido")
    assert passos[idx] == f"'{_JOURNAL} || echo \"QION: limite do journal falhou\"'"


_ROTACAO = "install -D -m 0644 /opt/qion/deploy/logrotate-qion.conf /etc/logrotate.d/qion"


# Item 24.110 do Backlog QiON: rotação dos logs do cron, sem parar o boot se falhar.
def test_rotacao_dos_logs_depois_de_criar_os_logs_e_antes_do_marcador():
    passos = _runcmd()
    idx = _indice(passos, _ROTACAO)
    idx_logs = _indice(passos, "for f in /var/log/qion-backup.log /var/log/qion-manutencao.log; do")
    assert 0 <= idx_logs < idx < _indice(passos, "provisionamento-concluido")
    assert passos[idx] == f"'{_ROTACAO} || echo \"QION: rotação dos logs falhou\"'"


_NGINX_HTTP = "cp /opt/qion/deploy/nginx-http.conf /etc/nginx/conf.d/qion.conf"
_SERVICO = "cp /opt/qion/deploy/qion.service /etc/systemd/system/qion.service"
_RELOAD_NGINX = "nginx -t && systemctl reload nginx"


# Item 24.116 do Backlog QiON: contexto http do nginx copiado depois do código e antes do firewall e do reload.
def test_nginx_http_copiado_antes_do_firewall_e_do_reload_do_nginx():
    passos = _runcmd()
    idx = _indice(passos, _NGINX_HTTP)
    assert passos[idx] == _NGINX_HTTP
    assert _indice(passos, "rsync -a /opt/qion-src/ /opt/qion/") < idx < _indice(passos, "configurar-firewall-cliente")
    assert idx < _indice(passos, _RELOAD_NGINX)


# Item 24.116 do Backlog QiON: serviço do QiON copiado, recarregado e iniciado depois do nginx.
def test_servico_do_qion_instalado_e_iniciado_depois_do_nginx():
    passos = _runcmd()
    idx = _indice(passos, _SERVICO)
    assert passos[idx : idx + 3] == [_SERVICO, "systemctl daemon-reload", "systemctl enable --now qion"]
    assert _indice(passos, _RELOAD_NGINX) < idx < _indice(passos, "provisionamento-concluido")


_ATIVA_SITE = "ln -sf /etc/nginx/sites-available/qion /etc/nginx/sites-enabled/qion"
_REMOVE_SITE_PADRAO = "rm -f /etc/nginx/sites-enabled/default"


# Item 24.117 do Backlog QiON: site do cliente ativado e site padrão removido antes do reload do nginx.
def test_site_do_cliente_ativado_e_site_padrao_removido_antes_do_reload():
    passos = _runcmd()
    idx = _indice(passos, _ATIVA_SITE)
    assert passos[idx : idx + 3] == [_ATIVA_SITE, _REMOVE_SITE_PADRAO, _RELOAD_NGINX]
    assert 0 <= _indice(passos, _NGINX_HTTP) < idx
