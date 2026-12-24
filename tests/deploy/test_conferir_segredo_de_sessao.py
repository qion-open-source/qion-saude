import ast
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

from app import dependencies
from app.settings import settings

_SCRIPT = Path(__file__).parent.parent.parent / "deploy" / "conferir_segredo_de_sessao.py"
_VALORES = {
    "vazio": "",
    "so_espacos": " " * 40,
    "texto_antigo_do_codigo": "dev-secret-change-in-production",
    "exemplo_do_setup_vps": "TROQUE_POR_STRING_ALEATORIA_LONGA",
    "31_caracteres": "a1" * 15 + "b",
    "32_caracteres": "c3" * 16,
    "gerado_pelo_manual": secrets.token_hex(32),
}


def _env(pasta, segredo):
    caminho = pasta / ".env"
    caminho.write_text(f"QUION_DATA_DIR=/var/qion/data\nQUION_ADMIN_SECRET={segredo}\n", encoding="utf-8", newline="\n")
    return caminho


def _conferir(env, *, pela_entrada=False, cwd=None):
    assert _SCRIPT.is_file(), "deploy/conferir_segredo_de_sessao.py não existe"
    comando = [sys.executable, "-I", "-X", "utf8", "-" if pela_entrada else str(_SCRIPT), str(env)]
    entrada = _SCRIPT.read_text(encoding="utf-8") if pela_entrada else None
    return subprocess.run(comando, input=entrada, cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=60)


@pytest.mark.parametrize("valor", _VALORES.values(), ids=_VALORES.keys())
def test_conferidor_recusa_o_mesmo_que_o_sistema(tmp_path, monkeypatch, valor):
    monkeypatch.setattr(settings, "admin_secret", valor)
    try:
        dependencies.exigir_segredo_de_sessao()
        esperado = 0
    except RuntimeError:
        esperado = 1

    resultado = _conferir(_env(tmp_path, valor))

    assert resultado.returncode == esperado, resultado.stderr
    if valor.strip():
        assert valor.strip() not in resultado.stdout + resultado.stderr


def test_conferidor_repete_o_minimo_e_os_valores_de_exemplo_do_sistema():
    assert _SCRIPT.is_file(), "deploy/conferir_segredo_de_sessao.py não existe"
    valores = {}
    for no in ast.parse(_SCRIPT.read_text(encoding="utf-8")).body:
        if isinstance(no, ast.Assign) and isinstance(no.targets[0], ast.Name):
            valores[no.targets[0].id] = no.value
    assert ast.literal_eval(valores["SEGREDO_MINIMO"]) == dependencies._SEGREDO_MINIMO
    assert ast.literal_eval(valores["SEGREDOS_PUBLICOS"]) == dependencies._SEGREDOS_PUBLICOS


def test_conferidor_lido_pela_entrada_como_nos_deploys(tmp_path):
    pasta_aceito = tmp_path / "aceito"
    pasta_recusado = tmp_path / "recusado"
    pasta_aceito.mkdir()
    pasta_recusado.mkdir()
    segredo = secrets.token_hex(32)

    aceito = _conferir(_env(pasta_aceito, segredo), pela_entrada=True, cwd=tmp_path)
    recusado = _conferir(_env(pasta_recusado, "curto"), pela_entrada=True, cwd=tmp_path)

    assert aceito.returncode == 0, aceito.stderr
    assert "QUION_ADMIN_SECRET conferido" in aceito.stdout
    assert segredo not in aceito.stdout + aceito.stderr
    assert recusado.returncode == 1
    assert "o serviço não foi ligado nem reiniciado" in recusado.stderr
    assert "rode o deploy" not in recusado.stderr


def test_conferidor_sem_env_para_com_saida_2(tmp_path):
    resultado = _conferir(tmp_path / ".env")

    assert resultado.returncode == 2
    assert "não existe; o serviço não foi ligado nem reiniciado" in resultado.stderr
