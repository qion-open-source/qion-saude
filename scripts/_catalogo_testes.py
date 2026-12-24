"""Leitura do catálogo de casos de teste manual e das tabelas da especificação que o definem.

Usado por check_casos_conformance.py e gerar_ciclo_testes.py.
"""

import re
from pathlib import Path

import yaml

PASTA = "tests/manual"
ESPECIFICACAO = "docs/especificacao_testes_manuais_qion.md"
ONDA_DAS_JORNADAS = 7
ONDA_CONTINUA = "continuo"


def arquivos(raiz: Path) -> list[Path]:
    return sorted((raiz / PASTA).glob("*.y*ml"))


def ler(caminho: Path):
    return yaml.safe_load(caminho.read_text(encoding="utf-8"))


def texto_da_especificacao(raiz: Path) -> str:
    return (raiz / ESPECIFICACAO).read_text(encoding="utf-8")


def padroes(texto: str) -> list[str]:
    return re.findall(r"^\| (P\d+) \|", texto, re.MULTILINE)


def jornadas(texto: str) -> list[str]:
    return re.findall(r"^\| (J\d+) \|", texto, re.MULTILINE)


def modulos(texto: str) -> list[str]:
    return re.findall(r"^\| `([A-Z]{3})` \| [^|]+ \| [^|]* \| [^|]* \| .*$", texto, re.MULTILINE)


def ondas(texto: str) -> dict[str, int | str]:
    por_modulo: dict[str, int | str] = {}
    for onda, celula in re.findall(r"^\| (\d+|contínuo) \| ([^|]*) \|", texto, re.MULTILINE):
        for modulo in re.findall(r"`([A-Z]{3})`", celula):
            por_modulo[modulo] = int(onda) if onda.isdigit() else ONDA_CONTINUA
    return por_modulo
