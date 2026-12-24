#!/usr/bin/env python3
"""
check_casos_conformance.py — QiON Casos de Teste Manual Conformance Checker
Detects CT1 (arquivo de tests/manual/ que não abre, ou campo que falta, sobra ou tem valor fora da lista).
Detects CT2 (nome de arquivo ou ID de caso fora do padrão, ou ID repetido).
Detects CT3 (catálogo diferente da especificação: padrão, módulo ou jornada sem caso, ou onda errada).
Detects CT4 (campo "regra" que aponta arquivo que não existe).
Reference: docs/especificacao_testes_manuais_qion.md §3.1.
Limite: chave repetida no mesmo bloco YAML não é vista (fica valendo a última).
Returns exit code 1 if any violations are found.

Usage: python scripts/check_casos_conformance.py [--summary]
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _catalogo_testes as catalogo  # noqa: E402

ROOT = Path(__file__).parent.parent

violations: dict[str, list[tuple]] = defaultdict(list)

RULES = {
    "CT1": "CT1 — caso de teste manual com campo que falta, sobra ou tem valor fora da lista",
    "CT2": "CT2 — arquivo ou ID de caso de teste manual fora do padrão ou repetido",
    "CT3": "CT3 — catálogo de testes manuais diferente da especificação (padrão, módulo, jornada ou onda)",
    "CT4": "CT4 — caso de teste manual que cita arquivo que não existe",
}

VALORES = {
    "papeis": {"administrador", "profissional", "colaborador", "sem-login"},
    "ambiente": {"qualquer", "computador", "servidor"},
    "viewport": {"computador", "celular", "ambos"},
    "criticidade": {"bloqueante", "alta", "media", "baixa"},
}
LISTAS_DE_TEXTO = {"regra", "pre_condicoes", "passos", "esperado"}
CAMPOS = {"id", "titulo", "automatizavel", *VALORES, *LISTAS_DE_TEXTO}


def add(rule: str, path: Path, lineno: int, line: str):
    violations[rule].append((path.relative_to(ROOT).as_posix(), lineno, line.strip()[:120]))


def _linha(texto: str, caso_id) -> int:
    forma = re.compile(rf"""\s*(?:- +)?id:\s*(['"]?){re.escape(str(caso_id))}\1\s*(?: #.*)?""")
    for numero, linha in enumerate(texto.splitlines(), start=1):
        if forma.fullmatch(linha):
            return numero
    return 1


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _lista_de_textos(valor) -> bool:
    return isinstance(valor, list) and bool(valor) and all(_texto(item) for item in valor)


def _lista_sem_repetir(valor) -> bool:
    return _lista_de_textos(valor) and len(valor) == len(set(valor))


def _valor_aceito(campo: str, valor) -> bool:
    if campo in LISTAS_DE_TEXTO:
        return _lista_de_textos(valor)
    if campo == "papeis":
        return _lista_sem_repetir(valor) and set(valor) <= VALORES[campo]
    if campo == "modulos":
        return _lista_sem_repetir(valor)
    if campo == "titulo":
        # Quebra de linha no título partiria em duas a linha da tabela de gerar_ciclo_testes.py.
        return _texto(valor) and valor.splitlines() == [valor]
    if campo == "automatizavel":
        return isinstance(valor, bool)
    if campo in VALORES:
        return isinstance(valor, str) and valor in VALORES[campo]
    return _texto(valor)


def _carregar() -> list[tuple[Path, str, dict]]:
    carregados = []
    for path in catalogo.arquivos(ROOT):
        try:
            texto = path.read_text(encoding="utf-8")
            dados = yaml.safe_load(texto)
        except (yaml.YAMLError, ValueError) as erro:
            add("CT1", path, 1, f"o arquivo não abre: {type(erro).__name__}")
            continue
        casos = dados.get("casos") if isinstance(dados, dict) else None
        if not (isinstance(casos, list) and casos and all(isinstance(caso, dict) for caso in casos)):
            add("CT1", path, 1, "o arquivo precisa de modulo e de uma lista casos com pelo menos um caso")
            continue
        carregados.append((path, texto, dados))
    return carregados


# ── CT1: campos e valores ────────────────────────────────────────────────────


def check_ct1(carregados):
    for path, texto, dados in carregados:
        e_padrao = path.stem == "P"
        do_arquivo = {"modulo", "casos"} if e_padrao else {"modulo", "onda", "casos"}
        for campo in sorted(do_arquivo ^ set(dados), key=str):
            add("CT1", path, 1, f"campo do arquivo que {'falta' if campo in do_arquivo else 'sobra'}: {campo}")
        esperados = CAMPOS | {"modulos"} if e_padrao else CAMPOS
        for caso in dados["casos"]:
            linha = _linha(texto, caso.get("id"))
            for campo in sorted(esperados ^ set(caso), key=str):
                problema = "falta" if campo in esperados else "sobra"
                add("CT1", path, linha, f"{caso.get('id')}: campo que {problema}: {campo}")
            for campo in sorted(esperados & set(caso)):
                if not _valor_aceito(campo, caso[campo]):
                    add("CT1", path, linha, f"{caso.get('id')}: valor não aceito em {campo}: {caso[campo]!r}")


# ── CT2: nome do arquivo e IDs ───────────────────────────────────────────────


def check_ct2(carregados):
    vistos = set()
    for path, texto, dados in carregados:
        if path.name != f"{dados.get('modulo')}.yml":
            add("CT2", path, 1, f"o arquivo do módulo {dados.get('modulo')} se chama {dados.get('modulo')}.yml")
        forma = rf"{path.stem}\d+" if path.stem in {"P", "J"} else rf"{path.stem}-\d{{2}}"
        for caso in dados["casos"]:
            caso_id = str(caso.get("id"))
            if not re.fullmatch(forma, caso_id):
                add("CT2", path, _linha(texto, caso_id), f"ID fora do padrão: {caso_id}")
            if caso_id in vistos:
                add("CT2", path, _linha(texto, caso_id), f"ID repetido: {caso_id}")
            vistos.add(caso_id)


# ── CT3: catálogo × especificação ────────────────────────────────────────────


def check_ct3(carregados):
    especificacao = ROOT / catalogo.ESPECIFICACAO
    texto_da_especificacao = catalogo.texto_da_especificacao(ROOT)
    modulos = catalogo.modulos(texto_da_especificacao)
    ondas = catalogo.ondas(texto_da_especificacao)
    por_arquivo = {path.stem: (path, texto, dados) for path, texto, dados in carregados}

    for nome, ids in (
        ("P", catalogo.padroes(texto_da_especificacao)),
        ("J", catalogo.jornadas(texto_da_especificacao)),
    ):
        no_catalogo = {str(caso.get("id")) for caso in por_arquivo[nome][2]["casos"]} if nome in por_arquivo else set()
        if not ids:
            add("CT3", especificacao, 1, f"nenhum {nome} achado nas tabelas da especificação")
        for caso_id in sorted(set(ids) ^ no_catalogo):
            onde = "no catálogo" if caso_id in ids else "na especificação"
            add("CT3", especificacao, 1, f"{caso_id} não está {onde}")

    if not modulos:
        add("CT3", especificacao, 1, "nenhum módulo achado na §3.2 da especificação")
    for modulo in sorted(set(modulos) ^ (set(por_arquivo) - {"P", "J"})):
        onde = f"em {catalogo.PASTA}/" if modulo in modulos else "na §3.2"
        add("CT3", especificacao, 1, f"módulo {modulo} não está {onde}")

    for nome, (path, texto, dados) in por_arquivo.items():
        if nome == "P":
            for caso in dados["casos"]:
                citados = caso.get("modulos")
                for modulo in citados if isinstance(citados, list) else []:
                    if modulo not in modulos:
                        add("CT3", path, _linha(texto, caso.get("id")), f"{caso.get('id')}: módulo {modulo} não existe")
            continue
        esperada = catalogo.ONDA_DAS_JORNADAS if nome == "J" else ondas.get(nome)
        if dados.get("onda") != esperada:
            add("CT3", path, 1, f"onda {dados.get('onda')} no arquivo e {esperada} na §5 da especificação")


# ── CT4: arquivo citado em "regra" ───────────────────────────────────────────


def check_ct4(carregados):
    for path, texto, dados in carregados:
        for caso in dados["casos"]:
            regras = caso.get("regra")
            for regra in regras if isinstance(regras, list) else []:
                citado = str(regra).split(" ", 1)[0]
                if not (ROOT / citado).is_file():
                    add("CT4", path, _linha(texto, caso.get("id")), f"{caso.get('id')}: {citado} não existe")


def main():
    summary_only = "--summary" in sys.argv

    carregados = _carregar()
    check_ct1(carregados)
    check_ct2(carregados)
    check_ct3(carregados)
    check_ct4(carregados)

    total = 0
    print("=" * 72)
    print("QiON - Relatorio de Conformidade Casos de Teste Manual")
    print("=" * 72)
    for key, label in RULES.items():
        items = violations.get(key, [])
        count = len(items)
        total += count
        status = "OK  0" if count == 0 else f"NOK {count}"
        print(f"\n[{status}] {label}")
        if not summary_only and items:
            for path, lineno, snippet in items[:20]:
                print(f"    {path}:{lineno}")
                print(f"      {snippet}")
            if len(items) > 20:
                print(f"    … +{len(items) - 20} more")

    print("\n" + "=" * 72)
    print(f"TOTAL: {total} violacao(oes) encontrada(s)")
    print("=" * 72)

    return 1 if total > 0 else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
