#!/usr/bin/env python3
"""
Checagem consultiva de frescor da versão da Graph API (Meta) usada pelo WhatsApp.

Calcula quantos meses se passaram desde a última confirmação manual da versão vigente
(`_GRAPH_API_VERSION_VERIFICADA_EM` em app/whatsapp/api_client.py) e avisa quando o prazo
estiver próximo da janela de suporte da Meta (~24 meses por versão). Não faz chamada de
rede — apenas aritmética de data sobre uma constante local; reconfirmar a versão real
vigente na Meta continua sendo um passo assistido, feito quando o aviso disparar (ver
docs/prompt_whatsapp_atualizacao_versao_graph_api.md).

Uso:
    python scripts/check_whatsapp_api_freshness.py

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas
pelo protocolo de release (docs/prompt_governanca_versao.md, Passo 8.1) e pela tarefa
agendada trimestral (fora deste repositório).
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.whatsapp.api_client import _GRAPH_API_VERSION, _GRAPH_API_VERSION_VERIFICADA_EM  # noqa: E402

_LIMIAR_MESES = 18


def _meses_decorridos(desde: date, ate: date) -> int:
    return (ate.year - desde.year) * 12 + (ate.month - desde.month) - (1 if ate.day < desde.day else 0)


def main() -> int:
    verificada_em = date.fromisoformat(_GRAPH_API_VERSION_VERIFICADA_EM)
    hoje = date.today()
    meses = _meses_decorridos(verificada_em, hoje)

    print(f"[whatsapp-freshness] Graph API em uso: {_GRAPH_API_VERSION}")
    print(f"[whatsapp-freshness] Última verificação: {_GRAPH_API_VERSION_VERIFICADA_EM} ({meses} mes(es) atrás)")

    if meses >= _LIMIAR_MESES:
        print(
            f"[whatsapp-freshness] AVISO: {meses} mes(es) desde a última verificação "
            f"(limiar: {_LIMIAR_MESES}). Reconfirmar a versão vigente da Graph API nas fontes "
            "oficiais da Meta (developers.facebook.com/docs/graph-api/guides/versioning) e, se "
            "desatualizada, gerar um novo prompt de atualização seguindo o modelo de "
            "docs/prompt_whatsapp_atualizacao_versao_graph_api.md."
        )
    else:
        faltam = _LIMIAR_MESES - meses
        print(f"[whatsapp-freshness] OK: dentro da janela de confiança (faltam {faltam} mes(es) até o aviso).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
