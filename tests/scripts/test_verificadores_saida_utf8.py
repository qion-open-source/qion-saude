import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
_SCRIPTS = [
    "check_ui_conformance.py",
    "check_backend_conformance.py",
    "check_pdf_conformance.py",
    "check_deploy_conformance.py",
    "check_licenca_conformance.py",
    "check_tests_conformance.py",
    "check_casos_conformance.py",
]
_LIMITE_DO_VERIFICADOR = 120


@pytest.mark.parametrize("script", _SCRIPTS)
# Item 19.166: o verificador lê o repositório inteiro em outro processo e, no Windows carregado, passa dos 30 s gerais.
@pytest.mark.timeout(_LIMITE_DO_VERIFICADOR + 30)
def test_verificador_standalone_imprime_utf8_mesmo_com_console_ascii(script):
    env = {**os.environ, "PYTHONIOENCODING": "ascii"}

    proc = subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / script), "--summary"],
        cwd=RAIZ,
        env=env,
        capture_output=True,
        timeout=_LIMITE_DO_VERIFICADOR,
    )

    assert b"UnicodeEncodeError" not in proc.stderr
    assert proc.returncode in (0, 1)
    assert "QiON - Relatorio de Conformidade" in proc.stdout.decode("utf-8")
