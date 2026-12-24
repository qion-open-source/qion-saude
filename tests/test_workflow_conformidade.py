import re
from pathlib import Path

_WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "conformidade.yml"


def _ler():
    assert _WORKFLOW.is_file()
    return _WORKFLOW.read_text(encoding="utf-8")


def test_workflow_conformidade_existe_quando_repositorio_lido():
    assert _WORKFLOW.is_file()


def test_workflow_conformidade_dispara_em_pull_request_e_push_para_main_e_release_quando_arquivo_lido():
    texto = _ler()

    assert re.search(r'^  pull_request:\n    branches: \[main, "release/\*\*"\]$', texto, re.MULTILINE)
    assert re.search(r'^  push:\n    branches: \[main, "release/\*\*"\]$', texto, re.MULTILINE)


def test_workflow_conformidade_declara_permissions_contents_read_quando_arquivo_lido():
    texto = _ler()

    assert re.search(r"^permissions:\n  contents: read$", texto, re.MULTILINE)


def test_workflow_conformidade_tem_job_com_id_conformidade_quando_arquivo_lido():
    texto = _ler()

    assert re.search(r"^jobs:\n  conformidade:$", texto, re.MULTILINE)


def test_workflow_conformidade_baixa_historico_e_tags_para_a_br18_quando_arquivo_lido():
    texto = _ler()

    padrao = r"^        uses: actions/checkout@v5\n        with:\n          fetch-depth: 0$"
    assert re.search(padrao, texto, re.MULTILINE)


def test_workflow_conformidade_roda_amarrador_quando_arquivo_lido():
    texto = _ler()

    assert re.search(r"^\s+run: python scripts/check_conformance\.py$", texto, re.MULTILINE)


def test_workflow_conformidade_nao_usa_segredo_nem_entrada_manual_quando_arquivo_lido():
    texto = _ler()

    assert "secrets." not in texto
    assert "pull_request_target" not in texto
    assert not re.search(r"workflow_dispatch:\s*\n\s+inputs:", texto)
