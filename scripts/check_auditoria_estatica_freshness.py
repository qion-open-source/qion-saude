#!/usr/bin/env python3
"""
Checagem consultiva de frescor da última auditoria estática 360° do QiON.

Localiza o relatório mais recente em docs/archive/ (relatorio_auditoria_estatica_360*.md; toda
auditoria 360° completa termina arquivando seu relatório lá — ver docs/prompt_governanca_versao.md,
Passo 8.4) e avisa quando o tempo decorrido desde a data escrita nele (linha "**Data:** AAAA-MM-DD")
ultrapassa o limiar trimestral. A data de modificação do arquivo não serve: um checkout ou a troca de
fins de linha a renova sem auditoria nova (item 19.164).

Não dispara a auditoria sozinho — ela é sempre um prompt gerado do zero a partir do
estado real do sistema no momento em que roda (nunca reaproveitado), seja pelo gatilho recorrente
que este script sinaliza, seja por pedido explícito do usuário para uma versão específica (gatilho
independente, sem checagem automática correspondente).

Uso:
    python scripts/check_auditoria_estatica_freshness.py

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas pelo
protocolo de release (docs/prompt_governanca_versao.md, Passo 8.4).
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
_ARCHIVE = REPO / "docs" / "archive"
_PADRAO = "relatorio_auditoria_estatica_360*.md"
_LIMIAR_DIAS = 90
_DATA = re.compile(r"^\*\*Data:\*\*\s*(\d{4}-\d{2}-\d{2})\b", re.MULTILINE)


def _data_do_relatorio(caminho: Path) -> date | None:
    achado = _DATA.search(caminho.read_text(encoding="utf-8"))
    try:
        return date.fromisoformat(achado.group(1)) if achado else None
    except ValueError:
        return None


def main() -> int:
    candidatos = sorted(_ARCHIVE.glob(_PADRAO))

    print(f"[auditoria-360-freshness] Padrão buscado: docs/archive/{_PADRAO}")

    if not candidatos:
        print(
            "[auditoria-360-freshness] AVISO: nenhum relatório de auditoria 360° encontrado em "
            "docs/archive/ — se já houver clientes reais em produção (não só app.qion.site de "
            "teste), considerar solicitar a primeira rodada."
        )
        return 0

    datados = []
    for caminho in candidatos:
        data = _data_do_relatorio(caminho)
        if data is None:
            print(f"[auditoria-360-freshness] AVISO: sem a linha '**Data:** AAAA-MM-DD': {caminho.name}")
        else:
            datados.append((data, caminho))
    if not datados:
        return 0

    feita_em, mais_recente = max(datados)
    dias = (date.today() - feita_em).days

    print(f"[auditoria-360-freshness] Relatório mais recente: {mais_recente.relative_to(REPO).as_posix()}")
    print(f"[auditoria-360-freshness] Data da auditoria: {feita_em} ({dias} dia(s) atrás)")

    if dias >= _LIMIAR_DIAS:
        print(
            f"[auditoria-360-freshness] AVISO: {dias} dia(s) desde a última auditoria 360° "
            f"(limiar: {_LIMIAR_DIAS} dia(s), ~trimestral). Este é só o gatilho recorrente — "
            "avaliar com o usuário se vale solicitar uma nova rodada para a versão atual. Não "
            "substitui o gatilho independente de solicitação explícita para uma versão específica."
        )
    else:
        faltam = _LIMIAR_DIAS - dias
        print(f"[auditoria-360-freshness] OK: dentro da janela de confiança (faltam {faltam} dia(s) até o aviso).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
