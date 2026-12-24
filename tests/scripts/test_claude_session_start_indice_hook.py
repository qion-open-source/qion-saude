import json
import subprocess

import scripts.claude_session_start_indice_hook as hook


def test_saida_bem_sucedida_tem_hookspecificoutput_com_indice(monkeypatch, capsys):
    def fake_run(*args, **kwargs):
        stdout = "R1 | ui | desc | scripts/check_ui_conformance.py\n"
        return subprocess.CompletedProcess(args, returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    payload = json.loads(saida.out)
    assert payload["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "R1 | ui |" in payload["hookSpecificOutput"]["additionalContext"]


def test_modo_de_falha_aberto_quando_subprocess_levanta_excecao(monkeypatch, capsys):
    def fake_run(*args, **kwargs):
        raise OSError("gerador nao encontrado")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "AVISO" in saida.err
    assert saida.out.strip() == ""


def test_modo_de_falha_aberto_quando_gerador_sai_com_erro(monkeypatch, capsys):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=1, stdout="", stderr="traceback simulado")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "AVISO" in saida.err
    assert saida.out.strip() == ""


def test_modo_de_falha_aberto_quando_gerador_devolve_saida_vazia(monkeypatch, capsys):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=0, stdout="   \n", stderr="")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "AVISO" in saida.err
    assert saida.out.strip() == ""


def test_modo_de_falha_aberto_quando_json_dumps_falha(monkeypatch, capsys):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=0, stdout="linha do indice\n", stderr="")

    def fake_dumps(*args, **kwargs):
        raise TypeError("falha simulada de serializacao")

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    monkeypatch.setattr(hook.json, "dumps", fake_dumps)
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    assert "AVISO" in saida.err


def test_script_real_roda_de_ponta_a_ponta_contra_o_repositorio(capsys):
    codigo = hook.main()
    saida = capsys.readouterr()
    assert codigo == 0
    payload = json.loads(saida.out)
    assert payload["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert " | " in payload["hookSpecificOutput"]["additionalContext"]
