#!/usr/bin/env python3
"""
Checagem consultiva de veracidade das pendências registradas na memória persistente do
Claude Code para este projeto (C-07 / R6-09).

Enquanto `check_claude_memory_freshness.py` mede *idade* de arquivo, este script mede se uma
alegação de pendência ("achado pendente", "PR draft #N", "candidato a prompt futuro") ainda é
verdade contra o repositório real — commits citados podem já estar mesclados, arquivos citados podem
não existir mais. O estado de cada PR citada é mostrado, mas não conta como evidência de desatualização: depende
do `gh` e da rede, e o resultado mudaria de máquina para máquina (item 17.39). Só commit já em `main` e arquivo
que sumiu contam.

Não conta como pendência (item 17.39): a palavra dentro de um nome (`check_claude_memory_pendencias.py`,
`regras-pendentes`), a expressão "script de pendências", a frase que nega a pendência ("nada pendente",
"não há mais pendência", "nenhuma pendência", "sem pendências") ou que a dá como resolvida ("pendências …
fechadas", "resolvidas", "históricas") na mesma frase, e "PR draft #" sem número (como `'PR draft #N'`).

Lê cada arquivo de memória (`*.md`, exceto o índice `MEMORY.md`) na pasta apontada por
`CLAUDE_MEMORY_DIR` (ou pelo caminho documentado em
docs/protocolo_revisao_memoria_claude_code.md quando a variável não está definida), procura por
frases-gatilho de pendência e, no trecho encontrado, extrai e verifica hashes de commit,
referências a PR e caminhos de arquivo citados. O `originSessionId` (UUID) não conta como commit. Nome
de arquivo sem caminho é procurado pelo nome entre os arquivos rastreados e na pasta de memória; trecho
entre crases que não tem cara de arquivo (com `*`, espaço ou barra invertida, ou sem a extensão de algum
arquivo rastreado, como `os.getenv`) é ignorado. Caminho absoluto (começa por `/`, como
`/opt/qion/deploy/backup.sh`) é do servidor, não do repositório, e também é ignorado. Caminho cujo 1º
trecho é o nome de outro repositório irmão (pasta com `.git` ao lado deste, como
`qion-operacao/docs/x.md`) é desse repositório e também é ignorado.

Ao fim de cada rodada, a lista de ocorrências (uma chave sha256 por ocorrência: arquivo, gatilho e
parágrafo, sem o bloco `metadata:` do frontmatter, para que a troca do `modified:` não mude a chave) é
gravada em `.pendencias_estado.json`, na mesma pasta de memória e fora do repositório. Na rodada
seguinte, o script compara com essa lista e mostra as ocorrências novas e as que sumiram.

Ocorrência com evidência de desatualização num arquivo que tem nota de revisão (parágrafo que começa
com `**Revisão AAAA-MM-DD:**`, como pede docs/protocolo_revisao_memoria_claude_code.md) conta como já
revisada: o RESUMO separa essas das que ainda falta revisar, e o arquivo aparece com "(com nota de
revisão)".

Uso:
    python scripts/check_claude_memory_pendencias.py
    python scripts/check_claude_memory_pendencias.py --sem-gravar

Com `--sem-gravar` a rodada compara com a lista anterior, mas não a regrava: serve para investigar fora do
Passo 8.3 sem mudar a base da próxima release.

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas pelo
protocolo de release (docs/prompt_governanca_versao.md, Passo 8.3), junto de
check_claude_memory_freshness.py. Nunca edita os arquivos de memória de CLAUDE_MEMORY_DIR; o único
arquivo que grava lá é a lista `.pendencias_estado.json`.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import date
from pathlib import Path, PurePath

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _pasta_da_memoria(raiz: PurePath) -> Path:
    # O Claude Code nomeia a pasta do projeto pelo caminho do repositório, com "-" no lugar de ":", "\", "/" e afins.
    nome = re.sub(r"[^A-Za-z0-9]", "-", str(raiz))
    return Path.home() / ".claude" / "projects" / (nome[:1].lower() + nome[1:]) / "memory"


_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_MEMORY_DIR = _pasta_da_memoria(_REPO_ROOT)
_ESTADO_NOME = ".pendencias_estado.json"

_GATILHOS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("achado pendente", re.compile(r"achado\s+pendente")),
    ("pendente", re.compile(r"(?<![\w-])pend(?:ente|encia)s?(?![\w-])")),
    ("pr draft #", re.compile(r"pr\s+draft\s*#\d")),
    ("candidato a prompt futuro", re.compile(r"candidato\s+a\s+(?:\S+\s+){0,2}prompt\s+futuro")),
)
_TRECHO_MAX = 200
_FRASES_RE = re.compile(r"[.;!?](?=\s)|\n")
_SCRIPT_DE_PENDENCIAS_RE = re.compile(r"script\s+de\s+pendencias")
_NEGACAO_RE = re.compile(r"\b(?:nada|nenhum|nenhuma|sem)\s+pend|\bnao\s+ha\s+(?:mais\s+)?pend")
_RESOLUCAO_RE = re.compile(r"\b(?:fechad|resolvid|historic)[ao]s?\b")


def _normalizar(texto: str) -> str:
    """
    Remove acentos (decomposição NFKD + descarte de marcas combinantes) e converte para
    minúsculas. Usada só para DETECTAR o gatilho — o trecho exibido ao usuário e a extração de
    commit/PR/arquivo continuam operando sobre o texto original, nunca sobre o normalizado.
    """
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return sem_acento.lower()


_COMMIT_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_PR_RE = re.compile(r"(?:PR\s*)?#(\d+)", re.IGNORECASE)
_ARQUIVO_RE = re.compile(r"`([^`]+\.[a-zA-Z0-9]+(?::[\d,-]+)?)`")
_LINHAS_RE = re.compile(r":[\d,-]+$")
_CAMINHO_RE = re.compile(r"[\w./-]+")
_METADATA_RE = re.compile(r"^metadata:[ \t]*\n(?:[ \t]+[^\n]*(?:\n|$))*", re.MULTILINE)
_NOTA_REVISAO_RE = re.compile(r"\*\*Revisão \d{4}-\d{2}-\d{2}:\*\*")


def _casa_gatilho(gatilho_label: str, gatilho_regex: re.Pattern[str], normalizado: str) -> bool:
    if gatilho_label != "pendente":
        return bool(gatilho_regex.search(normalizado))
    for frase in _FRASES_RE.split(normalizado):
        frase = _SCRIPT_DE_PENDENCIAS_RE.sub(" ", frase)
        if gatilho_regex.search(frase) and not _NEGACAO_RE.search(frase) and not _RESOLUCAO_RE.search(frase):
            return True
    return False


def _paragrafos(texto: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]


def _trecho_com_gatilho(paragrafo: str) -> str:
    return paragrafo[:_TRECHO_MAX].replace("\n", " ")


def _verificar_commit(hash_: str) -> str:
    existe = (
        subprocess.run(
            ["git", "cat-file", "-e", hash_],
            cwd=_REPO_ROOT,
            capture_output=True,
        ).returncode
        == 0
    )
    if not existe:
        return "não encontrado"
    mesclado = (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", hash_, "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
        ).returncode
        == 0
    )
    return "mesclado em main" if mesclado else "existe mas não mesclado"


def _verificar_pr(numero: str) -> str:
    if not shutil.which("gh"):
        return "não verificável sem gh nesta execução"
    proc = subprocess.run(
        ["gh", "pr", "view", numero, "--json", "state,mergedAt,title"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return "não verificável sem gh nesta execução"
    return proc.stdout.strip()


@functools.cache
def _indice_rastreados() -> tuple[frozenset[str], frozenset[str]]:
    proc = subprocess.run(["git", "ls-files", "-z"], cwd=_REPO_ROOT, capture_output=True, encoding="utf-8")
    if proc.returncode != 0:
        return frozenset(), frozenset()
    nomes = frozenset(p.rsplit("/", 1)[-1] for p in proc.stdout.split("\0") if p)
    return nomes, frozenset(Path(nome).suffix.lower() for nome in nomes)


@functools.cache
def _outros_repositorios(raiz: Path = _REPO_ROOT) -> frozenset[str]:
    try:
        irmas = list(raiz.parent.iterdir())
    except OSError:
        return frozenset()
    nomes = set()
    for pasta in irmas:
        try:
            if pasta != raiz and pasta.is_dir() and (pasta / ".git").exists():
                nomes.add(pasta.name)
        except OSError:
            continue
    return frozenset(nomes)


def _verificar_arquivo(referencia: str, memory_dir: Path) -> str | None:
    caminho = _LINHAS_RE.sub("", referencia)
    if not _CAMINHO_RE.fullmatch(caminho):
        return None
    if caminho.startswith("/"):
        return None
    if "/" in caminho:
        if caminho.split("/", 1)[0] in _outros_repositorios():
            return None
        return "existe" if (_REPO_ROOT / caminho).exists() else "não encontrado"
    nomes, sufixos = _indice_rastreados()
    if Path(caminho).suffix.lower() not in sufixos:
        return None
    return "existe" if caminho in nomes or (memory_dir / caminho).is_file() else "não encontrado"


def _checar_paragrafo(paragrafo: str, gatilho_label: str, memory_dir: Path) -> tuple[str, list[str], bool]:
    trecho = _trecho_com_gatilho(paragrafo)
    linhas = [f'  Gatilho: "{gatilho_label}" — trecho: "{trecho}"']
    desatualizado = False

    for hash_ in _COMMIT_RE.findall(_UUID_RE.sub(" ", paragrafo)):
        resultado = _verificar_commit(hash_)
        linhas.append(f"    Commit {hash_}: {resultado}")
        if resultado == "mesclado em main":
            desatualizado = True

    for numero in _PR_RE.findall(paragrafo):
        resultado = _verificar_pr(numero)
        linhas.append(f"    PR #{numero}: {resultado}")

    for referencia in _ARQUIVO_RE.findall(paragrafo):
        resultado = _verificar_arquivo(referencia, memory_dir)
        if resultado is None:
            continue
        linhas.append(f"    Arquivo `{referencia}`: {resultado}")
        if resultado == "não encontrado":
            desatualizado = True

    return trecho or "", linhas, desatualizado


def _sem_metadata(paragrafo: str) -> str:
    return _METADATA_RE.sub("", paragrafo)


def _chave_ocorrencia(arquivo: str, gatilho_label: str, paragrafo: str) -> str:
    return hashlib.sha256(f"{arquivo}\0{gatilho_label}\0{_sem_metadata(paragrafo)}".encode()).hexdigest()


def _ler_estado(caminho_estado: Path) -> tuple[dict[str, dict[str, str]] | None, str]:
    if not caminho_estado.is_file():
        return None, ""
    try:
        estado = json.loads(caminho_estado.read_text(encoding="utf-8"))
        ocorrencias = estado["ocorrencias"]
        if not isinstance(ocorrencias, dict) or not all(isinstance(o, dict) for o in ocorrencias.values()):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        print(f"[claude-memory-pendencias] AVISO: lista anterior ilegível em {caminho_estado}; tratada como ausente.")
        return None, ""
    return ocorrencias, str(estado.get("gerado_em", "data desconhecida"))


def _gravar_estado(caminho_estado: Path, ocorrencias: dict[str, dict[str, str]]) -> bool:
    conteudo = json.dumps(
        {"gerado_em": date.today().isoformat(), "ocorrencias": ocorrencias},
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    try:
        with open(caminho_estado, "w", encoding="utf-8", newline="\n") as arquivo:
            arquivo.write(conteudo + "\n")
    except OSError as erro:
        print(f"[claude-memory-pendencias] AVISO: não foi possível gravar a lista em {caminho_estado}: {erro}")
        return False
    return True


def _ordem(ocorrencia: dict[str, str]) -> tuple[str, str, str]:
    return (str(ocorrencia.get("arquivo", "")), str(ocorrencia.get("gatilho", "")), str(ocorrencia.get("trecho", "")))


def _comparar_com_anterior(caminho_estado: Path, atuais: dict[str, dict[str, str]], gravar: bool = True) -> None:
    anteriores, gerado_em = _ler_estado(caminho_estado)
    if anteriores is not None:
        novas = sorted((atuais[c] for c in atuais.keys() - anteriores.keys()), key=_ordem)
        sumidas = sorted((anteriores[c] for c in anteriores.keys() - atuais.keys()), key=_ordem)
        print(
            f"[claude-memory-pendencias] ESTADO: comparado com a lista de {gerado_em}: "
            f"{len(novas)} nova(s), {len(sumidas)} que sumiram."
        )
        for rotulo, lista in (("Nova", novas), ("Sumiu", sumidas)):
            for ocorrencia in lista:
                arquivo, gatilho, trecho = _ordem(ocorrencia)
                print(f'[claude-memory-pendencias]   {rotulo}: {arquivo} — gatilho "{gatilho}" — trecho: "{trecho}"')
    if not gravar:
        print("[claude-memory-pendencias] ESTADO: lista desta rodada não gravada (--sem-gravar).")
        return
    if _gravar_estado(caminho_estado, atuais) and anteriores is None:
        print(f"[claude-memory-pendencias] ESTADO: sem lista anterior; lista desta rodada gravada em {caminho_estado}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pendências da memória do Claude Code (consultivo, sempre exit 0).")
    parser.add_argument("--sem-gravar", action="store_true", help="compara com a lista anterior sem regravá-la")
    args = parser.parse_args(argv or [])
    env_definida = "CLAUDE_MEMORY_DIR" in os.environ
    memory_dir = Path(os.environ.get("CLAUDE_MEMORY_DIR", str(_DEFAULT_MEMORY_DIR)))

    print(f"[claude-memory-pendencias] Pasta de memória: {memory_dir}")

    if not memory_dir.is_dir():
        if env_definida:
            print(
                "[claude-memory-pendencias] ERRO: CLAUDE_MEMORY_DIR está definida mas o diretório "
                "não existe — verifique a variável de ambiente."
            )
        else:
            print(
                "[claude-memory-pendencias] AVISO: pasta de memória não encontrada neste ambiente "
                "— checagem não pôde rodar por falta do diretório."
            )
        return 0

    total_ocorrencias = 0
    total_desatualizadas = 0
    total_revisadas = 0
    atuais: dict[str, dict[str, str]] = {}

    for caminho in sorted(memory_dir.glob("*.md")):
        if caminho.name == "MEMORY.md":
            continue
        texto = caminho.read_text(encoding="utf-8", errors="replace")
        blocos_arquivo: list[str] = []
        paragrafos = _paragrafos(texto)
        com_nota = any(_NOTA_REVISAO_RE.match(p) for p in paragrafos)

        for paragrafo in paragrafos:
            paragrafo_normalizado = _normalizar(paragrafo)
            for gatilho_label, gatilho_regex in _GATILHOS:
                if not _casa_gatilho(gatilho_label, gatilho_regex, paragrafo_normalizado):
                    continue
                total_ocorrencias += 1
                trecho, linhas, desatualizado = _checar_paragrafo(paragrafo, gatilho_label, memory_dir)
                chave = _chave_ocorrencia(caminho.name, gatilho_label, paragrafo)
                atuais.setdefault(chave, {"arquivo": caminho.name, "gatilho": gatilho_label, "trecho": trecho})
                if desatualizado:
                    total_desatualizadas += 1
                    total_revisadas += 1 if com_nota else 0
                blocos_arquivo.extend(linhas)

        if blocos_arquivo:
            print(f"[claude-memory-pendencias] {caminho.name}{' (com nota de revisão)' if com_nota else ''}:")
            for linha in blocos_arquivo:
                print(f"[claude-memory-pendencias]{linha}")

    print(
        f"[claude-memory-pendencias] RESUMO: {total_ocorrencias} ocorrência(s) de pendência "
        f"encontrada(s), {total_desatualizadas} com evidência de estarem desatualizadas; "
        f"{total_revisadas} delas em arquivo com nota de revisão, {total_desatualizadas - total_revisadas} a revisar."
    )
    _comparar_com_anterior(memory_dir / _ESTADO_NOME, atuais, gravar=not args.sem_gravar)

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
