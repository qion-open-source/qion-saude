import io
import json
import subprocess

import pytest

import scripts.claude_conformance_hook as hook

SAIDA_VERMELHA = "== [UI] FALHOU ==\nR2 | app/static/css/x.css:3 | valor cru"


@pytest.fixture(autouse=True)
def git_status_limpo(monkeypatch):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)


def _preparar(monkeypatch, stdin, returncode, stdout=SAIDA_VERMELHA):
    def fake_runner(only):
        return subprocess.CompletedProcess([], returncode=returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(hook, "_runner", fake_runner)
    monkeypatch.setattr(hook.sys, "stdin", io.StringIO(stdin))


def test_primeiro_disparo_com_suite_vermelha_bloqueia(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": false}', 1)
    codigo = hook.stop()
    saida = capsys.readouterr()
    assert codigo == 2
    assert "[BLOQUEIO]" in saida.err
    assert "R2 | app/static/css/x.css:3" in saida.err
    assert saida.out == ""


def test_evento_sem_campo_com_suite_vermelha_bloqueia(monkeypatch, capsys):
    _preparar(monkeypatch, '{"hook_event_name": "Stop"}', 1)
    assert hook.stop() == 2
    assert "[BLOQUEIO]" in capsys.readouterr().err


@pytest.mark.parametrize("stdin", ["", "nao e json", "[true]", '{"stop_hook_active": "true"}'])
def test_stdin_invalido_com_suite_vermelha_mantem_bloqueio(monkeypatch, capsys, stdin):
    _preparar(monkeypatch, stdin, 1)
    assert hook.stop() == 2
    saida = capsys.readouterr()
    assert "[BLOQUEIO]" in saida.err
    assert saida.out == ""


def test_reentrada_com_suite_vermelha_libera_com_system_message(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": true}', 1)
    codigo = hook.stop()
    saida = capsys.readouterr()
    assert codigo == 0
    payload = json.loads(saida.out)
    assert list(payload) == ["systemMessage"]
    msg = payload["systemMessage"]
    assert "persistem" in msg
    assert "liberado" in msg
    assert "pre-commit" in msg
    assert "R2 | app/static/css/x.css:3" in msg


def test_reentrada_trunca_saida_longa_do_verificador(monkeypatch, capsys):
    longa = "\n".join(f"linha {i}" for i in range(1, 51))
    _preparar(monkeypatch, '{"stop_hook_active": true}', 1, stdout=longa)
    assert hook.stop() == 0
    msg = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "linha 40" in msg
    assert "linha 41" not in msg
    assert "... (10 linhas omitidas; rode python scripts/check_conformance.py)" in msg


def test_reentrada_com_suite_verde_sai_limpo(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": true}', 0, stdout="")
    assert hook.stop() == 0
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err == ""


def test_suite_verde_sem_reentrada_sai_limpo(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": false}', 0, stdout="")
    assert hook.stop() == 0
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err == ""


def _git_status(monkeypatch, porcelain):
    chamadas = []

    def fake_run(*args, **kwargs):
        chamadas.append((args, kwargs))
        return subprocess.CompletedProcess(args, returncode=0, stdout=porcelain, stderr=b"")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    return chamadas


def test_prompt_nao_rastreado_com_suite_verde_gera_aviso(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": false}', 0, stdout="")
    chamadas = _git_status(monkeypatch, b"?? docs/prompt_x.md\0")
    assert hook.stop() == 0
    msg = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "docs/prompt_x.md" in msg
    assert "(CLAUDE.md, regras de ouro)" in msg
    (cmd,), kwargs = chamadas[0]
    assert cmd[:2] == ["git", "status"]
    assert "--porcelain=v1" in cmd and "-z" in cmd and "--untracked-files=all" in cmd
    assert kwargs["timeout"] == 5
    assert kwargs["cwd"] == str(hook.REPO)
    assert kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0"


def test_prompt_arquivado_nao_rastreado_gera_aviso(monkeypatch, capsys):
    _preparar(monkeypatch, "{}", 0, stdout="")
    _git_status(monkeypatch, b"?? docs/archive/prompt_y.md\0")
    assert hook.stop() == 0
    assert "docs/archive/prompt_y.md" in json.loads(capsys.readouterr().out)["systemMessage"]


def test_renomeacao_modificada_fora_do_indice_em_docs_gera_aviso(monkeypatch, capsys):
    _preparar(monkeypatch, "{}", 0, stdout="")
    _git_status(monkeypatch, b"RM docs/archive/prompt_z.md\0docs/prompt_z.md\0")
    assert hook.stop() == 0
    assert "docs/archive/prompt_z.md" in json.loads(capsys.readouterr().out)["systemMessage"]


@pytest.mark.parametrize(
    "porcelain",
    [
        b"?? docs/outro.md\0?? app/x.py\0",
        b"R  docs/archive/prompt_z.md\0docs/prompt_z.md\0",
        b"RM app/novo.py\0app/velho.py\0",
        b"",
    ],
)
def test_sem_aviso_fora_do_padrao(monkeypatch, capsys, porcelain):
    _preparar(monkeypatch, "{}", 0, stdout="")
    _git_status(monkeypatch, porcelain)
    assert hook.stop() == 0
    saida = capsys.readouterr()
    assert saida.out == ""
    assert saida.err == ""


def _git_falha_excecao(*args, **kwargs):
    raise OSError("git ausente")


def _git_falha_timeout(*args, **kwargs):
    raise subprocess.TimeoutExpired(args[0], 5)


def _git_falha_codigo(*args, **kwargs):
    return subprocess.CompletedProcess(args, returncode=128, stdout=b"?? docs/prompt_x.md\0", stderr=b"fatal")


@pytest.mark.parametrize("fake_git", [_git_falha_excecao, _git_falha_timeout, _git_falha_codigo])
@pytest.mark.parametrize("returncode,esperado", [(0, 0), (1, 2)])
def test_falha_do_git_nao_gera_aviso_nem_muda_exit(monkeypatch, capsys, fake_git, returncode, esperado):
    _preparar(monkeypatch, "{}", returncode)
    monkeypatch.setattr(hook.subprocess, "run", fake_git)
    assert hook.stop() == esperado
    saida = capsys.readouterr()
    assert saida.out == ""
    assert "prompt_x" not in saida.err


def test_bloqueio_com_prompt_nao_rastreado_poe_aviso_no_stderr_depois(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": false}', 1)
    _git_status(monkeypatch, b"?? docs/prompt_x.md\0")
    assert hook.stop() == 2
    saida = capsys.readouterr()
    assert saida.out == ""
    assert "[BLOQUEIO]" in saida.err
    assert saida.err.index("[BLOQUEIO]") < saida.err.index("docs/prompt_x.md")


def test_reentrada_vermelha_com_prompt_nao_rastreado_gera_json_unico(monkeypatch, capsys):
    _preparar(monkeypatch, '{"stop_hook_active": true}', 1)
    _git_status(monkeypatch, b"?? docs/prompt_x.md\0")
    assert hook.stop() == 0
    msg = json.loads(capsys.readouterr().out)["systemMessage"]
    assert "persistem" in msg
    assert "R2 | app/static/css/x.css:3" in msg
    assert "docs/prompt_x.md" in msg
