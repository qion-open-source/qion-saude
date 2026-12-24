#!/usr/bin/env python3
"""
QiON — confere o QUION_ADMIN_SECRET de um .env antes de ligar ou reiniciar o serviço (itens 19.165 e 19.191).

Desde o item 25.1 o QiON não sobe com o segredo de sessão ausente, de exemplo ou curto
(app/dependencies.py:exigir_segredo_de_sessao); um deploy que reiniciasse o serviço assim deixaria o
servidor fora do ar. Os deploys rodam este arquivo como ele está na versão nova (git show da tag, ou o
checkout do runner) e param quando ele recusa: antes do checkout ou do envio e, no enviar-codigo.ps1, antes
do restart. Nos runbooks, a atualização de versão também roda o da versão nova; para ligar ou reiniciar o
serviço, vale o arquivo já instalado. Por isso não importa nada de app/ e repete a regra;
tests/deploy/test_conferir_segredo_de_sessao.py confere que as duas recusam os mesmos valores. Nunca
mostra o valor.

Uso:
  python deploy/conferir_segredo_de_sessao.py /opt/qion/.env
  git show <tag>:deploy/conferir_segredo_de_sessao.py | venv/bin/python -I - /opt/qion/.env

Saída 0: segredo serve; 1: recusado; 2: uso errado ou .env ausente.
"""

import sys
from pathlib import Path

from dotenv import dotenv_values

SEGREDO_MINIMO = 32
SEGREDOS_PUBLICOS = {"dev-secret-change-in-production", "TROQUE_POR_STRING_ALEATORIA_LONGA"}
_GERAR = 'python3 -c "import secrets; print(secrets.token_hex(32))"'


def motivo_da_recusa(caminho: Path) -> str | None:
    segredo = (dotenv_values(caminho).get("QUION_ADMIN_SECRET") or "").strip()
    if not segredo:
        return "ausente ou vazio"
    if segredo in SEGREDOS_PUBLICOS:
        return "com um valor de exemplo"
    if len(segredo) < SEGREDO_MINIMO:
        return f"com menos de {SEGREDO_MINIMO} caracteres"
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Uso: python deploy/conferir_segredo_de_sessao.py <caminho do .env>", file=sys.stderr)
        return 2
    caminho = Path(argv[1])
    if not caminho.is_file():
        print(f"QION: {caminho} não existe; o serviço não foi ligado nem reiniciado.", file=sys.stderr)
        return 2
    motivo = motivo_da_recusa(caminho)
    if motivo:
        print(
            f"QION: QUION_ADMIN_SECRET {motivo} em {caminho}: com ele o QiON não sobe; o serviço não foi ligado "
            f"nem reiniciado. Gere um valor com {_GERAR}, grave no .env e rode o comando de novo.",
            file=sys.stderr,
        )
        return 1
    print(f"QUION_ADMIN_SECRET conferido em {caminho} (valor não mostrado).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
