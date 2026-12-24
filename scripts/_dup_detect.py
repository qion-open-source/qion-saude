#!/usr/bin/env python3
"""
_dup_detect.py -- primitivas compartilhadas de deteccao de duplicacao (QiON).

Usado pelos verificadores check_ui/js/html/backend/python_conformance.py para a
familia de regras "o mesmo bloco/funcao/query aparece 2+ vezes em arquivos
distintos" (R13/R14, J13/J14, BR10/BR11, A3/A4, H18). Recomendacao arquitetural
original: docs/analise_regras_validacao_conformidade.md § 7.3.

NAO faz parsing de linguagem nenhuma. Cada chamador extrai seus proprios blocos
(o que conta como "uma funcao", "uma regra CSS", "uma query SQL") e filtra `noqa`
antes de reportar -- este modulo so compara e agrupa o que ja vier extraido.

Import defensivo obrigatorio nos checkers (funciona tanto standalone via
`python scripts/check_X.py` quanto sob pytest via `import scripts.check_X`):

    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _dup_detect  # noqa: E402
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_WS_RE = re.compile(r"\s+")


def normalize_line(line: str) -> str:
    return _WS_RE.sub(" ", line.strip())


@dataclass(frozen=True)
class Block:
    path: Path | str
    name: str  # p/ relatorio: nome da funcao/seletor/query/etc.
    lineno: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class DuplicateGroup:
    normalized_key: str
    members: tuple[Block, ...]


def _body_key(lines: tuple[str, ...]) -> tuple[str, ...]:
    # Corpo normalizado: linhas nao-vazias, whitespace colapsado.
    return tuple(n for n in (normalize_line(ln) for ln in lines) if n)


def dedupe_blocks(blocks: list[Block], min_lines: int = 1) -> list[DuplicateGroup]:
    """Agrupa blocks cujo corpo normalizado (linhas nao-vazias, whitespace
    colapsado) e IDENTICO, com >= min_lines linhas nao-vazias, presentes em 2+
    arquivos DISTINTOS. Blocks do mesmo arquivo com corpo igual, sozinhos, NAO
    formam grupo -- cada chamador decide separadamente se quer permitir isso
    (ver nota de BR11 no Diagnostico do prompt)."""
    buckets: dict[tuple[str, ...], list[Block]] = {}
    for b in blocks:
        key = _body_key(b.lines)
        if len(key) < min_lines:
            continue
        buckets.setdefault(key, []).append(b)

    groups: list[DuplicateGroup] = []
    for key, members in buckets.items():
        if len({m.path for m in members}) < 2:
            continue
        ordered = tuple(sorted(members, key=lambda m: (str(m.path), m.lineno)))
        groups.append(DuplicateGroup(normalized_key="\n".join(key), members=ordered))
    groups.sort(key=lambda g: (g.normalized_key, str(g.members[0].path), g.members[0].lineno))
    return groups


@dataclass(frozen=True)
class Span:
    files: tuple[Path, Path]
    starts: tuple[int, int]
    length: int


def _read_norm(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    return [normalize_line(ln) for ln in text.splitlines()]


def _mostly_blank(seq: list[str]) -> bool:
    if not seq:
        return True
    return sum(1 for s in seq if not s) * 2 >= len(seq)


def _maximal_runs(a: list[str], b: list[str], min_lines: int) -> list[tuple[int, int, int]]:
    """Runs maximais de linhas consecutivas identicas (ja normalizadas) entre a e
    b. Retorna (start_a, start_b, length) 0-indexed, length >= min_lines,
    descartando runs majoritariamente em branco. Detecta cada run uma unica vez,
    no seu ponto final -- nao emite as N-k+1 janelas deslizantes de um bloco de
    N linhas, so o span de tamanho N."""
    m, n = len(a), len(b)
    if m < min_lines or n < min_lines:
        return []
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        row, prow = dp[i], dp[i - 1]
        ai = a[i - 1]
        for j in range(1, n + 1):
            if ai == b[j - 1]:
                row[j] = prow[j - 1] + 1

    runs: list[tuple[int, int, int]] = []
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            length = dp[i][j]
            if length < min_lines:
                continue
            if i < m and j < n and dp[i + 1][j + 1] == length + 1:
                continue  # a run ainda se estende -- este nao e o ponto final
            sa, sb = i - length, j - length
            if not _mostly_blank(a[sa : sa + length]):
                runs.append((sa, sb, length))
    return runs


def find_sliding_window_duplicates(files: list[Path], min_lines: int = 10) -> list[Span]:
    """Varre pares de arquivos DISTINTOS por sequencias de min_lines+ linhas
    consecutivas identicas (normalizadas), ignora janelas majoritariamente em
    branco e mescla janelas sobrepostas/adjacentes do mesmo par num span unico
    (nao reporta 6 janelas de 10 linhas para 1 duplicacao real de 15 linhas)."""
    norm: dict[Path, list[str]] = {}
    uniq: list[Path] = []
    seen: set[str] = set()
    for f in files:
        rf = Path(f)
        try:
            resolved = str(rf.resolve())
        except OSError:
            resolved = str(rf)
        if resolved in seen:
            continue
        seen.add(resolved)
        lines = _read_norm(rf)
        if len(lines) >= min_lines:
            norm[rf] = lines
            uniq.append(rf)

    # Filtro de candidatos: so roda o DP em pares que compartilham ao menos uma
    # janela de min_lines linhas nao majoritariamente em branco.
    window_owners: dict[int, set[int]] = {}
    for idx, f in enumerate(uniq):
        lines = norm[f]
        local: set[int] = set()
        for s in range(len(lines) - min_lines + 1):
            w = lines[s : s + min_lines]
            if _mostly_blank(w):
                continue
            local.add(hash(tuple(w)))
        for h in local:
            window_owners.setdefault(h, set()).add(idx)

    candidates: set[tuple[int, int]] = set()
    for owners in window_owners.values():
        if len(owners) < 2:
            continue
        ordered = sorted(owners)
        for x in range(len(ordered)):
            for y in range(x + 1, len(ordered)):
                candidates.add((ordered[x], ordered[y]))

    spans: list[Span] = []
    for i, j in candidates:
        fa, fb = uniq[i], uniq[j]
        for sa, sb, length in _maximal_runs(norm[fa], norm[fb], min_lines):
            spans.append(Span(files=(fa, fb), starts=(sa + 1, sb + 1), length=length))
    spans.sort(key=lambda s: (str(s.files[0]), str(s.files[1]), s.starts, -s.length))
    return spans
