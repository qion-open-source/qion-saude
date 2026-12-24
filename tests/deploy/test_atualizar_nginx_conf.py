import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "atualizar-nginx-conf.sh"
_SO_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux"
)


def _linhas():
    assert _SCRIPT.is_file()
    return _SCRIPT.read_text(encoding="utf-8").splitlines()


def test_script_so_recarrega_depois_do_nginx_t_e_volta_a_copia_se_falhar():
    linhas = _linhas()
    assert "set -euo pipefail" in linhas
    idx_copia = linhas.index('cp "$ORIGEM" "$DESTINO"')
    idx_teste = linhas.index("if nginx -t; then")
    idx_reload = linhas.index("    systemctl reload nginx")
    idx_volta = linhas.index('    cp -p "$ANTERIOR" "$DESTINO"')
    assert idx_copia < idx_teste < idx_reload < idx_volta
    assert sum("systemctl reload nginx" in linha for linha in linhas) == 1


def _rodar(tmp_path, novo, instalado, nginx_rc):
    assert _SCRIPT.is_file()
    registro = tmp_path / "chamadas"
    falsos = tmp_path / "bin"
    falsos.mkdir()
    for nome, saida in (("nginx", nginx_rc), ("systemctl", 0)):
        falso = falsos / nome
        falso.write_text(f'#!/bin/sh\necho "{nome} $*" >> {registro}\nexit {saida}\n', encoding="utf-8")
        falso.chmod(0o755)
    origem = tmp_path / "nginx-http.conf"
    destino = tmp_path / "qion.conf"
    origem.write_text(novo, encoding="utf-8")
    destino.write_text(instalado, encoding="utf-8")
    ambiente = {
        **os.environ,
        "PATH": f"{falsos}:{os.environ['PATH']}",
        "QION_NGINX_ORIGEM": str(origem),
        "QION_NGINX_DESTINO": str(destino),
        "QION_NGINX_ANTERIOR": str(tmp_path / "qion.conf.anterior"),
    }
    resultado = subprocess.run(["bash", str(_SCRIPT)], env=ambiente, capture_output=True, text=True)
    chamadas = registro.read_text(encoding="utf-8").splitlines() if registro.exists() else []
    return resultado, destino.read_text(encoding="utf-8"), chamadas


@_SO_LINUX
def test_arquivo_novo_e_nginx_t_ok_recarrega(tmp_path):
    resultado, instalado, chamadas = _rodar(tmp_path, "novo\n", "antigo\n", 0)
    assert resultado.returncode == 0, resultado.stderr
    assert instalado == "novo\n"
    assert chamadas == ["nginx -t", "systemctl reload nginx"]


@_SO_LINUX
def test_nginx_t_falha_volta_a_copia_anterior_sem_recarregar(tmp_path):
    resultado, instalado, chamadas = _rodar(tmp_path, "quebrado\n", "antigo\n", 1)
    assert resultado.returncode == 1
    assert instalado == "antigo\n"
    assert chamadas == ["nginx -t"]
    assert "cópia anterior restaurada" in resultado.stderr


@_SO_LINUX
def test_arquivo_igual_ao_instalado_nao_chama_nginx(tmp_path):
    resultado, instalado, chamadas = _rodar(tmp_path, "igual\n", "igual\n", 0)
    assert resultado.returncode == 0, resultado.stderr
    assert instalado == "igual\n"
    assert chamadas == []


# Item 24.118 do Backlog QiON: sem as variáveis de teste, o script troca o contexto http instalado em /etc/nginx.
def test_script_troca_o_conf_d_do_nginx_e_guarda_a_copia_anterior_em_etc_nginx():
    linhas = _linhas()
    assert 'DESTINO="${QION_NGINX_DESTINO:-/etc/nginx/conf.d/qion.conf}"' in linhas
    assert 'ANTERIOR="${QION_NGINX_ANTERIOR:-/etc/nginx/qion.conf.anterior}"' in linhas
