#!/usr/bin/env python3
"""
Checagem consultiva de frescor estrutural do README.md contra o estado real do código.

Compara sinais objetivos e determinísticos do repositório (routers em app/routers/, última
migration em app/migrations/, contagem de arquivos CSS, contagem de módulos do subpacote
WhatsApp, presença de workflows do GitHub Actions) contra o que o README.md afirma nas mesmas
áreas — nunca interpreta prosa nem julga se uma seção "deveria" existir, apenas confere números e
listas que têm uma fonte de verdade mecânica no código.

Achado que motivou este script (revisão manual, 2026-09-02): o README.md estava desatualizado
havia várias releases — routers `financeiro`/`pops` (existentes desde v1.31.0/v1.35.0) nunca
apareceram na tabela de routers; a tabela de migrations parava em 051 quando o repositório já
tinha 061; e a Visão Geral afirmava "Sem CI/CD" na mesma versão (v1.52.1) que introduziu os
workflows `.github/workflows/deploy-*.yml`. Nenhum desses quatro sinais exige julgamento — todos
são comparações mecânicas que este script agora automatiza.

O que este script **não** cobre (permanece dependente de leitura humana/Claude do CHANGELOG a
cada release, ver Passo 5.3 de docs/prompt_governanca_versao.md): drift semântico — um módulo
novo sem tabela dedicada, uma mudança de RBAC não refletida em prosa, uma seção descrevendo
comportamento que mudou. Detectar isso exigiria interpretar texto livre, fora do escopo de um
checker mecânico e do guardrail de "escopo mínimo" deste protocolo.

Uso:
    python scripts/check_readme_freshness.py

Este script é sempre `exit 0` — é um lembrete, não um gate de conformidade. Não entra no
CHECKERS de scripts/check_conformance.py nem em .githooks/pre-commit; é chamado apenas pelo
protocolo de release (docs/prompt_governanca_versao.md, Passo 5.2).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
_README = REPO / "README.md"

_ROUTERS_DIR = REPO / "app" / "routers"
_MIGRATIONS_DIR = REPO / "app" / "migrations"
_CSS_DIR = REPO / "app" / "static" / "css"
_WHATSAPP_DIR = REPO / "app" / "whatsapp"
_WORKFLOWS_DIR = REPO / ".github" / "workflows"

_ROUTER_ROW_RE = re.compile(r"^\|\s*`([a-z_][a-z0-9_]*)`\s*\|", re.MULTILINE)
_MIGRATIONS_HEADING_RE = re.compile(r"Migrations\s*\(\d+[–-](\d+)\)")
_MIGRATION_FILE_RE = re.compile(r"^(\d+)_")
_ARCH_ROUTERS_COUNT_RE = re.compile(r"\[(\d+)\s+routers")
_CSS_COUNT_RE = re.compile(r"\((\d+)\s+arquivos em `app/static/css/`\)")
_WHATSAPP_MODULES_COUNT_RE = re.compile(r"whatsapp/`\s*\((\d+)\s+módulos")


def _achados() -> list[tuple[str, str]]:
    """Retorna lista de (severidade, mensagem). severidade é 'OK' ou 'AVISO'."""
    achados: list[tuple[str, str]] = []

    if not _README.is_file():
        return [("AVISO", "README.md não encontrado — nada a verificar.")]

    texto = _README.read_text(encoding="utf-8", errors="replace")

    # --- Sinal 1: routers reais vs. tabela "### Routers" do README ---
    if _ROUTERS_DIR.is_dir():
        routers_reais = sorted(
            p.stem for p in _ROUTERS_DIR.glob("*.py") if p.stem != "__init__" and not p.stem.startswith("_")
        )
        routers_readme = sorted(set(_ROUTER_ROW_RE.findall(texto)))
        faltando = sorted(set(routers_reais) - set(routers_readme))
        sobrando = sorted(set(routers_readme) - set(routers_reais))
        if faltando:
            achados.append(("AVISO", f"router(s) em app/routers/ sem linha na tabela do README: {', '.join(faltando)}"))
        if sobrando:
            achados.append(
                (
                    "AVISO",
                    f"router(s) na tabela do README sem arquivo correspondente em app/routers/: {', '.join(sobrando)}",
                )
            )
        if not faltando and not sobrando and routers_readme:
            achados.append(
                ("OK", f"tabela de routers do README confere com app/routers/ ({len(routers_reais)} routers).")
            )
        elif not routers_readme:
            achados.append(("AVISO", "não foi possível localizar a tabela de routers (`### Routers`) no README."))

        m = _ARCH_ROUTERS_COUNT_RE.search(texto)
        if m and int(m.group(1)) != len(routers_reais):
            achados.append(
                (
                    "AVISO",
                    f"comentário da árvore de arquitetura diz '[{m.group(1)} routers ...]', "
                    f"mas app/routers/ tem {len(routers_reais)}.",
                )
            )

    # --- Sinal 2: última migration real vs. faixa citada em "### Migrations (NNN–NNN)" ---
    if _MIGRATIONS_DIR.is_dir():
        numeros = [
            int(mm.group(1)) for mm in (_MIGRATION_FILE_RE.match(p.name) for p in _MIGRATIONS_DIR.glob("*.sql")) if mm
        ]
        if numeros:
            ultima_real = max(numeros)
            m = _MIGRATIONS_HEADING_RE.search(texto)
            if m:
                ultima_readme = int(m.group(1))
                if ultima_readme != ultima_real:
                    achados.append(
                        (
                            "AVISO",
                            f"README cita migrations até {ultima_readme:03d}, mas a última real em "
                            f"app/migrations/ é {ultima_real:03d}.",
                        )
                    )
                else:
                    achados.append(
                        ("OK", f"faixa de migrations do README confere com app/migrations/ (até {ultima_real:03d}).")
                    )
            else:
                achados.append(
                    ("AVISO", "não foi possível localizar o cabeçalho '### Migrations (NNN–NNN)' no README.")
                )

    # --- Sinal 3: contagem de CSS ---
    if _CSS_DIR.is_dir():
        css_real = len(list(_CSS_DIR.glob("*.css")))
        m = _CSS_COUNT_RE.search(texto)
        if m:
            css_readme = int(m.group(1))
            if css_readme != css_real:
                achados.append(("AVISO", f"README diz '{css_readme} arquivos em app/static/css/', mas há {css_real}."))
            else:
                achados.append(("OK", f"contagem de CSS do README confere ({css_real} arquivos)."))
        else:
            achados.append(("AVISO", "não foi possível localizar a contagem de arquivos CSS no README."))

    # --- Sinal 4: contagem de módulos do subpacote WhatsApp ---
    if _WHATSAPP_DIR.is_dir():
        wapp_real = len([p for p in _WHATSAPP_DIR.glob("*.py") if p.stem != "__init__"])
        valores_readme = {int(v) for v in _WHATSAPP_MODULES_COUNT_RE.findall(texto)}
        if valores_readme:
            divergentes = {v for v in valores_readme if v != wapp_real}
            if divergentes:
                achados.append(
                    (
                        "AVISO",
                        f"README cita {sorted(divergentes)} módulo(s) para app/whatsapp/, mas há {wapp_real}.",
                    )
                )
            else:
                achados.append(("OK", f"contagem de módulos do WhatsApp no README confere ({wapp_real})."))
        else:
            achados.append(("AVISO", "não foi possível localizar a contagem de módulos do app/whatsapp/ no README."))

    # --- Sinal 5: contradição literal "Sem CI/CD" vs. workflows existentes ---
    workflows_existem = _WORKFLOWS_DIR.is_dir() and any(_WORKFLOWS_DIR.glob("*.yml"))
    if workflows_existem and "Sem CI/CD" in texto:
        achados.append(
            (
                "AVISO",
                "README contém a frase 'Sem CI/CD', mas .github/workflows/*.yml existe no repositório "
                "— contradição direta.",
            )
        )
    elif workflows_existem:
        achados.append(("OK", "não há contradição 'Sem CI/CD' — workflows existem e o README não afirma o contrário."))

    return achados


def main() -> int:
    achados = _achados()

    avisos = [msg for sev, msg in achados if sev == "AVISO"]
    oks = [msg for sev, msg in achados if sev == "OK"]

    for msg in oks:
        print(f"[readme-freshness] OK: {msg}")

    if not avisos:
        print("[readme-freshness] Nenhuma divergência estrutural detectada.")
        return 0

    print(f"[readme-freshness] AVISO: {len(avisos)} divergência(s) estrutural(is) encontrada(s):")
    for msg in avisos:
        print(f"[readme-freshness]   - {msg}")
    print(
        "[readme-freshness] Avaliar, junto ao usuário, se cada item exige atualizar a seção "
        "correspondente do README.md nesta release (Passo 5.3) — não é obrigatório resolver "
        "antes de prosseguir, apenas visível."
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
