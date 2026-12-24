#!/usr/bin/env python3
"""
Hook de conformidade para o Claude Code.

Modos:
  (sem args)  PostToolUse: le o JSON do evento na stdin, descobre o arquivo editado
              e roda APENAS o(s) verificador(es) do dominio afetado (css/js/html/backend).
  --stop      Stop: roda a suite COMPLETA antes de o agente encerrar o turno. Le o evento
              na stdin (falha aberta: stdin ausente/invalido conta como 1o disparo).
              1o disparo com violacao -> bloqueia (exit 2). Reentrada
              (stop_hook_active == true) com violacao -> libera o turno (exit 0) com
              systemMessage ao usuario; o gate passa a ser o .githooks/pre-commit.
              Tambem avisa (nunca bloqueia; falha aberta) docs/(archive/)prompt_*.md nao
              rastreado ou renomeacao com modificacao fora do indice em docs/ (CLAUDE.md, regras de ouro).

Contrato de saida p/ Claude Code:
  exit 0  -> segue normalmente; no --stop, pode trazer um unico objeto JSON em stdout
             com systemMessage (aviso mostrado ao usuario)
  exit 2  -> bloqueia/realimenta o modelo com a mensagem enviada a stderr.

Mapeamento de dominios:
  .css                    -> ui
  .js                     -> js
  .html                   -> ui,js,html
  .py                     -> python (ruff, qualquer .py; sem F401/F821, ver RUFF_IGNORAR_NA_EDICAO)
  .py em app/repositories/, app/services/ ou app/routers/ -> backend,python  (BR1-BR12 + ruff)
  pdf.css / documentos/pdf.html / pops/pdf.html -> soma pdf (PDF1/PDF2)
  deploy/ / .github/workflows/ / docs/runbook_*.md -> soma deploy (DP1/DP2)
  tests/manual/ / docs/especificacao_testes_manuais_qion.md -> casos (CT1-CT4)

Sem dependencias externas. Invocado por .claude/settings.json.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# UTF-8 I/O neste processo (stderr é lido pelo Claude Code — evita mojibake)
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
RUNNER = REPO / "scripts" / "check_conformance.py"

# extensao -> dominio(s). Templates .html sao auditados pelos TRES verificadores
# (UI: style inline; JS: script inline; HTML: estrutura).
# .py nao entra aqui — roteado por caminho em post_tool_use() (python + backend quando aplicavel).
EXT_MAP = {".css": "ui", ".js": "js", ".html": "ui,js,html"}

# Arquivos de papelaria/PDF -- somam o dominio "pdf" (PDF1/PDF2) ao da extensao,
# mesmo padrao ja usado para .py em app/repositories/ (cumulativo).
PDF_PATHS = {
    "app/static/css/pdf.css",
    "app/templates/documentos/pdf.html",
    "app/templates/pops/pdf.html",
}

_UTF8_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}

PROMPT_RE = re.compile(r"^docs/(archive/)?prompt_[^/]+\.md$")

# No PostToolUse o ruff ignora import sem uso e nome indefinido: numa edição em vários arquivos o estado
# intermediário dá F401/F821 que somem na edição seguinte (item 17.32). O Stop e o pre-commit conferem tudo.
RUFF_IGNORAR_NA_EDICAO = "F401,F821"


def _runner(only):
    cmd = [sys.executable, str(RUNNER), "--quiet"]
    env = {k: v for k, v in _UTF8_ENV.items() if k != "QION_RUFF_IGNORAR"}
    if only:
        cmd += ["--only", only]
        env["QION_RUFF_IGNORAR"] = RUFF_IGNORAR_NA_EDICAO
    return subprocess.run(
        cmd,
        cwd=str(REPO),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


def post_tool_use():
    try:
        evt = json.load(sys.stdin)
    except Exception:
        return 0
    fp = (evt.get("tool_input") or {}).get("file_path", "") or ""
    suffix = Path(fp).suffix.lower()
    try:
        rel = Path(fp).resolve().relative_to(REPO).as_posix()
    except ValueError:
        rel = fp.replace("\\", "/")
    if suffix == ".py":
        domain = (
            "backend,python"
            if any(p in rel for p in ("app/repositories/", "app/services/", "app/routers/"))
            else "python"
        )
    else:
        domain = EXT_MAP.get(suffix)
    if rel in PDF_PATHS:
        domain = f"{domain},pdf" if domain else "pdf"
    if rel.startswith(("deploy/", ".github/workflows/")) or re.fullmatch(r"docs/runbook_[^/]+\.md", rel):
        domain = f"{domain},deploy" if domain else "deploy"
    if rel.startswith("tests/manual/") or rel == "docs/especificacao_testes_manuais_qion.md":
        domain = "casos"
    if not domain:
        return 0
    res = _runner(domain)
    if res.returncode != 0:
        msg = (res.stdout or "") + (res.stderr or "")
        sys.stderr.write(
            "[NAO CONFORME] Padrao canonico do QiON violado apos esta edicao. "
            "Dominio: "
            + domain.upper()
            + ". Corrija antes de prosseguir.\n\n"
            + msg.strip()
            + "\n\nReferencia: docs/padroes_canonicos.md\n"
        )
        return 2
    return 0


def _ler_evento_stop():
    try:
        evt = json.load(sys.stdin)
    except Exception:
        return {}
    return evt if isinstance(evt, dict) else {}


def _truncar(texto, limite=40):
    linhas = texto.splitlines()
    if len(linhas) <= limite:
        return texto
    omitidas = len(linhas) - limite
    return "\n".join(linhas[:limite] + [f"... ({omitidas} linhas omitidas; rode python scripts/check_conformance.py)"])


def _avisos_higiene():
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            cwd=str(REPO),
            capture_output=True,
            timeout=5,
            # sem lock opcional do indice: evita .git/index.lock orfao (ver CLAUDE.md)
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
        if res.returncode != 0:
            return []
        campos = res.stdout.decode("utf-8", errors="replace").split("\0")
        avisos = []
        i = 0
        while i < len(campos):
            reg = campos[i]
            i += 1
            if len(reg) < 4:
                continue
            x, y, caminho = reg[0], reg[1], reg[3:]
            if x in "RC":
                i += 1  # campo seguinte e o caminho de origem
            if x == "?" and PROMPT_RE.match(caminho):
                avisos.append(
                    f"{caminho} esta nao rastreado; o prompt de execucao nunca fica ?? apos o "
                    "ultimo commit (CLAUDE.md, regras de ouro)."
                )
            elif x == "R" and y == "M" and caminho.startswith("docs/"):
                avisos.append(
                    f"{caminho} foi renomeado no indice mas tem modificacao fora dele; "
                    "inclua-a no commit (CLAUDE.md, regras de ouro)."
                )
        return avisos
    except Exception:
        return []


def stop():
    reentrada = _ler_evento_stop().get("stop_hook_active") is True
    res = _runner(None)
    avisos = _avisos_higiene()
    higiene = "[HIGIENE] " + "\n[HIGIENE] ".join(avisos) if avisos else ""
    if res.returncode == 0:
        if higiene:
            sys.stdout.write(json.dumps({"systemMessage": higiene}, ensure_ascii=False))
        return 0
    msg = ((res.stdout or "") + (res.stderr or "")).strip()
    if reentrada:
        aviso = (
            "[CONFORMIDADE] As nao conformidades ao padrao canonico do QiON persistem apos o "
            "bloqueio anterior do Stop. O turno foi liberado para evitar laco; o .githooks/pre-commit "
            "bloqueara o commit ate zera-las.\n\n" + _truncar(msg)
        )
        if higiene:
            aviso += "\n\n" + higiene
        sys.stdout.write(json.dumps({"systemMessage": aviso}, ensure_ascii=False))
        return 0
    sys.stderr.write(
        "[BLOQUEIO] Ha nao conformidades ao padrao canonico do QiON. "
        "Nao finalize o turno antes de zera-las.\n\n" + msg + "\n"
    )
    if higiene:
        sys.stderr.write("\n" + higiene + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(stop() if "--stop" in sys.argv[1:] else post_tool_use())
