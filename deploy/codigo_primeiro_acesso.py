# Código de primeiro acesso do /identity/setup (item 19.43): o código vai a quem fará o 1º cadastro; o .env, só o hash.
import hashlib
import re
import secrets
import sys

ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_GRUPOS = 4
_TAMANHO_GRUPO = 4


def normalizar(codigo: str) -> str:
    return re.sub(r"[\s-]", "", codigo).upper()


def calcular_hash(codigo: str) -> str:
    return hashlib.sha256(normalizar(codigo).encode("utf-8")).hexdigest()


def gerar() -> tuple[str, str]:
    grupos = ["".join(secrets.choice(ALFABETO) for _ in range(_TAMANHO_GRUPO)) for _ in range(_GRUPOS)]
    codigo = "-".join(grupos)
    return codigo, calcular_hash(codigo)


def main() -> int:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    codigo, hash_codigo = gerar()
    print(f"Código de primeiro acesso (uso único; entregar a quem fará o primeiro cadastro): {codigo}")
    print(f"Linha do .env da instância: QUION_PRIMEIRO_ACESSO_HASH={hash_codigo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
