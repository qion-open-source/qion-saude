import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "criar-usuario-deploy.sh"
_SO_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux"
)
_CHAVE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGl0ZXN0ZXRlc3RldGVzdGV0ZXN0ZXRlc3RldGVzdGV0 qion-ci"
_REGRAS = [
    "qion-ci ALL=(qion) NOPASSWD: ALL",
    "qion-ci ALL=(root) NOPASSWD: /usr/bin/systemctl restart qion",
]


def _falso(pasta, nome, corpo):
    falso = pasta / nome
    falso.write_text(f"#!/bin/sh\n{corpo}\n", encoding="utf-8")
    falso.chmod(0o755)


def _rodar(tmp_path, argumentos, qion_existe=True, ci_existe=False, visudo_rc=0):
    assert _SCRIPT.is_file()
    registro = tmp_path / "chamadas"
    falsos = tmp_path / "bin"
    falsos.mkdir()
    rc_qion = 0 if qion_existe else 1
    rc_ci = 0 if ci_existe else 1
    _falso(falsos, "id", f'echo "id $*" >> {registro}\n[ "$2" = qion ] && exit {rc_qion}\nexit {rc_ci}')
    for nome, saida in (("useradd", 0), ("visudo", visudo_rc), ("chown", 0)):
        _falso(falsos, nome, f'echo "{nome} $*" >> {registro}\nexit {saida}')
    casa = tmp_path / "home" / "qion-ci"
    sudoers = tmp_path / "sudoers.d" / "qion-ci"
    sudoers.parent.mkdir(exist_ok=True)
    ambiente = dict(
        os.environ,
        PATH=f"{falsos}:{os.environ['PATH']}",
        QION_CI_CASA=str(casa),
        QION_CI_SUDOERS=str(sudoers),
    )
    resultado = subprocess.run(
        ["bash", str(_SCRIPT), *argumentos], env=ambiente, capture_output=True, text=True, check=False
    )
    chamadas = registro.read_text(encoding="utf-8").splitlines() if registro.exists() else []
    return resultado, chamadas, casa, sudoers


def test_regras_de_sudo_so_liberam_restart_como_root():
    assert _SCRIPT.is_file()
    linhas = _SCRIPT.read_text(encoding="utf-8").splitlines()
    assert "set -euo pipefail" in linhas
    assert [linha for linha in linhas if "NOPASSWD" in linha] == _REGRAS


@_SO_LINUX
@pytest.mark.parametrize(
    "argumentos",
    [
        [],
        [""],
        ["ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ qion-ci"],
        [f"{_CHAVE}\n{_CHAVE}"],
        [_CHAVE, "sobra"],
    ],
)
def test_recusa_chave_invalida_sem_mudar_nada(tmp_path, argumentos):
    resultado, chamadas, casa, sudoers = _rodar(tmp_path, argumentos)

    assert resultado.returncode == 1
    assert chamadas == []
    assert not casa.exists()
    assert list(sudoers.parent.iterdir()) == []


@_SO_LINUX
def test_para_quando_o_servidor_nao_tem_o_usuario_qion(tmp_path):
    resultado, chamadas, casa, sudoers = _rodar(tmp_path, [_CHAVE], qion_existe=False)

    assert resultado.returncode == 1
    assert chamadas == ["id -u qion"]
    assert not casa.exists()
    assert list(sudoers.parent.iterdir()) == []


@_SO_LINUX
def test_cria_usuario_regras_e_chave_restrita(tmp_path):
    resultado, chamadas, casa, sudoers = _rodar(tmp_path, [_CHAVE])

    assert resultado.returncode == 0, resultado.stderr
    assert f"useradd -m -d {casa} -s /bin/bash qion-ci" in chamadas
    assert f"visudo -cf {sudoers}.novo" in chamadas
    assert f"chown -R qion-ci:qion-ci {casa}/.ssh" in chamadas
    assert [linha for linha in sudoers.read_text(encoding="utf-8").splitlines() if "NOPASSWD" in linha] == _REGRAS
    assert stat.S_IMODE(sudoers.stat().st_mode) == 0o440
    assert list(sudoers.parent.iterdir()) == [sudoers]
    chaves = casa / ".ssh" / "authorized_keys"
    assert chaves.read_text(encoding="utf-8") == f"restrict {_CHAVE}\n"
    assert stat.S_IMODE(chaves.stat().st_mode) == 0o600
    assert stat.S_IMODE((casa / ".ssh").stat().st_mode) == 0o700


@_SO_LINUX
def test_usuario_existente_nao_e_recriado_e_a_chave_e_trocada(tmp_path):
    casa = tmp_path / "home" / "qion-ci"
    (casa / ".ssh").mkdir(parents=True)
    (casa / ".ssh" / "authorized_keys").write_text("restrict ssh-ed25519 AAAAantiga\n", encoding="utf-8")

    resultado, chamadas, casa, _ = _rodar(tmp_path, [_CHAVE], ci_existe=True)

    assert resultado.returncode == 0, resultado.stderr
    assert not any(chamada.startswith("useradd") for chamada in chamadas)
    assert (casa / ".ssh" / "authorized_keys").read_text(encoding="utf-8") == f"restrict {_CHAVE}\n"


@_SO_LINUX
def test_visudo_recusando_mantem_as_regras_anteriores(tmp_path):
    anterior = tmp_path / "sudoers.d" / "qion-ci"
    anterior.parent.mkdir()
    anterior.write_text("regras anteriores\n", encoding="utf-8")

    resultado, chamadas, casa, sudoers = _rodar(tmp_path, [_CHAVE], visudo_rc=1)

    assert resultado.returncode == 1
    assert sudoers.read_text(encoding="utf-8") == "regras anteriores\n"
    assert list(sudoers.parent.iterdir()) == [sudoers]
    assert not (casa / ".ssh").exists()
    assert not any(chamada.startswith("chown") for chamada in chamadas)


# Item 24.118 do Backlog QiON: sem a variável de teste, as regras de sudo vão para /etc/sudoers.d/qion-ci.
def test_script_grava_as_regras_de_sudo_em_etc_sudoers_d():
    linhas = _SCRIPT.read_text(encoding="utf-8").splitlines()
    assert 'SUDOERS="${QION_CI_SUDOERS:-/etc/sudoers.d/qion-ci}"' in linhas
    assert 'mv "$NOVO" "$SUDOERS"' in linhas
