import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "manutencao-sqlite.sh"
_ARQUIVO = 'HEARTBEAT_ARQUIVO="${QION_HEARTBEAT_ARQUIVO:-/etc/qion/backup-heartbeat.url}"'
_TRAP = "trap 'avisar_falha \"manutenção do SQLite ($MODO) falhou na linha $LINENO\"' ERR"


def _linhas():
    return _SCRIPT.read_text(encoding="utf-8").splitlines()


# Item 19.68 do Backlog QiON: falha da manutenção vira /fail no aviso do backup (Healthchecks).
def test_falha_da_manutencao_avisa_pelo_heartbeat_do_backup_sem_imprimir_a_url():
    linhas = _linhas()
    assert _ARQUIVO in linhas
    assert "avisar_falha() {" in linhas
    assert _TRAP in linhas
    primeiro_sqlite = next(i for i, linha in enumerate(linhas) if linha.lstrip().startswith("sqlite3 "))
    assert linhas.index("avisar_falha() {") < linhas.index(_TRAP) < primeiro_sqlite
    assert not any(re.search(r'echo "[^"]*\$url', linha) for linha in linhas)


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux")
def test_manutencao_so_avisa_quando_um_passo_falha(tmp_path):
    registro = tmp_path / "chamadas"
    curl = tmp_path / "curl"
    curl.write_text(f'#!/bin/sh\nfor a in "$@"; do echo "$a"; done >> {registro}\n', encoding="utf-8")
    curl.chmod(0o755)
    sqlite3 = tmp_path / "sqlite3"
    sqlite3.write_text('#!/bin/sh\nexit "${SQLITE_FALSO_SAIDA:-0}"\n', encoding="utf-8")
    sqlite3.chmod(0o755)
    url = tmp_path / "heartbeat.url"
    url.write_text("https://hc.example/ping/abc\n", encoding="utf-8")
    ambiente = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "QION_HEARTBEAT_ARQUIVO": str(url)}

    ok = subprocess.run(["bash", str(_SCRIPT), "semanal"], env=ambiente, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert not registro.exists()

    falha = subprocess.run(
        ["bash", str(_SCRIPT), "semanal"], env={**ambiente, "SQLITE_FALSO_SAIDA": "1"}, capture_output=True, text=True
    )
    assert falha.returncode != 0
    assert registro.exists()
    linha_analyze = _linhas().index('    sqlite3 "$DB" "ANALYZE;"') + 1
    assert registro.read_text(encoding="utf-8").splitlines() == [
        "-fs",
        "-m",
        "10",
        "--retry",
        "5",
        "-o",
        "/dev/null",
        "--data-raw",
        f"manutenção do SQLite (semanal) falhou na linha {linha_analyze}",
        "https://hc.example/ping/abc/fail",
    ]
