import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
WRAPPER = RAIZ / "scripts" / "python_venv.sh"

# No Windows o bash do PATH pode ser o do WSL, que não enxerga os caminhos; a prova ali é manual.
sem_bash_posix = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="exige bash POSIX nativo")


def _copiar_wrapper(tmp_path):
    destino = tmp_path / "scripts" / "python_venv.sh"
    destino.parent.mkdir(parents=True)
    if WRAPPER.exists():
        shutil.copy(WRAPPER, destino)
    return destino


def _python_falso(caminho, corpo):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(f"#!/bin/sh\n{corpo}\n", encoding="utf-8")
    caminho.chmod(0o755)


def _rodar(wrapper, *args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "QION_SEM_VENV_SAIDA"}
    env.update(env_extra or {})
    return subprocess.run(["bash", str(wrapper), *args], capture_output=True, text=True, env=env)


@sem_bash_posix
def test_sem_venv_sai_2_com_aviso(tmp_path):
    resultado = _rodar(_copiar_wrapper(tmp_path), "-c", "print(1)")
    assert resultado.returncode == 2
    assert "venv não encontrado" in resultado.stderr


@sem_bash_posix
def test_sem_venv_respeita_qion_sem_venv_saida(tmp_path):
    resultado = _rodar(_copiar_wrapper(tmp_path), "-c", "print(1)", env_extra={"QION_SEM_VENV_SAIDA": "1"})
    assert resultado.returncode == 1


@sem_bash_posix
def test_layout_posix_repassa_argumentos(tmp_path):
    wrapper = _copiar_wrapper(tmp_path)
    _python_falso(tmp_path / ".venv" / "bin" / "python", 'echo "FAKE:$*"')
    resultado = _rodar(wrapper, "a", "b")
    assert resultado.returncode == 0
    assert resultado.stdout.strip() == "FAKE:a b"


@sem_bash_posix
def test_layout_windows_tem_prioridade(tmp_path):
    wrapper = _copiar_wrapper(tmp_path)
    _python_falso(tmp_path / ".venv" / "Scripts" / "python.exe", 'echo "WINDOWS"')
    _python_falso(tmp_path / ".venv" / "bin" / "python", 'echo "POSIX"')
    resultado = _rodar(wrapper)
    assert resultado.returncode == 0
    assert resultado.stdout.strip() == "WINDOWS"


@sem_bash_posix
def test_codigo_de_saida_do_interpretador_e_propagado(tmp_path):
    wrapper = _copiar_wrapper(tmp_path)
    _python_falso(tmp_path / ".venv" / "bin" / "python", "exit 3")
    assert _rodar(wrapper).returncode == 3


def test_hooks_do_claude_code_usam_o_wrapper():
    settings = json.loads((RAIZ / ".claude" / "settings.json").read_text(encoding="utf-8"))
    comandos = [hook["command"] for grupos in settings["hooks"].values() for grupo in grupos for hook in grupo["hooks"]]
    assert len(comandos) == 3
    for comando in comandos:
        assert "scripts/python_venv.sh" in comando
        assert not comando.startswith("python ")


def test_pre_commit_usa_o_wrapper():
    texto = (RAIZ / ".githooks" / "pre-commit").read_text(encoding="utf-8")
    assert "scripts/python_venv.sh" in texto
    assert not any(linha.startswith("python scripts/") for linha in texto.splitlines())
