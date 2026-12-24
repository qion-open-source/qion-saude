#!/usr/bin/env python3
"""
Gerencia o agendamento mensal do refresh da cadeia ICP-Brasil.

Uso:
  python scripts/icp_schedule.py install    # registra tarefa mensal (idempotente)
  python scripts/icp_schedule.py status     # exibe situação da tarefa
  python scripts/icp_schedule.py uninstall  # remove a tarefa com segurança
"""

import argparse
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("icp_schedule")

_REPO_DIR = Path(__file__).parent.parent.resolve()
_TASK_NAME = "QiON_ICP_Refresh"
_CRON_MARKER = f"# {_TASK_NAME}"

# Dia 1 às 05:00, depois do backup (03:00) e da manutenção mensal (04:30): o sucesso do backup não apaga o aviso
_CRON_SCHEDULE = "0 5 1 * *"

_LOG_DIR = _REPO_DIR / "data" / "logs"
_LOG_FILE = _LOG_DIR / "icp_refresh.log"


def _venv_python() -> Path:
    """Retorna o interpretador Python da venv ativa (ou o atual como fallback).

    Não usa .resolve() aqui: no POSIX, o binário da venv costuma ser um symlink
    para o Python do sistema, e resolver o link perderia a associação com o
    site-packages da venv (onde ficam httpx/cryptography usados por icp_bundle.py).
    """
    venv = os.environ.get("VIRTUAL_ENV")
    if venv:
        venv_path = Path(venv)
        for candidate in (
            venv_path / "Scripts" / "python.exe",
            venv_path / "bin" / "python",
        ):
            if candidate.exists():
                return candidate
    # Fallback: executável atual
    return Path(sys.executable)


def _bundle_script() -> Path:
    return (_REPO_DIR / "scripts" / "icp_bundle.py").resolve()


def _resolved_bundle_out() -> Path:
    """Caminho efetivo do bundle (mesma prioridade de icp_bundle.py:_default_out()).

    Tarefas agendadas (cron) rodam sem carregar o .env, então o valor
    de QUION_ICP_TRUST_BUNDLE_PATH é lido diretamente do arquivo .env e gravado
    como --out explícito na ação agendada — sem isso, o refresh mensal cairia
    no caminho padrão (<repo>/data/) em vez do caminho configurado em produção.
    """
    env_path = os.getenv("QUION_ICP_TRUST_BUNDLE_PATH", "")
    if not env_path:
        dotenv_file = _REPO_DIR / ".env"
        if dotenv_file.exists():
            try:
                from dotenv import dotenv_values

                env_path = dotenv_values(dotenv_file).get("QUION_ICP_TRUST_BUNDLE_PATH") or ""
            except ImportError:
                pass
    return Path(env_path) if env_path else _REPO_DIR / "data" / "icp_brasil_bundle.pem"


def _resolved_chain_url() -> str:
    """URL da cadeia ICP-Brasil para o refresh agendado, lida do .env.

    Mesmo motivo de _resolved_bundle_out(): tarefas agendadas rodam sem
    carregar o .env, então sem isso 'deploy' falharia todo mês por falta de
    fonte (nem --url nem QUION_ICP_CHAIN_URL estariam disponíveis).
    """
    url = os.getenv("QUION_ICP_CHAIN_URL", "")
    if not url:
        dotenv_file = _REPO_DIR / ".env"
        if dotenv_file.exists():
            try:
                from dotenv import dotenv_values

                url = dotenv_values(dotenv_file).get("QUION_ICP_CHAIN_URL") or ""
            except ImportError:
                pass
    return url


# ── Linux / cron ──────────────────────────────────────────────────────────────


def _cron_line() -> str:
    python = _venv_python()
    script = _bundle_script()
    out = _resolved_bundle_out()
    url = _resolved_chain_url()
    if not url:
        _log.warning(
            "QUION_ICP_CHAIN_URL não configurada no .env — a tarefa agendada "
            "falhará por falta de fonte. Configure-a antes de confiar no refresh automático."
        )
    url_arg = f' --url "{url}"' if url else ""
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    return (
        f"{_CRON_SCHEDULE} "
        f'cd "{_REPO_DIR}" && '
        f'"{python}" "{script}" deploy --out "{out}"{url_arg} '
        f'>> "{_LOG_FILE}" 2>&1 '
        f"{_CRON_MARKER}"
    )


def _read_crontab() -> str:
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    # exit 1 + "no crontab" é saída normal quando não há crontab
    if result.returncode != 0 and "no crontab" not in result.stderr.lower():
        raise RuntimeError(f"crontab -l falhou: {result.stderr.strip()}")
    return result.stdout


def _write_crontab(content: str) -> None:
    proc = subprocess.run(["crontab", "-"], input=content, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"crontab - falhou: {proc.stderr.strip()}")


def _linux_install() -> int:
    line = _cron_line()
    _log.info("Instalando entrada cron…")
    _log.info("Linha: %s", line)
    try:
        current = _read_crontab()
        # Remove entrada anterior (idempotente)
        lines = [linha for linha in current.splitlines() if _CRON_MARKER not in linha]
        lines.append(line)
        new_content = "\n".join(lines) + "\n"
        _write_crontab(new_content)
        _log.info("Entrada cron instalada. Log em: %s", _LOG_FILE)
        return 0
    except RuntimeError as exc:
        _log.error("%s", exc)
        return 1
    except FileNotFoundError:
        _log.error("'crontab' não encontrado — sistema não suporta cron.")
        return 1


def _linux_status() -> int:
    try:
        current = _read_crontab()
        entries = [linha for linha in current.splitlines() if _CRON_MARKER in linha]
        if entries:
            _log.info("Entrada cron encontrada:\n%s", "\n".join(entries))
            return 0
        _log.warning("Nenhuma entrada cron para '%s'.", _TASK_NAME)
        return 1
    except (RuntimeError, FileNotFoundError) as exc:
        _log.error("%s", exc)
        return 1


def _linux_uninstall() -> int:
    try:
        current = _read_crontab()
        lines = [linha for linha in current.splitlines() if _CRON_MARKER not in linha]
        removed = len(current.splitlines()) - len(lines)
        if removed == 0:
            _log.warning("Nenhuma entrada cron para '%s' — nada a remover.", _TASK_NAME)
            return 0
        new_content = "\n".join(lines) + "\n" if lines else ""
        _write_crontab(new_content)
        _log.info("Entrada cron removida (%d linha(s)).", removed)
        return 0
    except (RuntimeError, FileNotFoundError) as exc:
        _log.error("%s", exc)
        return 1


# ── dispatch ──────────────────────────────────────────────────────────────────


def _dispatch(op: str) -> int:
    if platform.system() == "Windows":
        _log.error("Agendamento disponível só em Linux (cron). No Windows, rode icp_bundle.py deploy manualmente.")
        return 1
    return {"install": _linux_install, "status": _linux_status, "uninstall": _linux_uninstall}[op]()


def main() -> None:
    parser = argparse.ArgumentParser(description="Gerencia agendamento mensal do refresh ICP-Brasil")
    parser.add_argument(
        "command",
        choices=["install", "status", "uninstall"],
        help="install: registra tarefa | status: exibe situação | uninstall: remove",
    )
    args = parser.parse_args()
    sys.exit(_dispatch(args.command))


if __name__ == "__main__":
    main()
