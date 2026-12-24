#!/usr/bin/env python3
"""
Executa a migração técnica (implantação) de um sistema legado para o QiON.

Uso:
  python scripts/implantacao.py --pacote <dir> --origem <nome> --dry-run   (default)
  python scripts/implantacao.py --pacote <dir> --origem <nome> --executar

--origem é o nome da base legada: com ele, uma nova importação da mesma base pula o que já entrou (item 24.45).
Sem ele, nada é pulado.
"""

import argparse
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
_log = logging.getLogger("implantacao")

_PROJ_DIR = Path(__file__).parent.parent
if str(_PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(_PROJ_DIR))


def _carregar_identidade() -> None:
    from app.database import get_connection
    from app.services import identidade_sistema

    conn = get_connection()
    try:
        identidade_sistema.carregar(conn)
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Implantação de sistema legado no QiON")
    parser.add_argument("--pacote", required=True, type=Path, help="Diretório do pacote de implantação")
    parser.add_argument("--origem", default=None, help="Nome da base legada (a mesma em todas as importações dela)")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument(
        "--dry-run", action="store_true", default=True, help="Executa todas as validações sem gravar nada (default)"
    )
    modo.add_argument(
        "--executar", action="store_true", help="Grava no banco — exige dry-run limpo prévio do mesmo pacote"
    )
    args = parser.parse_args()

    from app.services.implantacao import orquestrador

    # Item 24.126: nome escolhido na tela nos e-mails e avisos, como no início do servidor (app/main.py).
    _carregar_identidade()

    if args.executar:
        _log.info("Modo: --executar (backup físico do banco antes de gravar)")
    else:
        _log.info("Modo: --dry-run (nenhuma escrita será feita)")

    origem = " ".join(args.origem.split()) if args.origem else None
    sys.exit(orquestrador.executar_pipeline(args.pacote, executar=args.executar, origem=origem))


if __name__ == "__main__":
    main()
