"""
Entrypoint do QiON.

Uso:
    python start.py                  # porta padrão (QUION_PORT ou 8000)
    python start.py --port 8001      # porta alternativa
    python start.py --no-browser     # sem abertura automática do browser
"""

import argparse
import socket
import sys
import threading
import time
import webbrowser


def _check_python_version() -> None:
    if sys.version_info < (3, 12):  # noqa: UP036 -- checagem em runtime do interpretador real, não código morto
        print(
            f"[ERRO] Python 3.12+ é necessário.\n"
            f"       Versão atual: {sys.version.split()[0]}\n"
            f"       Instale em: https://www.python.org/downloads/"
        )
        sys.exit(1)


def _check_imports() -> None:
    missing = []
    for pkg in ("fastapi", "uvicorn", "jinja2"):
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[ERRO] Dependências ausentes: {', '.join(missing)}\n       Execute: pip install -r requirements.txt")
        sys.exit(1)


def _check_port(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        if s.connect_ex((host, port)) == 0:
            print(
                f"[ERRO] Porta {port} já está em uso em {host}.\n"
                f"       Outra instância do QiON pode estar rodando.\n"
                f"       Use --port para escolher uma porta diferente."
            )
            sys.exit(1)


def _open_browser(url: str, delay: float = 1.2) -> None:
    time.sleep(delay)
    webbrowser.open(url)


def main() -> None:
    _check_python_version()
    _check_imports()

    parser = argparse.ArgumentParser(description="QiON — Gestão de Atendimentos")
    parser.add_argument("--port", type=int, default=None, help="Porta HTTP (padrão: QUION_PORT ou 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Não abrir o browser automaticamente")
    args = parser.parse_args()

    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        from pathlib import Path as _Path

        load_dotenv(_Path(__file__).parent / ".env")

    import os

    host = os.getenv("QUION_HOST", "127.0.0.1")
    port = args.port or int(os.getenv("QUION_PORT", "8000"))

    _check_port(host, port)

    from app.database import run_migrations

    run_migrations()

    # ── Servidor principal ────────────────────────────────────────────────────
    url = f"http://{host}:{port}/atendimento"
    print(f"[QiON] Iniciando em {url}")

    if not args.no_browser:
        t = threading.Thread(target=_open_browser, args=(url,), daemon=True)
        t.start()

    import uvicorn

    try:
        uvicorn.run("app.main:app", host=host, port=port)
    except (KeyboardInterrupt, SystemExit):
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
