"""
Testes para scripts/icp_schedule.py — sem dependências de SO (tudo via monkeypatch).
"""

from unittest.mock import MagicMock, patch

import scripts.icp_schedule as sched

# ── helpers ────────────────────────────────────────────────────────────────────


def _ok(stdout="", stderr=""):
    m = MagicMock()
    m.returncode = 0
    m.stdout = stdout
    m.stderr = stderr
    return m


# ── _venv_python ──────────────────────────────────────────────────────────────


def test_venv_python_returns_path(tmp_path):
    # Com VIRTUAL_ENV apontando para tmp_path, cria o executável esperado
    exe = tmp_path / "Scripts" / "python.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    with patch.dict("os.environ", {"VIRTUAL_ENV": str(tmp_path)}):
        result = sched._venv_python()
    assert result == exe


def test_venv_python_fallback_no_env(monkeypatch):
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    result = sched._venv_python()
    assert result.exists()


# ── Linux cron ─────────────────────────────────────────────────────────────────


def test_linux_install_empty_crontab(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    monkeypatch.setattr(sched, "_LOG_DIR", tmp_path / "data" / "logs")
    monkeypatch.setattr(sched, "_LOG_FILE", tmp_path / "data" / "logs" / "icp_refresh.log")
    monkeypatch.setattr(sched, "_venv_python", lambda: tmp_path / "venv" / "bin" / "python")
    monkeypatch.setattr(sched, "_bundle_script", lambda: tmp_path / "scripts" / "icp_bundle.py")

    written = []

    def fake_run(cmd, **kwargs):
        if cmd[0] == "crontab" and "-l" in cmd:
            m = MagicMock()
            m.returncode = 1
            m.stdout = ""
            m.stderr = "no crontab for user"
            return m
        if cmd[0] == "crontab" and "-" in cmd:
            written.append(kwargs.get("input", ""))
            return _ok()
        return _ok()

    with patch("subprocess.run", side_effect=fake_run):
        rc = sched._linux_install()

    assert rc == 0
    assert sched._CRON_MARKER in written[0]
    assert "icp_bundle.py" in written[0]
    assert sched._CRON_SCHEDULE in written[0]


def test_linux_install_idempotent(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    monkeypatch.setattr(sched, "_LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(sched, "_LOG_FILE", tmp_path / "logs" / "icp_refresh.log")
    monkeypatch.setattr(sched, "_venv_python", lambda: tmp_path / "bin" / "python")
    monkeypatch.setattr(sched, "_bundle_script", lambda: tmp_path / "icp_bundle.py")

    existing = f"0 0 * * * echo hello\n{sched._CRON_SCHEDULE} old_command {sched._CRON_MARKER}\n"
    written = []

    def fake_run(cmd, **kwargs):
        if "-l" in cmd:
            m = MagicMock()
            m.returncode = 0
            m.stdout = existing
            m.stderr = ""
            return m
        written.append(kwargs.get("input", ""))
        return _ok()

    with patch("subprocess.run", side_effect=fake_run):
        rc = sched._linux_install()

    assert rc == 0
    # apenas uma entrada com o marcador
    assert written[0].count(sched._CRON_MARKER) == 1
    # linha original não-QiON preservada
    assert "echo hello" in written[0]


def test_linux_status_found(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    existing = f"0 0 * * * other\n{sched._CRON_SCHEDULE} deploy {sched._CRON_MARKER}\n"
    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout=existing, stderr="")):
        rc = sched._linux_status()
    assert rc == 0


def test_linux_status_not_found(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="0 0 * * * other\n", stderr="")):
        rc = sched._linux_status()
    assert rc == 1


def test_linux_uninstall_removes_entry(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    existing = f"0 0 * * * other\n{sched._CRON_SCHEDULE} deploy {sched._CRON_MARKER}\n"
    written = []

    def fake_run(cmd, **kwargs):
        if "-l" in cmd:
            return MagicMock(returncode=0, stdout=existing, stderr="")
        written.append(kwargs.get("input", ""))
        return _ok()

    with patch("subprocess.run", side_effect=fake_run):
        rc = sched._linux_uninstall()

    assert rc == 0
    assert sched._CRON_MARKER not in written[0]
    assert "other" in written[0]


def test_linux_uninstall_nothing_to_remove(monkeypatch, tmp_path):
    monkeypatch.setattr(sched, "_REPO_DIR", tmp_path)
    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="0 0 * * * other\n", stderr="")):
        rc = sched._linux_uninstall()
    assert rc == 0  # idempotente


# ── _dispatch ──────────────────────────────────────────────────────────────────


def test_dispatch_windows_recusa_sem_chamar_subprocess(monkeypatch):
    monkeypatch.setattr(sched.platform, "system", lambda: "Windows")
    with patch("subprocess.run", return_value=_ok()) as mock_run:
        rc = sched._dispatch("install")
    assert rc == 1
    mock_run.assert_not_called()


def test_dispatch_linux(monkeypatch):
    monkeypatch.setattr(sched.platform, "system", lambda: "Linux")
    with patch.object(sched, "_linux_status", return_value=1) as mock_fn:
        rc = sched._dispatch("status")
    assert rc == 1
    mock_fn.assert_called_once()
