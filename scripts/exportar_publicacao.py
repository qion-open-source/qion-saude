#!/usr/bin/env python3
"""
Gera um snapshot limpo do repositório para publicação, sem histórico e sem criar repositório no destino.

Lista os arquivos de --ref (git ls-tree), remove os de publicacao/exclusoes.txt (menos os de
publicacao/prompts_publicos.txt), grava cada blob em bytes (com o bit de execução dos arquivos 100755 do --ref,
onde o sistema guarda esse bit) e confere conteúdo e nome contra a lista privada de padrões proibidos (por padrão
<qion-operacao>/publicacao/padroes_proibidos.txt, via deploy/contas_provedor.py). Nunca imprime o texto de um
padrão, só o número da linha da regra. Citar um documento que fica fora do snapshot (em docs/archive/ ou um
docs/prompt_*.md excluído) é achado num arquivo publicado fora de docs/ e do CHANGELOG.md, e só aviso dentro deles,
que guardam histórico. Com achado, apaga o snapshot parcial e sai 1. Com --verificar, faz só a
conferência (sobre o blob do ref, sem exigir árvore limpa e sem gravar nada). Com --conferir, compara a árvore do
HEAD de um clone (cópia pública ou cópia do cliente) com o que o --ref exporta: caminho, conteúdo (blob) e modo,
inclusive o bit de execução.

Uso:
    python scripts/exportar_publicacao.py --destino <pasta-fora-do-repositorio> [--ref HEAD] [--padroes <arquivo>]
    python scripts/exportar_publicacao.py --verificar [--ref HEAD] [--padroes <arquivo>]
    python scripts/exportar_publicacao.py --conferir <clone> [--ref HEAD]

Saída: 0 = snapshot limpo; 1 = achado de padrão proibido; 2 = pré-condição não atendida.
No --conferir: 0 = árvore igual; 1 = divergência (FALTA, SOBRA, CONTEUDO ou MODO); 2 = pré-condição não atendida.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent


class _PreCondicao(Exception):
    pass


def _git(repo: Path, *args: str) -> bytes:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise _PreCondicao(f"git {args[0]} falhou: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout


def _regras(texto: str) -> list[str]:
    return [ln.strip() for ln in texto.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def _casa(caminho: str, regra: str) -> bool:
    if regra.endswith("/"):
        return caminho.startswith(regra)
    partes, modelo = caminho.split("/"), regra.split("/")
    return len(partes) == len(modelo) and all(fnmatch.fnmatchcase(p, m) for p, m in zip(partes, modelo, strict=True))


def _ler_regras_do_ref(repo: Path, ref: str, nome: str) -> list[str]:
    return _regras(_git(repo, "show", f"{ref}:publicacao/{nome}").decode("utf-8"))


def _padroes_proibidos(caminho: str | None) -> list[tuple[int, re.Pattern[str]]]:
    if caminho is None:
        spec = importlib.util.spec_from_file_location("contas_provedor", _RAIZ / "deploy" / "contas_provedor.py")
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        try:
            arquivo = modulo.diretorio_operacao() / "publicacao" / "padroes_proibidos.txt"
        except modulo.ContaError as e:
            raise _PreCondicao(str(e)) from e
    else:
        arquivo = Path(caminho)
    if not arquivo.is_file():
        raise _PreCondicao("Lista de padrões proibidos ausente.")
    padroes = []
    for numero, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), start=1):
        if linha.strip() and not linha.lstrip().startswith("#"):
            padroes.append((numero, re.compile(linha.strip(), re.IGNORECASE)))
    if not padroes:
        raise _PreCondicao("Lista de padrões proibidos vazia.")
    return padroes


def _validar_destino(repo: Path, destino: Path) -> None:
    if destino.resolve().is_relative_to(repo.resolve()):
        raise _PreCondicao("--destino não pode ficar dentro do repositório.")
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise _PreCondicao("--destino existe e não está vazio.")


def _separar(repo: Path, ref: str) -> tuple[list[str], list[str]]:
    exclusoes = _ler_regras_do_ref(repo, ref, "exclusoes.txt")
    permitidos = _ler_regras_do_ref(repo, ref, "prompts_publicos.txt")
    arquivos = [a for a in _git(repo, "ls-tree", "-r", "--name-only", "-z", ref).decode("utf-8").split("\0") if a]
    incluidos, excluidos = [], []
    for a in arquivos:
        fora = any(_casa(a, r) for r in exclusoes) and not any(_casa(a, r) for r in permitidos)
        (excluidos if fora else incluidos).append(a)
    return incluidos, excluidos


# Item 19.137: docs/ e o CHANGELOG.md guardam histórico; fora deles, a citação a documento excluído reprova.
def _citacao_reprova(arquivo: str) -> bool:
    return not (arquivo.startswith("docs/") or arquivo == "CHANGELOG.md")


# Item 19.162: cada sinal vale o mesmo que no fnmatch de _casa, mas * e ? só aceitam letra, número, _, - e
# ponto, e a lista [!...] não aceita barra nem espaço: é o que separa a citação do resto da linha. O fnmatch.translate
# resolve [...], [!...] e o [ sem par; o corte tira só a moldura que ele põe em volta, (?s: e )\Z.
def _regex_do_trecho(trecho: str) -> str:
    partes = []
    for sinal in re.findall(r"\[!?\]?[^\]]*\]|[\s\S]", trecho):
        if sinal == "*":
            partes.append(r"[\w.-]*")
        elif sinal == "?":
            partes.append(r"[\w.-]")
        else:
            partes.append(r"(?![/\s])" + fnmatch.translate(sinal)[4:-3])
    return "".join(partes)


# Item 19.158: cita-se documento: viram citação só as regras de docs/ da lista de exclusões (.env.dev.enc é dado
# lido por script). O ponteiro docs/clientes/<cliente>/ com marcador não casa: "<" não entra no padrão.
def _regex_das_citacoes(exclusoes: list[str]) -> re.Pattern[str]:
    partes = []
    for regra in exclusoes:
        if not regra.startswith("docs/"):
            continue
        if regra.endswith("/"):
            partes.append(re.escape(regra) + r"[\w./-]+")
        else:
            partes.append("/".join(_regex_do_trecho(trecho) for trecho in regra.split("/")))
    return re.compile("|".join(partes) or r"(?!)")


# Item 19.158: a própria lista de exclusões cita cada documento que tira do snapshot; ela não conta.
def _citacoes_a_excluidos(
    arquivo: str, texto: str, excluidos: list[str], padrao: re.Pattern[str]
) -> list[tuple[int, str]]:
    if arquivo == "publicacao/exclusoes.txt":
        return []
    citacoes = []
    for n_linha, linha in enumerate(texto.splitlines(), start=1):
        for ref_txt in padrao.findall(linha):
            citado = ref_txt.rstrip(".")
            if any(e.startswith(citado) for e in excluidos):
                citacoes.append((n_linha, citado))
    return citacoes


def _analisar(
    repo: Path, ref: str, padroes_arquivo: str | None, gravar: Callable[[str, bytes], None] | None
) -> tuple[list[str], list[str], list[str], list[str]]:
    padroes = _padroes_proibidos(padroes_arquivo)
    incluidos, excluidos = _separar(repo, ref)
    citaveis = _regex_das_citacoes(_ler_regras_do_ref(repo, ref, "exclusoes.txt"))

    achados: list[str] = []
    avisos: list[str] = []
    for a in incluidos:
        blob = _git(repo, "cat-file", "blob", f"{ref}:{a}")
        for numero, padrao in padroes:
            if padrao.search(a):
                achados.append(f"{a} (nome) regra {numero}")
        if b"\0" not in blob:
            texto = blob.decode("utf-8", "replace")
            for n_linha, linha in enumerate(texto.splitlines(), start=1):
                for numero, padrao in padroes:
                    if padrao.search(linha):
                        achados.append(f"{a}:{n_linha} regra {numero}")
            for n_linha, citado in _citacoes_a_excluidos(a, texto, excluidos, citaveis):
                if _citacao_reprova(a):
                    achados.append(f"{a}:{n_linha} cita {citado}")
                else:
                    avisos.append(f"{a}:{n_linha} cita {citado}")
        if gravar:
            gravar(a, blob)
    return incluidos, excluidos, achados, avisos


def _imprimir_achados_e_avisos(avisos: list[str], achados: list[str]) -> None:
    for linha in avisos:
        print(f"AVISO {linha}")
    for linha in achados:
        print(f"ACHADO {linha}")


def verificar(repo: Path, ref: str, padroes_arquivo: str | None) -> int:
    incluidos, excluidos, achados, avisos = _analisar(repo, ref, padroes_arquivo, None)
    print(
        f"Verificados: {len(incluidos)} | Excluídos: {len(excluidos)} | Achados: {len(achados)} | Avisos: {len(avisos)}"
    )
    _imprimir_achados_e_avisos(avisos, achados)
    return 1 if achados else 0


def exportar(repo: Path, destino: Path, ref: str, padroes_arquivo: str | None) -> int:
    if _git(repo, "status", "--porcelain").strip():
        raise _PreCondicao("Árvore de trabalho suja; faça commit ou descarte antes de exportar.")
    _validar_destino(repo, destino)
    destino_existia = destino.exists()
    executaveis = _executaveis(repo, ref)

    def gravar(caminho: str, blob: bytes) -> None:
        alvo = destino / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(blob)
        if caminho in executaveis:
            # No Windows o chmod não grava o bit de execução: lá, o laço dos Passos 14.2 e 15.2 é que o devolve.
            alvo.chmod(alvo.stat().st_mode | 0o111)

    incluidos, excluidos, achados, avisos = _analisar(repo, ref, padroes_arquivo, gravar)
    print(
        f"Exportados: {len(incluidos)} | Excluídos: {len(excluidos)} | Achados: {len(achados)} | Avisos: {len(avisos)}"
    )
    _imprimir_achados_e_avisos(avisos, achados)
    if achados:
        if destino_existia:
            for filho in destino.iterdir():
                shutil.rmtree(filho) if filho.is_dir() else filho.unlink()
        else:
            shutil.rmtree(destino, ignore_errors=True)
        return 1
    return 0


def _arvore(repo: Path, ref: str) -> dict[str, tuple[str, str]]:
    arvore = {}
    for entrada in _git(repo, "ls-tree", "-r", "-z", ref).decode("utf-8").split("\0"):
        if entrada:
            meta, caminho = entrada.split("\t", 1)
            modo, _tipo, objeto = meta.split(" ")
            arvore[caminho] = (modo, objeto)
    return arvore


def _executaveis(repo: Path, ref: str) -> set[str]:
    return {caminho for caminho, (modo, _objeto) in _arvore(repo, ref).items() if modo == "100755"}


def conferir(repo: Path, clone: Path, ref: str) -> int:
    incluidos = set(_separar(repo, ref)[0])
    esperado = {a: v for a, v in _arvore(repo, ref).items() if a in incluidos}
    obtido = _arvore(clone, "HEAD")
    divergencias = []
    for a in sorted(esperado.keys() | obtido.keys()):
        if a not in obtido:
            divergencias.append(f"FALTA {a}")
        elif a not in esperado:
            divergencias.append(f"SOBRA {a}")
        elif obtido[a][1] != esperado[a][1]:
            divergencias.append(f"CONTEUDO {a}")
        elif obtido[a][0] != esperado[a][0]:
            divergencias.append(f"MODO {a} {obtido[a][0]} (esperado {esperado[a][0]})")
    print(f"Conferidos: {len(esperado)} | Divergências: {len(divergencias)}")
    for linha in divergencias:
        print(linha)
    return 1 if divergencias else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Exporta um snapshot limpo para publicação.")
    modo = p.add_mutually_exclusive_group(required=True)
    modo.add_argument("--destino", help="Pasta de saída, fora do repositório")
    modo.add_argument(
        "--verificar", action="store_true", help="Só confere padrões e avisos; não grava nada nem exige árvore limpa"
    )
    modo.add_argument("--conferir", metavar="CLONE", help="Confere a árvore do HEAD de um clone contra o --ref")
    p.add_argument("--ref", default="HEAD", help="Referência git a exportar (padrão: HEAD)")
    p.add_argument("--padroes", help="Arquivo de padrões proibidos (padrão: <qion-operacao>/publicacao/...)")
    p.add_argument("--repo", default=str(_RAIZ), help="Raiz do repositório (padrão: o deste script)")
    args = p.parse_args(argv)
    try:
        if args.verificar:
            return verificar(Path(args.repo), args.ref, args.padroes)
        if args.conferir:
            return conferir(Path(args.repo), Path(args.conferir), args.ref)
        return exportar(Path(args.repo), Path(args.destino), args.ref, args.padroes)
    except _PreCondicao as e:
        print(f"ERRO: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
