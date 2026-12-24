import io
import json
import subprocess
import sys

import pytest

import scripts.claude_conformance_hook as hook

SAIDA_VERMELHA = "== [BACKEND] NÃO CONFORME ==\nBR5 | app/services/x.py:9 | commit sem auditoria"


def _preparar(monkeypatch, stdin, returncode=0, stdout=""):
    chamadas = []

    def fake_runner(only):
        chamadas.append(only)
        return subprocess.CompletedProcess([], returncode=returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(hook, "_runner", fake_runner)
    monkeypatch.setattr(hook.sys, "stdin", io.StringIO(stdin))
    return chamadas


def _evento(caminho):
    return json.dumps({"tool_input": {"file_path": str(caminho)}})


@pytest.mark.parametrize(
    "relativo,only",
    [
        ("app/static/css/x.css", "ui"),
        ("app/static/js/x.js", "js"),
        ("app/templates/x/y.html", "ui,js,html"),
        ("app/static/css/X.CSS", "ui"),
        ("scripts/x.py", "python"),
        ("app/repositories/x.py", "backend,python"),
        ("app/services/x.py", "backend,python"),
        ("app/routers/x.py", "backend,python"),
        ("app/static/css/pdf.css", "ui,pdf"),
        ("app/templates/documentos/pdf.html", "ui,js,html,pdf"),
        ("app/templates/pops/pdf.html", "ui,js,html,pdf"),
        ("deploy/setup-vps.sh", "deploy"),
        ("deploy/instalar_origin_ca.py", "python,deploy"),
        ("docs/runbook_monitoramento.md", "deploy"),
        (".github/workflows/conformidade.yml", "deploy"),
        ("tests/manual/AGE.yml", "casos"),
        ("docs/especificacao_testes_manuais_qion.md", "casos"),
    ],
)
def test_roteamento_por_arquivo(monkeypatch, relativo, only):
    chamadas = _preparar(monkeypatch, _evento(hook.REPO / relativo))
    assert hook.post_tool_use() == 0
    assert chamadas == [only]


def test_arquivo_sem_dominio_nao_chama_runner(monkeypatch):
    chamadas = _preparar(monkeypatch, _evento(hook.REPO / "docs/x.md"))
    assert hook.post_tool_use() == 0
    assert chamadas == []


@pytest.mark.parametrize("stdin", ["nao-json", '{"hook_event_name": "PostToolUse"}'])
def test_evento_invalido_nao_chama_runner(monkeypatch, stdin):
    chamadas = _preparar(monkeypatch, stdin)
    assert hook.post_tool_use() == 0
    assert chamadas == []


def test_caminho_fora_do_repositorio_roteia_pela_extensao(monkeypatch, tmp_path):
    chamadas = _preparar(monkeypatch, _evento(tmp_path / "x.css"))
    assert hook.post_tool_use() == 0
    assert chamadas == ["ui"]


def test_runner_vermelho_bloqueia_com_exit_2(monkeypatch, capsys):
    _preparar(monkeypatch, _evento(hook.REPO / "app/services/x.py"), returncode=1, stdout=SAIDA_VERMELHA)
    assert hook.post_tool_use() == 2
    err = capsys.readouterr().err
    assert "[NAO CONFORME]" in err
    assert "BACKEND,PYTHON" in err
    assert "BR5 | app/services/x.py:9" in err
    assert "docs/padroes_canonicos.md" in err


@pytest.mark.parametrize(
    "only,sufixo",
    [("html", ["--quiet", "--only", "html"]), (None, ["--quiet"])],
)
def test_runner_monta_comando(monkeypatch, only, sufixo):
    comandos = []

    def fake_run(cmd, **kwargs):
        comandos.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    hook._runner(only)
    ((cmd, kwargs),) = comandos
    assert cmd == [sys.executable, str(hook.RUNNER), *sufixo]
    assert kwargs["cwd"] == str(hook.REPO)
    assert kwargs["env"].get("QION_RUFF_IGNORAR") == (hook.RUFF_IGNORAR_NA_EDICAO if only else None)


def test_runner_do_stop_nao_herda_ignorar_do_ambiente(monkeypatch):
    comandos = []

    def fake_run(cmd, **kwargs):
        comandos.append(kwargs)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    monkeypatch.setattr(hook, "_UTF8_ENV", {**hook._UTF8_ENV, "QION_RUFF_IGNORAR": "F401"})
    hook._runner(None)
    assert "QION_RUFF_IGNORAR" not in comandos[0]["env"]


def test_despacho_sem_argumentos_executa_post_tool_use():
    res = subprocess.run(
        [sys.executable, str(hook.REPO / "scripts" / "claude_conformance_hook.py")],
        input="",
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert res.returncode == 0
    assert res.stdout == ""
