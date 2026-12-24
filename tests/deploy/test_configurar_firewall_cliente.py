import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).parent.parent.parent / "deploy"
_SCRIPT = _DEPLOY / "configurar-firewall-cliente.sh"
_TEMPLATE = _DEPLOY / "cloud-init-cliente.yaml.tmpl"
_CHAMADA = "bash /opt/qion/deploy/configurar-firewall-cliente.sh /opt/qion/deploy/nginx-http.conf"


def _indice(linhas, trecho):
    return next((i for i, linha in enumerate(linhas) if trecho in linha), -1)


def _linhas():
    return _SCRIPT.read_text(encoding="utf-8").splitlines()


def test_script_nega_entrada_libera_ssh_e_ativa_depois_das_regras():
    linhas = _linhas()
    assert "set -euo pipefail" in linhas
    assert "ufw default deny incoming" in linhas
    assert "ufw allow 22/tcp" in linhas
    idx_443 = next(i for i, linha in enumerate(linhas) if "to any port 443" in linha)
    assert linhas.index("ufw --force enable") > idx_443


def test_script_nunca_abre_443_nem_80_para_qualquer_origem():
    texto = _SCRIPT.read_text(encoding="utf-8")
    assert "ufw allow 443" not in texto
    assert "ufw allow 80" not in texto


def test_cloud_init_chama_firewall_depois_do_clone_e_antes_do_nginx():
    linhas = _TEMPLATE.read_text(encoding="utf-8").splitlines()
    idx_clone = _indice(linhas, "rsync -a /opt/qion-src/ /opt/qion/")
    idx_firewall = _indice(linhas, _CHAMADA)
    idx_nginx = _indice(linhas, "nginx -t && systemctl reload nginx")
    assert -1 < idx_clone < idx_firewall < idx_nginx
    assert 'echo "QION: firewall falhou"; exit 1' in linhas[idx_firewall]


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux")
def test_script_libera_443_para_cada_faixa_do_nginx_http_conf(tmp_path):
    registro = tmp_path / "chamadas"
    falso = tmp_path / "ufw"
    falso.write_text(f'#!/bin/sh\necho "$*" >> {registro}\n', encoding="utf-8")
    falso.chmod(0o755)
    conf = _DEPLOY / "nginx-http.conf"
    faixas = [
        linha.split()[1].rstrip(";")
        for linha in conf.read_text(encoding="utf-8").splitlines()
        if linha.strip().startswith("set_real_ip_from")
    ]
    ambiente = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}

    resultado = subprocess.run(["bash", str(_SCRIPT), str(conf)], env=ambiente, capture_output=True, text=True)

    assert resultado.returncode == 0, resultado.stderr
    chamadas = registro.read_text(encoding="utf-8").splitlines()
    assert [c.split()[4] for c in chamadas if "port 443" in c] == faixas
    assert chamadas[-1] == "--force enable"


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux")
def test_script_apaga_so_faixas_da_cloudflare_retiradas_da_443(tmp_path):
    conf = _DEPLOY / "nginx-http.conf"
    atual = next(
        linha.split()[1].rstrip(";")
        for linha in conf.read_text(encoding="utf-8").splitlines()
        if linha.strip().startswith("set_real_ip_from")
    )
    adicionadas = tmp_path / "adicionadas"
    adicionadas.write_text(
        "Added user rules (see 'ufw status' for running firewall):\n"
        "ufw allow 22/tcp\n"
        f"ufw allow from {atual} to any port 443 proto tcp comment 'cloudflare'\n"
        "ufw allow from 198.51.100.0/24 to any port 443 proto tcp comment 'cloudflare'\n"
        "ufw allow from 2001:db8::/32 to any port 443 proto tcp comment 'cloudflare'\n"
        "ufw allow from 192.0.2.0/24 to any port 443 proto tcp comment 'manual'\n",
        encoding="utf-8",
    )
    registro = tmp_path / "chamadas"
    falso = tmp_path / "ufw"
    falso.write_text(
        f'#!/bin/sh\necho "$*" >> {registro}\n[ "$1 $2" = "show added" ] && cat {adicionadas}\nexit 0\n',
        encoding="utf-8",
    )
    falso.chmod(0o755)
    ambiente = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}

    resultado = subprocess.run(["bash", str(_SCRIPT), str(conf)], env=ambiente, capture_output=True, text=True)

    assert resultado.returncode == 0, resultado.stderr
    chamadas = registro.read_text(encoding="utf-8").splitlines()
    remocoes = [c for c in chamadas if "delete" in c]
    assert remocoes == [
        "--force delete allow proto tcp from 198.51.100.0/24 to any port 443",
        "--force delete allow proto tcp from 2001:db8::/32 to any port 443",
    ]
    ultimo_allow_443 = max(i for i, c in enumerate(chamadas) if c.startswith("allow") and "port 443" in c)
    assert all(ultimo_allow_443 < chamadas.index(r) < chamadas.index("--force enable") for r in remocoes)
    assert chamadas[-1] == "--force enable"
